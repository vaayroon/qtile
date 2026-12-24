"""Contract tests for ``screenshot.sh``.

The script runs under dash with ``PATH`` limited to a ``fakebin`` directory:
``grim``, ``slurp``, ``satty``, ``wl-copy``, ``xdg-user-dir``, ``notify-send``
and ``date`` are recording fakes; ``mkdir``, ``mktemp``, ``rm`` and ``cat`` are
the real programs. Nothing is captured from, or copied to, the running session.
"""

import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT_SH = ROOT / "screenshot.sh"
SH = shutil.which("dash")

GEOMETRY = "10,20 300x400"
STAMP = "2026-11-30_10-00-00"

# Each fake records its arguments and, when it reads one, its stdin.
FAKES = {
    "grim": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/grim.args"
[ -n "${FAKE_GRIM_FAIL:-}" ] && exit 1
for last; do :; done
if [ "$last" = "-" ]; then printf 'IMAGE'; else printf 'IMAGE' > "$last"; fi
""",
    "slurp": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/slurp.args"
[ -n "${FAKE_SLURP_CANCEL:-}" ] && exit 1
printf '%s\\n' "$FAKE_GEOMETRY"
""",
    "satty": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/satty.args"
cat "$2" > "$FAKEBIN_LOG/satty.input"
""",
    "wl-copy": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/wl-copy.args"
cat > "$FAKEBIN_LOG/wl-copy.stdin"
""",
    "xdg-user-dir": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/xdg-user-dir.args"
printf '%s\\n' "$FAKE_PICTURES"
""",
    "notify-send": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/notify-send.args"
""",
    "date": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/date.args"
printf '%s\\n' "$FAKE_STAMP"
""",
}


@dataclass
class Sandbox:
    fakebin: Path
    log: Path
    home: Path
    pictures: Path
    tmp: Path

    def remove_program(self, name: str) -> None:
        (self.fakebin / name).unlink()

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        assert SH, "dash is required to check that screenshot.sh is POSIX sh"
        return subprocess.run(
            [SH, str(SCREENSHOT_SH), *args],
            env={
                "PATH": str(self.fakebin),
                "HOME": str(self.home),
                "FAKEBIN_LOG": str(self.log),
                "FAKE_GEOMETRY": GEOMETRY,
                "FAKE_PICTURES": str(self.pictures),
                "FAKE_STAMP": STAMP,
                "TMPDIR": str(self.tmp),
                **env,
            },
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def args(self, program: str) -> str | None:
        path = self.log / f"{program}.args"
        return path.read_text().rstrip("\n") if path.exists() else None

    def stdin(self, program: str) -> str:
        return (self.log / f"{program}.stdin").read_text()

    def satty_input(self) -> str:
        return (self.log / "satty.input").read_text()

    def saved(self, base: Path | None = None) -> list[Path]:
        directory = (base or self.pictures) / "Screenshots"
        return sorted(directory.glob("*.png")) if directory.exists() else []


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    fakebin = tmp_path / "fakebin"
    log = tmp_path / "log"
    home = tmp_path / "home"
    pictures = tmp_path / "pictures"
    tmp = tmp_path / "tmp"
    for directory in (fakebin, log, home, pictures, tmp):
        directory.mkdir()
    for name, body in FAKES.items():
        path = fakebin / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    for real in ("mkdir", "mktemp", "rm", "cat"):
        found = shutil.which(real)
        assert found, real
        (fakebin / real).symlink_to(found)
    return Sandbox(fakebin, log, home, pictures, tmp)


# --- Script text --------------------------------------------------------------


def test_shebang_is_posix_sh() -> None:
    assert SCREENSHOT_SH.read_text().splitlines()[0] == "#!/bin/sh"


def test_script_is_executable() -> None:
    assert SCREENSHOT_SH.stat().st_mode & stat.S_IXUSR


def test_script_parses_under_dash() -> None:
    assert SH, "dash is required to check that screenshot.sh is POSIX sh"
    result = subprocess.run(
        [SH, "-n", str(SCREENSHOT_SH)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


# --- With satty: the capture opens in the editor ------------------------------


def test_region_opens_in_satty(sandbox: Sandbox) -> None:
    result = sandbox.run("region")

    assert result.returncode == 0, result.stderr
    grim = sandbox.args("grim")
    assert grim is not None
    *grim_options, capture = grim.split()
    assert grim_options == ["-g", *GEOMETRY.split(), "-l", "1"]
    assert Path(capture).parent == sandbox.tmp
    assert sandbox.satty_input() == "IMAGE"
    satty = sandbox.args("satty")
    assert satty is not None
    argv = satty.split()
    assert argv[:2] == ["--filename", capture]
    # The capture is temporary: satty saves it where the user asks.
    assert list(sandbox.tmp.iterdir()) == []
    assert argv[argv.index("--copy-command") + 1] == "wl-copy"
    output = Path(argv[argv.index("--output-filename") + 1])
    assert output.parent == sandbox.pictures / "Screenshots"
    assert output.parent.is_dir()
    assert output.name == f"screenshot-{STAMP}.png"
    assert sandbox.args("date") == "+%Y-%m-%d_%H-%M-%S"
    # The capture is in the clipboard from the start, and satty copies it again
    # after each annotation. It saves only when the user asks it to.
    assert sandbox.args("wl-copy") == "--type image/png"
    assert sandbox.stdin("wl-copy") == "IMAGE"
    assert "--auto-copy" in argv
    assert sandbox.saved() == []


def test_full_captures_every_output_into_satty(sandbox: Sandbox) -> None:
    result = sandbox.run("full")

    assert result.returncode == 0, result.stderr
    grim = sandbox.args("grim")
    assert grim is not None
    assert grim.split()[:2] == ["-l", "1"]
    assert sandbox.args("slurp") is None
    assert sandbox.satty_input() == "IMAGE"
    assert sandbox.stdin("wl-copy") == "IMAGE"


def test_satty_still_opens_when_the_copy_fails_and_it_is_announced(
    sandbox: Sandbox,
) -> None:
    (sandbox.fakebin / "wl-copy").write_text("#!/bin/sh\nexit 1\n")

    result = sandbox.run("full")

    assert result.returncode == 0, result.stderr
    assert sandbox.satty_input() == "IMAGE"
    assert sandbox.args("notify-send") == (
        "Screenshot The capture could not be copied to the clipboard"
    )


@pytest.mark.parametrize(
    ("copy_fails", "copied"), [(False, "copied"), (True, "not copied")]
)
def test_a_satty_failure_saves_the_capture(
    sandbox: Sandbox, copy_fails: bool, copied: str
) -> None:
    # Such as a satty older than 0.21, which rejects --auto-copy.
    (sandbox.fakebin / "satty").write_text("#!/bin/sh\nexit 2\n")
    if copy_fails:
        (sandbox.fakebin / "wl-copy").write_text("#!/bin/sh\nexit 1\n")

    result = sandbox.run("full")

    (saved,) = sandbox.saved()
    assert saved.read_text() == "IMAGE"
    message = f"satty failed; saved {saved} ({copied})"
    assert result.returncode == 1
    assert result.stderr == f"screenshot: {message}\n"
    assert sandbox.args("notify-send") == f"Screenshot {message}"
    assert list(sandbox.tmp.iterdir()) == []


def test_a_satty_failure_keeps_what_satty_already_saved(sandbox: Sandbox) -> None:
    (sandbox.fakebin / "satty").write_text(
        '#!/bin/sh\nprintf ANNOTATED > "$4"\nexit 1\n'
    )

    result = sandbox.run("full")

    assert result.returncode == 1
    (saved,) = sandbox.saved()
    assert saved.read_text() == "ANNOTATED"


def test_closing_satty_without_saving_saves_and_announces_nothing(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run("full")

    assert result.returncode == 0, result.stderr
    assert sandbox.saved() == []
    assert sandbox.args("notify-send") is None


# --- Without satty: save to a file and copy to the clipboard ------------------


@pytest.mark.parametrize(
    ("mode", "grim_prefix"), [("region", f"-g {GEOMETRY} "), ("full", "")]
)
def test_without_satty_the_capture_is_saved_and_copied(
    sandbox: Sandbox, mode: str, grim_prefix: str
) -> None:
    sandbox.remove_program("satty")

    result = sandbox.run(mode)

    assert result.returncode == 0, result.stderr
    (saved,) = sandbox.saved()
    assert saved.name == f"screenshot-{STAMP}.png"
    assert saved.read_text() == "IMAGE"
    assert sandbox.args("grim") == f"{grim_prefix}{saved}"
    assert sandbox.args("wl-copy") == "--type image/png"
    assert sandbox.stdin("wl-copy") == "IMAGE"
    assert sandbox.args("notify-send") == f"-e Screenshot saved {saved} (copied)"


def test_without_satty_a_failed_copy_is_announced(sandbox: Sandbox) -> None:
    sandbox.remove_program("satty")
    (sandbox.fakebin / "wl-copy").write_text("#!/bin/sh\nexit 1\n")

    result = sandbox.run("full")

    assert result.returncode == 1
    (saved,) = sandbox.saved()
    assert sandbox.args("notify-send") == f"Screenshot saved {saved} (not copied)"


# --- Where captures go ---------------------------------------------------------


def test_without_xdg_user_dir_captures_go_to_home_pictures(sandbox: Sandbox) -> None:
    sandbox.remove_program("satty")
    sandbox.remove_program("xdg-user-dir")

    result = sandbox.run("full")

    assert result.returncode == 0, result.stderr
    assert len(sandbox.saved(sandbox.home / "Pictures")) == 1


def test_pictures_dir_is_asked_for_by_its_xdg_name(sandbox: Sandbox) -> None:
    sandbox.run("full")

    assert sandbox.args("xdg-user-dir") == "PICTURES"


# --- Cancel, missing tools and bad usage --------------------------------------


def test_cancelled_selection_takes_no_capture(sandbox: Sandbox) -> None:
    result = sandbox.run("region", FAKE_SLURP_CANCEL="1")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert sandbox.args("grim") is None
    assert sandbox.args("satty") is None
    assert sandbox.saved() == []


@pytest.mark.parametrize(
    ("mode", "missing"),
    [("region", "grim"), ("full", "grim"), ("region", "slurp"), ("region", "wl-copy")],
)
@pytest.mark.parametrize("with_satty", [True, False], ids=["satty", "no-satty"])
def test_missing_tool_is_reported(
    sandbox: Sandbox, mode: str, missing: str, with_satty: bool
) -> None:
    if not with_satty:
        sandbox.remove_program("satty")
    sandbox.remove_program(missing)

    result = sandbox.run(mode)

    assert result.returncode == 1
    assert result.stderr == f"screenshot: {missing} not found\n"
    # Run from a key binding, stderr is not seen: notify as well.
    assert sandbox.args("notify-send") == f"Screenshot {missing} not found"
    assert sandbox.saved() == []


def test_full_does_not_need_slurp(sandbox: Sandbox) -> None:
    sandbox.remove_program("slurp")

    result = sandbox.run("full")

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("args", [(), ("window",), ("region", "extra")])
def test_bad_usage_is_rejected(sandbox: Sandbox, args: tuple[str, ...]) -> None:
    result = sandbox.run(*args)

    assert result.returncode == 2
    assert result.stderr == "usage: screenshot.sh region [#RRGGBB] | full\n"
    assert sandbox.args("grim") is None


def test_without_notify_send_errors_still_reach_stderr(sandbox: Sandbox) -> None:
    sandbox.remove_program("notify-send")
    sandbox.remove_program("grim")

    result = sandbox.run("full")

    assert result.returncode == 1
    assert result.stderr == "screenshot: grim not found\n"


@pytest.mark.parametrize("with_satty", [True, False], ids=["satty", "no-satty"])
def test_failed_capture_is_reported_and_leaves_nothing(
    sandbox: Sandbox, with_satty: bool
) -> None:
    # Outside a wlroots session grim fails: satty must not open on nothing.
    if not with_satty:
        sandbox.remove_program("satty")

    result = sandbox.run("full", FAKE_GRIM_FAIL="1")

    assert result.returncode == 1
    assert result.stderr == "screenshot: grim could not capture the screen\n"
    assert sandbox.args("notify-send") == "Screenshot grim could not capture the screen"
    assert sandbox.args("satty") is None
    assert sandbox.args("wl-copy") is None
    assert sandbox.saved() == []
    assert list(sandbox.tmp.iterdir()) == []


def test_capture_in_the_same_second_keeps_the_earlier_one(sandbox: Sandbox) -> None:
    sandbox.remove_program("satty")
    first = sandbox.run("full")
    second = sandbox.run("full")
    third = sandbox.run("full")

    assert (first.returncode, second.returncode, third.returncode) == (0, 0, 0)
    assert [p.name for p in sandbox.saved()] == [
        f"screenshot-{STAMP}-1.png",
        f"screenshot-{STAMP}-2.png",
        f"screenshot-{STAMP}.png",
    ]


def test_the_selection_is_drawn_in_the_given_colour(sandbox: Sandbox) -> None:
    result = sandbox.run("region", "#4C7BD9")

    assert result.returncode == 0, result.stderr
    assert sandbox.args("slurp") == "-c #4C7BD9ff -s #4C7BD933"


def test_without_a_colour_slurp_uses_its_own(sandbox: Sandbox) -> None:
    assert sandbox.run("region").returncode == 0
    assert sandbox.args("slurp") == ""


@pytest.mark.parametrize("colour", ["blue", "#4C7BD", "#4C7BDG", "#4C7BD9ff"])
def test_a_wrong_colour_is_a_usage_error(sandbox: Sandbox, colour: str) -> None:
    # slurp would refuse it, which looks like a cancelled selection.
    assert sandbox.run("region", colour).returncode == 2
    assert sandbox.args("slurp") is None
