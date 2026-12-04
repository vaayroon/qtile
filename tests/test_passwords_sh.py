"""Contract tests for ``passwords.sh``.

The script runs under dash with ``PATH`` limited to a ``fakebin`` directory:
``rofi``, ``rofi-rbw`` and ``notify-send`` are recording fakes; ``sed`` is the
real program. rbw profiles are config files in a throwaway config home, so
nothing touches the real vault.
"""

import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PASSWORDS_SH = ROOT / "passwords.sh"
SH = shutil.which("dash")

FAKES = {
    "rofi": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/rofi.args"
cat > "$FAKEBIN_LOG/rofi.stdin"
[ -n "${FAKE_ROFI_CANCEL:-}" ] && exit 1
printf '%s\\n' "$FAKE_ROFI_CHOICE"
""",
    "rofi-rbw": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/rofi-rbw.args"
printf '%s\\n' "${RBW_PROFILE-<unset>}" > "$FAKEBIN_LOG/rofi-rbw.profile"
""",
    "notify-send": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/notify-send.args"
""",
}


@dataclass
class Sandbox:
    fakebin: Path
    log: Path
    home: Path

    @property
    def config_home(self) -> Path:
        return self.home / ".config"

    def add_profile(self, name: str, email: str, base: Path | None = None) -> None:
        """An rbw profile: `rbw` for the default one, `rbw-<name>` otherwise."""
        directory = (base or self.config_home) / ("rbw" if not name else f"rbw-{name}")
        directory.mkdir(parents=True)
        # rbw writes its config compact, on one line.
        (directory / "config.json").write_text(
            f'{{"email":"{email}","sso_id":null,"base_url":null}}'
        )

    def run(self, **env: str) -> subprocess.CompletedProcess[str]:
        assert SH, "dash is required to check that passwords.sh is POSIX sh"
        return subprocess.run(
            [SH, str(PASSWORDS_SH)],
            env={
                "PATH": str(self.fakebin),
                "HOME": str(self.home),
                "FAKEBIN_LOG": str(self.log),
                "FAKE_ROFI_CHOICE": "0",
                **env,
            },
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def read(self, name: str) -> str | None:
        path = self.log / name
        return path.read_text().rstrip("\n") if path.exists() else None


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    fakebin = tmp_path / "fakebin"
    log = tmp_path / "log"
    home = tmp_path / "home"
    for directory in (fakebin, log, home):
        directory.mkdir()
    for name, body in FAKES.items():
        path = fakebin / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    for real in ("sed", "cat"):
        found = shutil.which(real)
        assert found, real
        (fakebin / real).symlink_to(found)
    return Sandbox(fakebin, log, home)


def test_shebang_is_posix_sh() -> None:
    assert PASSWORDS_SH.read_text().splitlines()[0] == "#!/bin/sh"


def test_script_is_executable() -> None:
    assert PASSWORDS_SH.stat().st_mode & stat.S_IXUSR


def test_a_single_default_profile_opens_without_asking(sandbox: Sandbox) -> None:
    sandbox.add_profile("", "me@example.com")

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi.args") is None
    assert sandbox.read("rofi-rbw.profile") == "<unset>"


def test_a_single_named_profile_opens_without_asking(sandbox: Sandbox) -> None:
    sandbox.add_profile("work", "me@work.example")

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi.args") is None
    assert sandbox.read("rofi-rbw.profile") == "work"


def test_several_profiles_ask_which_one_with_their_emails(sandbox: Sandbox) -> None:
    sandbox.add_profile("", "me@example.com")
    sandbox.add_profile("work", "me@work.example")

    result = sandbox.run(FAKE_ROFI_CHOICE="1")

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi.stdin") == (
        "default  me@example.com\nwork  me@work.example"
    )
    args = (sandbox.read("rofi.args") or "").split()
    assert "-dmenu" in args
    assert args[args.index("-format") + 1] == "i"
    assert sandbox.read("rofi-rbw.profile") == "work"


def test_picking_the_default_profile_unsets_rbw_profile(sandbox: Sandbox) -> None:
    sandbox.add_profile("", "me@example.com")
    sandbox.add_profile("work", "me@work.example")

    result = sandbox.run(FAKE_ROFI_CHOICE="0", RBW_PROFILE="work")

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi-rbw.profile") == "<unset>"


def test_cancelling_the_profile_menu_opens_nothing(sandbox: Sandbox) -> None:
    sandbox.add_profile("", "me@example.com")
    sandbox.add_profile("work", "me@work.example")

    result = sandbox.run(FAKE_ROFI_CANCEL="1")

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi-rbw.args") is None


def test_no_profile_notifies_and_opens_nothing(sandbox: Sandbox) -> None:
    result = sandbox.run()

    assert result.returncode == 1
    assert "rbw" in (sandbox.read("notify-send.args") or "")
    assert sandbox.read("rofi-rbw.args") is None
    assert sandbox.read("rofi.args") is None


def test_a_profile_directory_without_a_config_is_not_a_profile(
    sandbox: Sandbox,
) -> None:
    sandbox.add_profile("work", "me@work.example")
    (sandbox.config_home / "rbw-stale").mkdir()

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi.args") is None
    assert sandbox.read("rofi-rbw.profile") == "work"


def test_profiles_are_read_from_xdg_config_home(
    sandbox: Sandbox, tmp_path: Path
) -> None:
    config_home = tmp_path / "xdg-config"
    sandbox.add_profile("personal", "me@example.com", base=config_home)

    result = sandbox.run(XDG_CONFIG_HOME=str(config_home))

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi-rbw.profile") == "personal"


@pytest.mark.parametrize("choice", ["2", "-1", "work", ""])
def test_a_choice_outside_the_menu_opens_nothing(sandbox: Sandbox, choice: str) -> None:
    sandbox.add_profile("", "me@example.com")
    sandbox.add_profile("work", "me@work.example")

    result = sandbox.run(FAKE_ROFI_CHOICE=choice)

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi-rbw.args") is None


def test_a_relative_xdg_config_home_falls_back_to_home_config(
    sandbox: Sandbox,
) -> None:
    # rbw ignores a relative XDG_CONFIG_HOME, as the XDG spec says.
    sandbox.add_profile("personal", "me@example.com")

    result = sandbox.run(XDG_CONFIG_HOME="relative/config")

    assert result.returncode == 0, result.stderr
    assert sandbox.read("rofi-rbw.profile") == "personal"


def test_a_missing_rofi_rbw_notifies(sandbox: Sandbox) -> None:
    sandbox.add_profile("", "me@example.com")
    (sandbox.fakebin / "rofi-rbw").unlink()

    result = sandbox.run()

    assert result.returncode == 1
    assert "rofi-rbw" in (sandbox.read("notify-send.args") or "")
    assert sandbox.read("rofi.args") is None
