"""Contract tests for ``install.sh`` (uv-based bootstrap).

``install.sh`` runs against a hermetic sandbox: a copy of the script inside a
temporary repo, ``PATH`` limited to a ``fakebin`` directory and ``HOME`` inside
the temp dir. ``uv`` is a fake that records its arguments and fabricates
``.venv/bin/qtile``, so no network, no real venv and no sudo are involved.
"""

import hashlib
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = ROOT / "install.sh"
PORTALS_CONF = ROOT / "src" / "assets" / "portals" / "qtile-portals.conf"
MAKO_CONF = ROOT / "src" / "assets" / "mako" / "config"
BASH = "/bin/bash"
UV_INSTALL_CMD = "curl -LsSf https://astral.sh/uv/install.sh | sh"

# External tools install.sh needs besides bash builtins (--skip-session path).
TOOLS = ("dirname", "cat", "rm", "mv", "cp", "mkdir", "chmod", "readlink")
# Real tools the --nerd-font step needs (curl and fontconfig are faked).
FONT_TOOLS = ("mktemp", "tar", "xz", "gzip", "unzip", "find", "sha256sum")

# Fake uv: records its call and fabricates a venv the way a real sync would,
# including the pyvenv.cfg ``home`` of the interpreter it was told to use
# (FAKE_UV_HOME overrides it to emulate "uv picked another interpreter").
FAKE_UV = f"""#!{BASH}
printf 'uv\\n' >> "$FAKEBIN_LOG/order"
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/uv.args"
printf '%s\\n' "$UV_PROJECT_ENVIRONMENT" >> "$FAKEBIN_LOG/uv.env"
if [[ -e "$UV_PROJECT_ENVIRONMENT" ]]; then venv=present; else venv=absent; fi
if [[ -d "$UV_PROJECT_ENVIRONMENT.bak" ]]; then bak=present; else bak=absent; fi
printf 'venv=%s backup=%s\\n' "$venv" "$bak" >> "$FAKEBIN_LOG/uv.state"
if [[ -n "${{FAKE_UV_TERM:-}}" ]]; then  # emulate Ctrl-C/kill during the sync
    mkdir -p "$UV_PROJECT_ENVIRONMENT"
    : > "$UV_PROJECT_ENVIRONMENT/half-synced"
    kill -TERM "$PPID"
    exit 0
fi
if [[ -n "${{FAKE_UV_FAIL:-}}" ]]; then
    mkdir -p "$UV_PROJECT_ENVIRONMENT"
    : > "$UV_PROJECT_ENVIRONMENT/half-synced"
    exit 1
fi
python=""
while [[ $# -gt 0 ]]; do
    if [[ "$1" == "--python" ]]; then python="$2"; fi
    shift
done
if [[ -n "$UV_PROJECT_ENVIRONMENT" ]]; then
    mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
    printf '#!{BASH}\\n' > "$UV_PROJECT_ENVIRONMENT/bin/qtile"
    chmod +x "$UV_PROJECT_ENVIRONMENT/bin/qtile"
    python="$(command -v "$python")"
    printf 'home = %s\\n' "${{FAKE_UV_HOME:-$(dirname "$python")}}" \\
        > "$UV_PROJECT_ENVIRONMENT/pyvenv.cfg"
    cp "$FAKE_VENV_PYTHON_SCRIPT" "$UV_PROJECT_ENVIRONMENT/bin/python"
    chmod +x "$UV_PROJECT_ENVIRONMENT/bin/python"
fi
"""

# The venv python a fake sync leaves behind. Asked to build the Wayland ffi, it
# records the call and the wlroots headers it was given (FAKE_FFI_FAIL makes the
# build fail). Anything else runs FAKE_VENV_PYTHON, a real interpreter, when
# set, and fails otherwise.
FAKE_VENV_PYTHON = f"""#!{BASH}
if [[ "$1" == */tools/build_wayland_ffi.py ]]; then
    printf 'ffi\\n' >> "$FAKEBIN_LOG/order"
    printf '%s\\n' "$1" >> "$FAKEBIN_LOG/ffi.args"
    printf '%s\\n' "${{QTILE_WLROOTS_PATH-unset}}" >> "$FAKEBIN_LOG/ffi.env"
    [[ -z "${{FAKE_FFI_FAIL:-}}" ]] || exit 1
    exit 0
fi
[[ -n "${{FAKE_VENV_PYTHON:-}}" ]] && exec "$FAKE_VENV_PYTHON" "$@"
exit 1
"""

# Fake sudo: records the call and what was piped to it, never touches anything.
# FAKE_SUDO_FAIL=<word> makes the calls whose arguments contain <word> fail.
FAKE_SUDO = f"""#!{BASH}
printf 'sudo %s\\n' "$*" >> "$FAKEBIN_LOG/order"
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/sudo.args"
cat > "$FAKEBIN_LOG/sudo.stdin"
if [[ -n "${{FAKE_SUDO_FAIL:-}}" && " $* " == *" $FAKE_SUDO_FAIL "* ]]; then
    exit 1
fi
"""

# Fake apt-get: only has to exist; install.sh always calls it through sudo.
FAKE_APT_GET = f"""#!{BASH}
printf 'apt-get was called without sudo\\n' >> "$FAKEBIN_LOG/apt-get.called"
exit 1
"""

# Fake curl: records its arguments; with FAKE_CURL_SOURCE it "downloads" that
# file to the -o path, with FAKE_CURL_DIR the file named like the URL's last
# part, and with FAKE_CURL_FAIL it fails like a network error.
FAKE_CURL = f"""#!{BASH}
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/curl.called"
[[ -z "${{FAKE_CURL_FAIL:-}}" ]] || exit 22
out="" url=""
while [[ $# -gt 0 ]]; do
    if [[ "$1" == "-o" ]]; then out="$2"; shift; else url="$1"; fi
    shift
done
if [[ -n "${{FAKE_CURL_DIR:-}}" && -n "$out" ]]; then
    cp "$FAKE_CURL_DIR/${{url##*/}}" "$out"
elif [[ -n "${{FAKE_CURL_SOURCE:-}}" && -n "$out" ]]; then
    cp "$FAKE_CURL_SOURCE" "$out"
fi
exit 0
"""

# Fake fontconfig: fc-list prints FAKE_FC_LIST (the font is "installed" when
# it is not empty), or with FAKE_FC_FAMILIES (one per line) the family asked
# for when it is listed; fc-cache records the directory it was asked to scan.
FAKE_FC_LIST = f"""#!{BASH}
if [[ -n "${{FAKE_FC_FAMILIES:-}}" ]]; then
    while IFS= read -r family; do
        [[ "$family" == "$1" ]] && printf '%s\\n' "$family"
    done <<< "$FAKE_FC_FAMILIES"
    exit 0
fi
printf '%s' "${{FAKE_FC_LIST:-}}"
"""

FAKE_FC_CACHE = f"""#!{BASH}
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/fc-cache.args"
"""


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@dataclass
class Sandbox:
    root: Path
    repo: Path
    home: Path
    fakebin: Path
    log: Path

    def run(
        self,
        *args: str,
        env_extra: dict[str, str] | None = None,
        default_python: bool = False,
        session: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        """Run install.sh in the sandbox.

        PYTHON points at a fake unless default_python is set. The session
        entry is skipped unless session is set, in which case it is written
        to ``self.session_file`` (a temp path, so no sudo is involved).
        """
        env = {
            "PATH": str(self.fakebin),
            "HOME": str(self.home),
            "FAKEBIN_LOG": str(self.log),
            "QTILE_SESSION_FILE": str(self.session_file),
            "QTILE_WLROOTS_PATH": str(self.wlroots),
            "FAKE_VENV_PYTHON_SCRIPT": str(self.fakebin / ".venv-python"),
        }
        if not default_python:
            env["PYTHON"] = str(self.fakebin / "python3.14")
        env.update(env_extra or {})
        flags = [] if session else ["--skip-session"]
        return subprocess.run(
            [BASH, str(self.repo / "install.sh"), *flags, *args],
            env=env,
            capture_output=True,
            text=True,
            cwd=self.root,  # not the repo: install.sh must not rely on cwd
            stdin=subprocess.DEVNULL,  # the fake sudo reads stdin
            timeout=30,
            check=False,
        )

    def uv_calls(self) -> list[str]:
        path = self.log / "uv.args"
        return path.read_text().splitlines() if path.exists() else []

    def uv_env(self) -> list[str]:
        path = self.log / "uv.env"
        return path.read_text().splitlines() if path.exists() else []

    def order(self) -> list[str]:
        path = self.log / "order"
        return path.read_text().splitlines() if path.exists() else []

    def uv_states(self) -> list[str]:
        path = self.log / "uv.state"
        return path.read_text().splitlines() if path.exists() else []

    def ffi_builds(self) -> list[str]:
        path = self.log / "ffi.env"
        return path.read_text().splitlines() if path.exists() else []

    @property
    def wlroots(self) -> Path:
        return self.root / "wlroots-0.20"

    @property
    def session_file(self) -> Path:
        return self.root / "wayland-sessions" / "qtile-venv.desktop"

    @property
    def legacy_xsession_file(self) -> Path:
        # Where the X11 entry of earlier installs sits, next to session_file's
        # directory like /usr/share/xsessions next to /usr/share/wayland-sessions.
        return self.root / "xsessions" / "qtile-venv.desktop"

    @property
    def backup(self) -> Path:
        return self.repo / ".venv.bak"

    @property
    def sudo_called(self) -> bool:
        return (self.log / "sudo.args").exists()

    @property
    def python(self) -> Path:
        return self.fakebin / "python3.14"

    @property
    def venv(self) -> Path:
        return self.repo / ".venv"

    @property
    def curl_called(self) -> bool:
        return (self.log / "curl.called").exists()


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    repo = tmp_path / "repo"
    fakebin = tmp_path / "fakebin"
    home = tmp_path / "home"
    log = tmp_path / "log"
    for directory in (repo, fakebin, home, log, tmp_path / "wayland-sessions"):
        directory.mkdir()

    shutil.copy(INSTALL_SH, repo / "install.sh")
    (repo / "uv.lock").write_text("version = 1\n")
    (repo / ".env.example").write_text("MONITOR_ORDER=example\n")
    (repo / "src" / "assets" / "scratchpad").mkdir(parents=True)
    (repo / "src" / "config.py").write_text("")
    (repo / "src" / "assets" / "scratchpad" / "scratchpad-toggle.sh").write_text("")
    (repo / "src" / "assets" / "portals").mkdir()
    shutil.copy(PORTALS_CONF, repo / "src" / "assets" / "portals")
    (repo / "src" / "assets" / "mako").mkdir()
    shutil.copy(MAKO_CONF, repo / "src" / "assets" / "mako")

    for tool in TOOLS:
        found = shutil.which(tool)
        assert found, f"{tool} not found on the host"
        (fakebin / tool).symlink_to(found)
    _write_executable(fakebin / "python3.14", f"#!{BASH}\nexit 0\n")
    _write_executable(fakebin / "uv", FAKE_UV)
    _write_executable(fakebin / ".venv-python", FAKE_VENV_PYTHON)
    (tmp_path / "wlroots-0.20" / "wlr").mkdir(parents=True)
    (tmp_path / "wlroots-0.20" / "wlr" / "config.h").write_text(
        "#define WLR_HAS_XWAYLAND 1\n"
    )
    _write_executable(fakebin / "curl", FAKE_CURL)  # must never be called
    _write_executable(fakebin / "sudo", FAKE_SUDO)
    _write_executable(fakebin / "apt-get", FAKE_APT_GET)
    _write_executable(fakebin / "fc-list", FAKE_FC_LIST)
    _write_executable(fakebin / "fc-cache", FAKE_FC_CACHE)
    for tool in FONT_TOOLS:
        found = shutil.which(tool)
        assert found, f"{tool} not found on the host"
        (fakebin / tool).symlink_to(found)
    (repo / "packages").mkdir()
    (repo / "packages" / "apt.txt").write_text(
        "# comment line\n\npkg-one\n  pkg-two   # trailing comment\nlib.three+x"
    )

    return Sandbox(tmp_path, repo, home, fakebin, log)


# --- Preconditions ------------------------------------------------------------


def test_missing_uv_fails_with_the_official_install_command(sandbox: Sandbox) -> None:
    (sandbox.fakebin / "uv").unlink()
    result = sandbox.run()
    assert result.returncode != 0
    assert "uv not found" in result.stderr
    assert UV_INSTALL_CMD in result.stderr


def test_missing_uv_has_no_side_effects_and_never_runs_curl(sandbox: Sandbox) -> None:
    (sandbox.fakebin / "uv").unlink()
    sandbox.run()
    assert not sandbox.venv.exists()
    assert not (sandbox.repo / ".env").exists()
    assert not (sandbox.home / ".local").exists()
    assert not sandbox.curl_called


def test_missing_uv_lock_fails_naming_the_file(sandbox: Sandbox) -> None:
    (sandbox.repo / "uv.lock").unlink()
    result = sandbox.run()
    assert result.returncode != 0
    assert "uv.lock" in result.stderr
    assert sandbox.uv_calls() == []


SYSTEM_PYTHON = Path("/usr/bin/python3.14")


@pytest.mark.skipif(not SYSTEM_PYTHON.exists(), reason="needs /usr/bin/python3.14")
def test_default_interpreter_is_the_system_python_not_whatever_is_on_path(
    sandbox: Sandbox,
) -> None:
    # fakebin/python3.14 plays the Homebrew/pyenv Python that sits early on PATH.
    result = sandbox.run(default_python=True)
    assert result.returncode == 0, result.stderr
    assert sandbox.uv_calls() == [
        f"sync --locked --no-dev --project {sandbox.repo} --python {SYSTEM_PYTHON}"
    ]


def test_sync_that_used_another_interpreter_fails_before_writing_anything(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run(env_extra={"FAKE_UV_HOME": "/home/linuxbrew/.linuxbrew/bin"})
    assert result.returncode != 0
    assert "pyvenv.cfg" in result.stderr
    assert "/home/linuxbrew/.linuxbrew/bin" in result.stderr
    assert str(sandbox.fakebin) in result.stderr  # the interpreter it expected
    assert not (sandbox.repo / ".env").exists()
    assert not (sandbox.home / ".local").exists()


def test_venv_home_may_be_the_resolved_dir_of_a_symlinked_interpreter(
    sandbox: Sandbox,
) -> None:
    real_dir = sandbox.root / "cellar"
    real_dir.mkdir()
    _write_executable(real_dir / "python3.14", f"#!{BASH}\nexit 0\n")
    link = sandbox.fakebin / "python-brew"
    link.symlink_to(real_dir / "python3.14")
    result = sandbox.run(env_extra={"PYTHON": str(link), "FAKE_UV_HOME": str(real_dir)})
    assert result.returncode == 0, result.stderr


def test_missing_python_interpreter_fails(sandbox: Sandbox) -> None:
    result = sandbox.run(env_extra={"PYTHON": "python-does-not-exist"})
    assert result.returncode != 0
    assert "python-does-not-exist not found" in result.stderr
    assert sandbox.uv_calls() == []


# --- uv sync ------------------------------------------------------------------


def test_default_run_syncs_runtime_only_from_the_lock(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert sandbox.uv_calls() == [
        f"sync --locked --no-dev --project {sandbox.repo} --python {sandbox.python}"
    ]
    assert sandbox.uv_env() == [str(sandbox.venv)]
    assert (sandbox.venv / "bin" / "qtile").exists()
    assert not sandbox.curl_called


def test_dev_flag_drops_no_dev(sandbox: Sandbox) -> None:
    result = sandbox.run("--dev")
    assert result.returncode == 0, result.stderr
    assert sandbox.uv_calls() == [
        f"sync --locked --project {sandbox.repo} --python {sandbox.python}"
    ]


def test_python_env_var_selects_the_interpreter(sandbox: Sandbox) -> None:
    _write_executable(sandbox.fakebin / "python3.13", f"#!{BASH}\nexit 0\n")
    result = sandbox.run(env_extra={"PYTHON": "python3.13"})
    assert result.returncode == 0, result.stderr
    assert "--python python3.13" in sandbox.uv_calls()[0]


def test_force_moves_the_venv_aside_then_drops_the_backup_on_success(
    sandbox: Sandbox,
) -> None:
    sandbox.venv.mkdir()
    (sandbox.venv / "stale-marker").write_text("old")
    result = sandbox.run("--force")
    assert result.returncode == 0, result.stderr
    # uv saw no venv (it builds a new one) and the old one safe next to it.
    assert sandbox.uv_states() == ["venv=absent backup=present"]
    assert not (sandbox.venv / "stale-marker").exists()
    assert (sandbox.venv / "bin" / "qtile").exists()
    assert not sandbox.backup.exists()


def test_force_without_an_existing_venv_just_syncs(sandbox: Sandbox) -> None:
    result = sandbox.run("--force")
    assert result.returncode == 0, result.stderr
    assert sandbox.uv_states() == ["venv=absent backup=absent"]
    assert not sandbox.backup.exists()


def _old_venv(sandbox: Sandbox) -> None:
    sandbox.venv.mkdir()
    (sandbox.venv / "stale-marker").write_text("old")


def _assert_old_venv_restored(sandbox: Sandbox) -> None:
    assert (sandbox.venv / "stale-marker").read_text() == "old"
    assert not (sandbox.venv / "half-synced").exists()
    assert not sandbox.backup.exists()


def test_force_restores_the_old_venv_when_uv_sync_fails(sandbox: Sandbox) -> None:
    _old_venv(sandbox)
    result = sandbox.run("--force", env_extra={"FAKE_UV_FAIL": "1"})
    assert result.returncode != 0
    assert "restored" in result.stderr
    _assert_old_venv_restored(sandbox)
    assert not (sandbox.repo / ".env").exists()


def test_force_restores_the_old_venv_when_interrupted_mid_sync(
    sandbox: Sandbox,
) -> None:
    _old_venv(sandbox)
    result = sandbox.run("--force", env_extra={"FAKE_UV_TERM": "1"})
    assert result.returncode != 0
    assert "Interrupted" in result.stderr
    _assert_old_venv_restored(sandbox)


def test_force_restores_the_old_venv_when_sync_leaves_no_qtile(
    sandbox: Sandbox,
) -> None:
    _old_venv(sandbox)
    _write_executable(sandbox.fakebin / "uv", f"#!{BASH}\nexit 0\n")
    result = sandbox.run("--force")
    assert result.returncode != 0
    _assert_old_venv_restored(sandbox)


def test_force_restores_the_old_venv_when_the_interpreter_is_wrong(
    sandbox: Sandbox,
) -> None:
    _old_venv(sandbox)
    result = sandbox.run("--force", env_extra={"FAKE_UV_HOME": "/elsewhere/bin"})
    assert result.returncode != 0
    assert "pyvenv.cfg" in result.stderr
    _assert_old_venv_restored(sandbox)


def test_force_refuses_to_overwrite_an_existing_backup(sandbox: Sandbox) -> None:
    _old_venv(sandbox)
    sandbox.backup.mkdir()
    (sandbox.backup / "precious").write_text("mine")
    result = sandbox.run("--force")
    assert result.returncode != 0
    assert ".venv.bak" in result.stderr
    assert (sandbox.venv / "stale-marker").read_text() == "old"
    assert (sandbox.backup / "precious").read_text() == "mine"
    assert sandbox.uv_calls() == []


def test_failed_sync_without_force_exits_before_writing_anything(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run(session=True, env_extra={"FAKE_UV_FAIL": "1"})
    assert result.returncode != 0
    assert len(sandbox.uv_calls()) == 1
    assert not (sandbox.repo / ".env").exists()
    assert not sandbox.session_file.exists()
    assert not (sandbox.home / ".local").exists()


def test_rerun_without_force_keeps_the_venv_and_resyncs(sandbox: Sandbox) -> None:
    sandbox.venv.mkdir()
    (sandbox.venv / "marker").write_text("kept")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert (sandbox.venv / "marker").exists()
    assert len(sandbox.uv_calls()) == 1  # uv sync is what converges it


def test_fails_when_uv_sync_leaves_no_qtile_binary(sandbox: Sandbox) -> None:
    _write_executable(sandbox.fakebin / "uv", f"#!{BASH}\nexit 0\n")
    result = sandbox.run()
    assert result.returncode != 0
    assert "qtile" in result.stderr


# --- Wayland backend (ffi) -----------------------------------------------------

DEFAULT_WLROOTS = "/usr/local/include/wlroots-0.20"


def test_ffi_is_built_with_the_venv_python_after_the_sync(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert sandbox.order() == ["uv", "ffi"]
    assert (sandbox.log / "ffi.args").read_text().splitlines() == [
        str(sandbox.repo / "tools" / "build_wayland_ffi.py")
    ]
    assert sandbox.ffi_builds() == [str(sandbox.wlroots)]


def test_ffi_defaults_to_the_wlroots_headers_installed_from_source(
    sandbox: Sandbox,
) -> None:
    # An empty value keeps the default, like QTILE_SESSION_FILE. install.sh
    # never reads the headers itself (the builder checks them), so this holds
    # whether or not this host has wlroots 0.20 in /usr/local.
    result = sandbox.run(env_extra={"QTILE_WLROOTS_PATH": ""})
    assert result.returncode == 0, result.stderr
    assert sandbox.ffi_builds() == [DEFAULT_WLROOTS]


def test_ffi_build_receives_a_custom_headers_path_unchecked(sandbox: Sandbox) -> None:
    # The builder reports missing headers (tests/test_build_wayland_ffi.py).
    elsewhere = str(sandbox.root / "no-wlroots")
    result = sandbox.run(env_extra={"QTILE_WLROOTS_PATH": elsewhere})
    assert result.returncode == 0, result.stderr
    assert sandbox.ffi_builds() == [elsewhere]


def test_failed_ffi_build_stops_before_writing_anything(sandbox: Sandbox) -> None:
    result = sandbox.run(session=True, env_extra={"FAKE_FFI_FAIL": "1"})
    assert result.returncode != 0
    assert "Wayland backend" in result.stderr
    assert str(sandbox.repo / "tools" / "build_wayland_ffi.py") in result.stderr
    assert "docs/setup/ubuntu.md" in result.stderr
    assert not (sandbox.repo / ".env").exists()
    assert not sandbox.session_file.exists()
    assert not (sandbox.home / ".local").exists()


def test_force_restores_the_old_venv_when_the_ffi_cannot_be_built(
    sandbox: Sandbox,
) -> None:
    _old_venv(sandbox)
    result = sandbox.run("--force", env_extra={"FAKE_FFI_FAIL": "1"})
    assert result.returncode != 0
    assert "restored" in result.stderr
    _assert_old_venv_restored(sandbox)


@pytest.mark.parametrize(
    "package", ["xdg-desktop-portal-wlr", "xdg-desktop-portal-gtk"]
)
def test_apt_list_has_the_portals_qtile_portals_conf_names(package: str) -> None:
    assert package in (ROOT / "packages" / "apt.txt").read_text().split()


def test_portal_config_sends_screen_capture_to_wlr_and_the_rest_to_gtk() -> None:
    # Parsed by hand: configparser lower-cases the keys, which are case-sensitive.
    lines = [
        line.strip()
        for line in PORTALS_CONF.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert lines[0] == "[preferred]"
    assert dict(line.split("=", 1) for line in lines[1:]) == {
        "default": "gtk",
        "org.freedesktop.impl.portal.ScreenCast": "wlr",
        "org.freedesktop.impl.portal.Screenshot": "wlr",
    }


def test_portal_config_is_installed_for_the_user_without_sudo(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    installed = sandbox.home / ".config" / "xdg-desktop-portal" / "qtile-portals.conf"
    assert installed.read_text() == PORTALS_CONF.read_text()
    assert not sandbox.sudo_called


def test_portal_config_honours_xdg_config_home(sandbox: Sandbox) -> None:
    config_home = sandbox.root / "xdg-config"
    result = sandbox.run(env_extra={"XDG_CONFIG_HOME": str(config_home)})
    assert result.returncode == 0, result.stderr
    installed = config_home / "xdg-desktop-portal" / "qtile-portals.conf"
    assert installed.read_text() == PORTALS_CONF.read_text()


def test_an_unwritable_portal_config_dir_only_warns(sandbox: Sandbox) -> None:
    # A file where the config directory should be: mkdir fails even for root.
    (sandbox.home / ".config").write_text("not a directory\n")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "screen sharing needs it" in result.stdout
    assert not sandbox.sudo_called


def _portal_target(sandbox: Sandbox) -> Path:
    return sandbox.home / ".config" / "xdg-desktop-portal" / "qtile-portals.conf"


def _hint(stdout: str, marker: str) -> list[str]:
    line = next(line for line in stdout.splitlines() if marker in line)
    return shlex.split(line.split(marker, 1)[1])


def test_a_failed_portal_copy_leaves_no_partial_file(sandbox: Sandbox) -> None:
    # This cp fails on the portal config after writing part of it, and stays
    # the real cp for everything else (the fake uv copies with it too).
    real_cp = shutil.which("cp")
    (sandbox.fakebin / "cp").unlink()
    _write_executable(
        sandbox.fakebin / "cp",
        f"""#!{BASH}
case "$1" in
    */qtile-portals.conf)
        printf partial > "${{@: -1}}"
        echo "cp: error writing: No space left on device" >&2
        exit 1 ;;
esac
exec {real_cp} "$@"
""",
    )
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "screen sharing needs it" in result.stdout
    # The tool's own reason still reaches the user.
    assert "No space left on device" in result.stderr
    assert list(_portal_target(sandbox).parent.iterdir()) == []


def test_portal_hints_quote_paths_with_spaces(sandbox: Sandbox) -> None:
    config_home = sandbox.root / "my config"
    target = config_home / "xdg-desktop-portal" / "qtile-portals.conf"
    target.parent.mkdir(parents=True)
    target.write_text("[preferred]\ndefault=kde\n")
    result = sandbox.run(env_extra={"XDG_CONFIG_HOME": str(config_home)})
    assert result.returncode == 0, result.stderr
    assert _hint(result.stdout, "Compare them: ") == [
        "diff",
        str(sandbox.repo / "src" / "assets" / "portals" / "qtile-portals.conf"),
        str(target),
    ]


@pytest.mark.parametrize("kind", ["directory", "broken-symlink", "unreadable"])
def test_a_portal_target_that_is_not_a_readable_file_is_kept_and_named(
    sandbox: Sandbox, kind: str
) -> None:
    target = _portal_target(sandbox)
    target.parent.mkdir(parents=True)
    if kind == "directory":
        target.mkdir()
    elif kind == "broken-symlink":
        target.symlink_to(sandbox.root / "nowhere.conf")
    else:
        target.write_text("[preferred]\n")
        target.chmod(0o000)
    try:
        if kind == "unreadable" and os.access(target, os.R_OK):
            pytest.skip("running as root: every file is readable")
        result = sandbox.run()
    finally:
        if kind == "unreadable":
            target.chmod(0o644)
    assert result.returncode == 0, result.stderr
    assert "is not a readable file" in result.stdout
    # cp cannot fix any of these (it would copy into a directory, or fail on
    # an unreadable file), so the hint is to move it away and re-run.
    line = next(x for x in result.stdout.splitlines() if "is not a readable file" in x)
    assert "re-run ./install.sh" in line
    assert line.endswith(
        "Screen sharing needs a readable file there:"
        " move it away, then re-run ./install.sh."
    )
    assert " cp " not in line
    assert "differs" not in result.stdout
    assert "bash:" not in result.stderr
    assert not (sandbox.root / "nowhere.conf").exists()


def test_a_different_portal_config_is_kept_with_a_warning(sandbox: Sandbox) -> None:
    installed = sandbox.home / ".config" / "xdg-desktop-portal" / "qtile-portals.conf"
    installed.parent.mkdir(parents=True)
    installed.write_text("[preferred]\ndefault=kde\n")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert installed.read_text() == "[preferred]\ndefault=kde\n"
    assert str(installed) in result.stdout
    assert "src/assets/portals/qtile-portals.conf" in result.stdout


def test_an_identical_portal_config_is_left_alone_quietly(sandbox: Sandbox) -> None:
    installed = sandbox.home / ".config" / "xdg-desktop-portal" / "qtile-portals.conf"
    installed.parent.mkdir(parents=True)
    installed.write_text(PORTALS_CONF.read_text())
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "differs" not in result.stdout
    assert "Installing the screen-sharing portal config" not in result.stdout
    assert installed.read_text() == PORTALS_CONF.read_text()


def test_mako_config_times_out_normal_notifications_but_keeps_critical_ones() -> None:
    # mako's own default-timeout is 0: notifications stay until clicked.
    sections: dict[str, dict[str, str]] = {"": {}}
    current = ""
    for raw in MAKO_CONF.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            current = line
            sections[current] = {}
        else:
            key, value = line.split("=", 1)
            sections[current][key] = value
    assert sections == {
        "": {"include": "~/.config/mako/qtile-theme", "default-timeout": "5000"},
        "[urgency=critical]": {"default-timeout": "0"},
    }


def test_mako_config_is_installed_for_the_user_without_sudo(
    sandbox: Sandbox,
) -> None:
    config_home = sandbox.root / "xdg-config"
    result = sandbox.run(env_extra={"XDG_CONFIG_HOME": str(config_home)})
    assert result.returncode == 0, result.stderr
    assert "Installing the notification config" in result.stdout
    assert (config_home / "mako" / "config").read_text() == MAKO_CONF.read_text()
    assert not sandbox.sudo_called


def test_a_different_mako_config_is_kept_with_a_warning(sandbox: Sandbox) -> None:
    installed = sandbox.home / ".config" / "mako" / "config"
    installed.parent.mkdir(parents=True)
    installed.write_text("default-timeout=10000\n")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert installed.read_text() == "default-timeout=10000\n"
    line = next(x for x in result.stdout.splitlines() if str(installed) in x)
    assert "differs from src/assets/mako/config; kept it" in line
    # The portal config was installed fresh, so it has no warning of its own.
    assert "qtile-portals.conf differs" not in result.stdout


def test_mako_config_takes_the_theme_colours_first() -> None:
    # Global options only work before the first [section].
    settings = [
        line
        for line in MAKO_CONF.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert settings[0] == "include=~/.config/mako/qtile-theme"


def test_an_empty_theme_file_is_written_where_the_mako_include_points(
    sandbox: Sandbox,
) -> None:
    # mako does not start when a file it includes is missing, and its include
    # takes only ~/ or absolute paths, so the file sits at ~/.config even when
    # XDG_CONFIG_HOME moves the rest.
    config_home = sandbox.root / "xdg-config"
    result = sandbox.run(env_extra={"XDG_CONFIG_HOME": str(config_home)})
    assert result.returncode == 0, result.stderr
    assert (config_home / "mako" / "config").is_file()
    included = sandbox.home / ".config" / "mako" / "qtile-theme"
    assert included.read_text() == ""
    assert "include=~/.config/mako/qtile-theme" in MAKO_CONF.read_text()


def test_the_mako_theme_file_written_by_a_switch_is_kept(sandbox: Sandbox) -> None:
    theme = sandbox.home / ".config" / "mako" / "qtile-theme"
    theme.parent.mkdir(parents=True)
    theme.write_text("background-color=#1D2025\n")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert theme.read_text() == "background-color=#1D2025\n"


def test_apt_list_drops_the_x_server_the_wayland_session_no_longer_needs() -> None:
    packages = (ROOT / "packages" / "apt.txt").read_text().split()
    assert "xserver-xorg" not in packages
    assert "xwayland" in packages  # X11 apps still run, through Xwayland


def test_usage_documents_the_wlroots_headers(sandbox: Sandbox) -> None:
    result = sandbox.run("--help")
    assert result.returncode == 0
    assert "QTILE_WLROOTS_PATH" in result.stdout
    assert f"default: {DEFAULT_WLROOTS}" in result.stdout


@pytest.mark.parametrize(
    "package",
    [
        # wlroots 0.20.2 from source: toolchain and the dependencies its meson
        # build found with -Dbackends=drm,libinput,x11 -Dxwayland=enabled.
        "build-essential",
        "meson",
        "ninja-build",
        "pkg-config",
        "glslang-tools",
        "hwdata",
        "libdisplay-info-dev",
        "libdrm-dev",
        "libegl-dev",
        "libgbm-dev",
        "libgles-dev",
        "libinput-dev",
        "liblcms2-dev",
        "libliftoff-dev",
        "libpixman-1-dev",
        "libseat-dev",
        "libudev-dev",
        "libvulkan-dev",
        "libwayland-dev",
        "libxkbcommon-dev",
        "wayland-protocols",
        "xwayland",
        "libxcb1-dev",
        "libxcb-composite0-dev",
        "libxcb-dri3-dev",
        "libxcb-errors-dev",
        "libxcb-ewmh-dev",
        "libxcb-icccm4-dev",
        "libxcb-present-dev",
        "libxcb-render0-dev",
        "libxcb-render-util0-dev",
        "libxcb-res0-dev",
        "libxcb-shm0-dev",
        "libxcb-xfixes0-dev",
        "libxcb-xinput-dev",
        # The Qtile ffi: Python.h and cairo headers.
        "python3.14-dev",
        "libcairo2-dev",
    ],
)
def test_shipped_package_list_has_the_wayland_build_dependencies(
    package: str,
) -> None:
    assert package in _shipped_packages()


def test_venv_has_setuptools_for_the_ffi_build() -> None:
    # Qtile's build script imports setuptools, which a uv venv does not seed.
    pyproject = (ROOT / "pyproject.toml").read_text()
    dependencies = pyproject.split("dependencies = [", 1)[1].split("]", 1)[0]
    assert re.search(r'^\s*"setuptools[^"]*",', dependencies, re.MULTILINE)
    assert 'name = "setuptools"' in (ROOT / "uv.lock").read_text()


# --- Behavior kept from the pip-based script ----------------------------------


def test_env_file_is_created_from_the_example_when_absent(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert (sandbox.repo / ".env").read_text() == "MONITOR_ORDER=example\n"


def test_existing_env_file_is_left_untouched(sandbox: Sandbox) -> None:
    (sandbox.repo / ".env").write_text("MONITOR_ORDER=mine\n")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert (sandbox.repo / ".env").read_text() == "MONITOR_ORDER=mine\n"


def test_session_entry_starts_the_venv_qtile_on_wayland_from_the_repo(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run(session=True)
    assert result.returncode == 0, result.stderr
    assert f"Registering Wayland session entry at {sandbox.session_file}" in (
        result.stdout
    )
    assert sandbox.session_file.read_text().splitlines() == [
        "[Desktop Entry]",
        # Not "Qtile (venv)": the X11 fallback install (x11 branch) uses that
        # name, and the login screen would show two identical entries.
        "Name=Qtile (Wayland)",
        "Comment=Qtile Wayland Session",
        "Type=Application",
        "Keywords=wm;tiling",
        "DesktopNames=qtile",
        f"Path={sandbox.repo}",
        f"Exec={sandbox.venv}/bin/qtile start -b wayland"
        f" -c {sandbox.repo}/src/config.py",
    ]
    assert not sandbox.sudo_called  # the directory is writable


def test_session_entry_uses_sudo_when_the_directory_is_not_writable(
    sandbox: Sandbox,
) -> None:
    sandbox.session_file.parent.chmod(0o555)
    try:
        result = sandbox.run(session=True)
    finally:
        sandbox.session_file.parent.chmod(0o755)
    assert result.returncode == 0, result.stderr
    assert (sandbox.log / "sudo.args").read_text().split() == [
        "tee",
        str(sandbox.session_file),
    ]
    assert (
        f"Exec={sandbox.venv}/bin/qtile start"
        in (sandbox.log / "sudo.stdin").read_text()
    )


def test_session_entry_uses_sudo_when_the_existing_file_is_not_writable(
    sandbox: Sandbox,
) -> None:
    # A root-owned entry left by an earlier sudo run, in a writable directory:
    # truncating it needs write access to the file, not to the directory.
    sandbox.session_file.write_text("stale\n")
    sandbox.session_file.chmod(0o444)
    try:
        result = sandbox.run(session=True)
    finally:
        sandbox.session_file.chmod(0o644)
    assert result.returncode == 0, result.stderr
    assert (sandbox.log / "sudo.args").read_text().split() == [
        "tee",
        str(sandbox.session_file),
    ]
    assert sandbox.session_file.read_text() == "stale\n"  # fake sudo writes nothing


def test_session_entry_skips_sudo_when_the_existing_file_is_writable(
    sandbox: Sandbox,
) -> None:
    # Overwriting an existing file only needs write access to the file itself.
    sandbox.session_file.write_text("stale\n")
    sandbox.session_file.parent.chmod(0o555)
    try:
        result = sandbox.run(session=True)
    finally:
        sandbox.session_file.parent.chmod(0o755)
    assert result.returncode == 0, result.stderr
    assert not sandbox.sudo_called
    assert f"Exec={sandbox.venv}/bin/qtile start" in sandbox.session_file.read_text()


DEFAULT_SESSION_FILE = Path("/usr/share/wayland-sessions/qtile-venv.desktop")


@pytest.mark.skipif(
    os.access(DEFAULT_SESSION_FILE.parent, os.W_OK),
    reason="the default sessions dir is writable, so the real entry would be written",
)
def test_empty_session_file_override_falls_back_to_the_default_path(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run(session=True, env_extra={"QTILE_SESSION_FILE": ""})
    assert result.returncode == 0, result.stderr
    assert (
        f"Registering Wayland session entry at {DEFAULT_SESSION_FILE}" in result.stdout
    )
    # The default dir is not writable here, so the fake sudo gets the write.
    assert (sandbox.log / "sudo.args").read_text().split() == [
        "tee",
        str(DEFAULT_SESSION_FILE),
    ]
    assert not sandbox.session_file.exists()


def test_old_skip_xsession_flag_fails_and_names_the_new_one(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run("--skip-xsession", session=True)
    assert result.returncode != 0
    assert "--skip-xsession was renamed to --skip-session" in result.stderr
    assert sandbox.uv_calls() == []
    assert not sandbox.session_file.exists()


def test_old_xsession_file_variable_fails_before_any_work_and_names_the_new_one(
    sandbox: Sandbox,
) -> None:
    # Like the old flag: the caller set a destination on purpose (often to
    # avoid a system file), so falling back to the default would ignore it.
    old = sandbox.root / "xsessions" / "custom.desktop"
    result = sandbox.run(session=True, env_extra={"QTILE_XSESSION_FILE": str(old)})
    assert result.returncode != 0
    assert "QTILE_XSESSION_FILE was renamed to QTILE_SESSION_FILE" in result.stderr
    assert sandbox.uv_calls() == []
    assert not old.exists()
    assert not sandbox.session_file.exists()
    assert not sandbox.sudo_called


def test_empty_old_xsession_file_variable_is_not_an_error(sandbox: Sandbox) -> None:
    result = sandbox.run(session=True, env_extra={"QTILE_XSESSION_FILE": ""})
    assert result.returncode == 0, result.stderr
    assert sandbox.session_file.exists()


def _removal_command(stdout: str) -> list[str]:
    line = next(line for line in stdout.splitlines() if "Remove it: " in line)
    return shlex.split(line.split("Remove it: ", 1)[1])


def test_leftover_x_session_entry_is_reported_and_kept(sandbox: Sandbox) -> None:
    sandbox.legacy_xsession_file.parent.mkdir()
    sandbox.legacy_xsession_file.write_text("[Desktop Entry]\n")
    result = sandbox.run(session=True)
    assert result.returncode == 0, result.stderr
    assert str(sandbox.legacy_xsession_file) in result.stdout
    assert _removal_command(result.stdout) == [
        "sudo",
        "rm",
        str(sandbox.legacy_xsession_file),
    ]
    assert sandbox.legacy_xsession_file.read_text() == "[Desktop Entry]\n"
    assert not sandbox.sudo_called


def test_leftover_entry_removal_command_survives_spaces_in_the_path(
    sandbox: Sandbox,
) -> None:
    base = sandbox.root / "my share"
    session = base / "wayland-sessions" / "qtile-venv.desktop"
    legacy = base / "xsessions" / "qtile-venv.desktop"
    session.parent.mkdir(parents=True)
    legacy.parent.mkdir()
    legacy.write_text("[Desktop Entry]\n")
    result = sandbox.run(session=True, env_extra={"QTILE_SESSION_FILE": str(session)})
    assert result.returncode == 0, result.stderr
    assert _removal_command(result.stdout) == ["sudo", "rm", str(legacy)]


def test_leftover_entry_is_only_looked_for_next_to_a_wayland_sessions_dir(
    sandbox: Sandbox,
) -> None:
    # A custom entry outside a wayland-sessions directory has no X11
    # counterpart to look for, even if some xsessions directory sits nearby.
    custom = sandbox.root / "custom" / "qtile.desktop"
    custom.parent.mkdir()
    sandbox.legacy_xsession_file.parent.mkdir()
    sandbox.legacy_xsession_file.write_text("[Desktop Entry]\n")
    (sandbox.root / "custom" / "xsessions").mkdir()
    result = sandbox.run(session=True, env_extra={"QTILE_SESSION_FILE": str(custom)})
    assert result.returncode == 0, result.stderr
    assert custom.exists()
    assert "xsessions" not in result.stdout


def test_no_x_session_warning_without_a_leftover_entry(sandbox: Sandbox) -> None:
    result = sandbox.run(session=True)
    assert result.returncode == 0, result.stderr
    assert "xsessions" not in result.stdout


def test_next_steps_offer_a_nested_wayland_test_not_xephyr(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert (
        f"{sandbox.venv}/bin/qtile start -b wayland -c {sandbox.repo}/src/config.py"
        in result.stdout
    )
    assert "xephyr" not in result.stdout.lower()


def test_skip_session_writes_no_session_entry_and_never_calls_sudo(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert not sandbox.session_file.exists()
    assert not sandbox.sudo_called


def _with_desktop_generator(sandbox: Sandbox) -> dict[str, str]:
    """Copy the real generator, its modules and the shipped registry into the
    sandbox; return the env that gives the fake venv a real python."""
    shutil.copytree(
        ROOT / "src" / "utils",
        sandbox.repo / "src" / "utils",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    generator = Path("tools") / "generate_scratchpad_desktops.py"
    (sandbox.repo / "tools").mkdir()
    shutil.copy(ROOT / generator, sandbox.repo / generator)
    shutil.copy(ROOT / "scratchpads.toml", sandbox.repo)
    return {"FAKE_VENV_PYTHON": sys.executable}


def test_rofi_launchers_are_written_for_every_shipped_scratchpad(
    sandbox: Sandbox,
) -> None:
    applications = sandbox.home / ".local/share/applications"
    applications.mkdir(parents=True)
    legacy = applications / "qtile-scratchpad.desktop"
    legacy.write_text("[Desktop Entry]\nExec=/old/scratchpad-toggle.sh\n")

    result = sandbox.run(env_extra=_with_desktop_generator(sandbox))

    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in applications.iterdir()) == [
        "qtile-scratchpad-calc.desktop",
        "qtile-scratchpad-files.desktop",
        "qtile-scratchpad-private.desktop",
        "qtile-scratchpad-term.desktop",
    ]
    term = (applications / "qtile-scratchpad-term.desktop").read_text()
    toggle = sandbox.repo / "src/assets/scratchpad/scratchpad-toggle.sh"
    assert f'Exec="{toggle}" term' in term.splitlines()
    assert "Name=Scratchpad Terminal" in term.splitlines()


def test_rofi_launcher_failure_only_warns(sandbox: Sandbox) -> None:
    # Without FAKE_VENV_PYTHON the fake venv python fails to run the generator.
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "Could not write the rofi launchers" in result.stdout
    assert "Done." in result.stdout


def test_unknown_flag_is_rejected_before_touching_anything(sandbox: Sandbox) -> None:
    result = sandbox.run("--bogus")
    assert result.returncode != 0
    assert "Unknown option: --bogus" in result.stderr
    assert sandbox.uv_calls() == []
    assert not sandbox.venv.exists()


# --- System packages (--system-packages) --------------------------------------

APT_PACKAGES = ROOT / "packages" / "apt.txt"
APT_INSTALL = "apt-get install -- pkg-one pkg-two lib.three+x"


def test_default_run_never_touches_apt(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert not sandbox.sudo_called
    assert not (sandbox.log / "apt-get.called").exists()


def test_system_packages_installs_the_list_through_sudo_before_the_sync(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run("--system-packages")
    assert result.returncode == 0, result.stderr
    assert sandbox.order() == [
        "sudo apt-get update",
        f"sudo {APT_INSTALL}",
        "uv",
        "ffi",
    ]
    assert "Installing 3 system packages" in result.stdout
    assert not (sandbox.log / "apt-get.called").exists()


def test_system_packages_runs_before_the_python_precondition(
    sandbox: Sandbox,
) -> None:
    # apt is what provides the interpreter, so a missing one must not stop it.
    sandbox.python.unlink()
    result = sandbox.run("--system-packages")
    assert result.returncode != 0
    assert "python3.14 not found" in result.stderr
    assert sandbox.order() == ["sudo apt-get update", f"sudo {APT_INSTALL}"]


def test_system_packages_without_apt_get_fails_before_touching_anything(
    sandbox: Sandbox,
) -> None:
    (sandbox.fakebin / "apt-get").unlink()
    result = sandbox.run("--system-packages")
    assert result.returncode != 0
    assert "needs apt-get" in result.stderr
    assert "packages/apt.txt" in result.stderr
    assert sandbox.order() == []
    assert not sandbox.venv.exists()


def test_system_packages_with_a_missing_list_fails_naming_the_file(
    sandbox: Sandbox,
) -> None:
    (sandbox.repo / "packages" / "apt.txt").unlink()
    result = sandbox.run("--system-packages")
    assert result.returncode != 0
    assert "packages/apt.txt not found" in result.stderr
    assert sandbox.order() == []


def test_system_packages_with_an_empty_list_fails(sandbox: Sandbox) -> None:
    (sandbox.repo / "packages" / "apt.txt").write_text("# only comments\n\n")
    result = sandbox.run("--system-packages")
    assert result.returncode != 0
    assert "lists no packages" in result.stderr
    assert sandbox.order() == []


@pytest.mark.parametrize("failing", ["update", "install"])
def test_failed_apt_get_stops_before_the_sync(sandbox: Sandbox, failing: str) -> None:
    result = sandbox.run("--system-packages", env_extra={"FAKE_SUDO_FAIL": failing})
    assert result.returncode != 0
    assert f"apt-get {failing} failed" in result.stderr
    assert sandbox.uv_calls() == []
    assert not (sandbox.repo / ".env").exists()


def _shipped_packages() -> list[str]:
    names = []
    for line in APT_PACKAGES.read_text().splitlines():
        names.extend(line.split("#", 1)[0].split())
    return names


def test_shipped_package_list_is_well_formed() -> None:
    names = _shipped_packages()
    assert names
    assert len(names) == len(set(names)), "duplicate package"
    assert [n for n in names if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", n)] == []


@pytest.mark.parametrize(
    "package",
    # The interpreter and the native libraries the venv loads.
    ["python3.14", "libcairo2", "libpangocairo-1.0-0", "libxcb1"],
)
def test_shipped_package_list_has_what_the_venv_needs(package: str) -> None:
    assert package in _shipped_packages()


def test_default_interpreter_and_its_package_follow_python_version() -> None:
    # Bumping the distro Python must move all three together, or install.sh
    # builds on an interpreter apt never installed.
    pinned = (ROOT / ".python-version").read_text().strip()
    interpreter = "python" + ".".join(pinned.split(".")[:2])

    assert f'DEFAULT_PYTHON="/usr/bin/{interpreter}"' in INSTALL_SH.read_text()
    assert interpreter in _shipped_packages()


def test_readme_points_at_the_package_list() -> None:
    readme = (ROOT / "README.md").read_text()
    assert "packages/apt.txt" in readme
    assert "--system-packages" in readme
    assert "--nerd-font" in readme


# --- Nerd Font (--nerd-font) --------------------------------------------------

PINNED_FONT_URL = re.compile(
    r'^NERD_FONT_URL="(https://github\.com/ryanoasis/nerd-fonts/releases/'
    r'download/v\d+\.\d+\.\d+/CascadiaCode\.tar\.xz)"$',
    re.MULTILINE,
)
PINNED_FONT_SHA = re.compile(r'^NERD_FONT_SHA256="([0-9a-f]{64})"$', re.MULTILINE)


def _font_archive(sandbox: Sandbox, pin: bool = True) -> dict[str, str]:
    """Build a small font archive for the fake curl to serve.

    With pin, the sandbox copy of install.sh is rewritten to expect its
    checksum (the real pin belongs to the real release). Returns the env.
    """
    content = sandbox.root / "font-src"
    content.mkdir()
    (content / "CaskaydiaCoveNerdFont-Regular.ttf").write_text("fake font\n")
    archive = sandbox.root / "CascadiaCode.tar.xz"
    subprocess.run(
        ["tar", "-cJf", str(archive), "-C", str(content), "."],
        check=True,
        timeout=30,
    )
    if pin:
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        script = sandbox.repo / "install.sh"
        text, count = PINNED_FONT_SHA.subn(
            f'NERD_FONT_SHA256="{digest}"', script.read_text()
        )
        assert count == 1
        script.write_text(text)
    return {"FAKE_CURL_SOURCE": str(archive)}


def _font_dir(sandbox: Sandbox) -> Path:
    return sandbox.home / ".local/share/fonts/CaskaydiaCove-NerdFont"


def test_default_run_never_installs_the_font(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert not sandbox.curl_called
    assert not (sandbox.log / "fc-cache.args").exists()


def test_nerd_font_downloads_the_pinned_release_and_installs_it(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run("--nerd-font", env_extra=_font_archive(sandbox))
    assert result.returncode == 0, result.stderr
    match = PINNED_FONT_URL.search(INSTALL_SH.read_text())
    assert match
    curl_args = (sandbox.log / "curl.called").read_text().split()
    assert curl_args[-1] == match.group(1)
    assert "-fsSL" in curl_args  # -f: an HTTP error is a failure, not a file
    assert curl_args[curl_args.index("--proto") + 1] == "=https"
    assert curl_args[curl_args.index("--proto-redir") + 1] == "=https"
    assert "--max-time" in curl_args  # a stalled download must not hang
    # The temp dir sits next to the target and is gone afterwards.
    fonts = _font_dir(sandbox).parent
    assert [p.name for p in fonts.iterdir()] == [_font_dir(sandbox).name]
    installed = _font_dir(sandbox) / "CaskaydiaCoveNerdFont-Regular.ttf"
    assert installed.read_text() == "fake font\n"
    assert (sandbox.log / "fc-cache.args").read_text().split() == [
        "-f",
        str(_font_dir(sandbox)),
    ]
    assert "Done." in result.stdout


def test_nerd_font_honours_xdg_data_home(sandbox: Sandbox) -> None:
    data = sandbox.root / "data"
    env = _font_archive(sandbox) | {"XDG_DATA_HOME": str(data)}
    result = sandbox.run("--nerd-font", env_extra=env)
    assert result.returncode == 0, result.stderr
    assert (data / "fonts/CaskaydiaCove-NerdFont").is_dir()
    assert not _font_dir(sandbox).exists()


def test_nerd_font_replaces_a_previous_partial_install(sandbox: Sandbox) -> None:
    _font_dir(sandbox).mkdir(parents=True)
    (_font_dir(sandbox) / "stale.ttf").write_text("old\n")
    result = sandbox.run("--nerd-font", env_extra=_font_archive(sandbox))
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in _font_dir(sandbox).iterdir()) == [
        "CaskaydiaCoveNerdFont-Regular.ttf"
    ]


def test_nerd_font_already_installed_is_skipped(sandbox: Sandbox) -> None:
    env = _font_archive(sandbox) | {"FAKE_FC_LIST": "CaskaydiaCove Nerd Font\n"}
    result = sandbox.run("--nerd-font", env_extra=env)
    assert result.returncode == 0, result.stderr
    assert "already installed" in result.stdout
    assert not sandbox.curl_called
    assert not _font_dir(sandbox).exists()


def test_nerd_font_checksum_mismatch_installs_nothing(sandbox: Sandbox) -> None:
    result = sandbox.run("--nerd-font", env_extra=_font_archive(sandbox, pin=False))
    assert result.returncode != 0
    assert "Checksum mismatch" in result.stderr
    # Same wording as before the step shared its code with --fonts.
    assert "; no font was installed." in result.stderr
    assert not _font_dir(sandbox).exists()
    assert list(_font_dir(sandbox).parent.iterdir()) == []  # temp dir removed
    assert not (sandbox.log / "fc-cache.args").exists()


def test_nerd_font_download_failure_installs_nothing(sandbox: Sandbox) -> None:
    env = _font_archive(sandbox) | {"FAKE_CURL_FAIL": "1"}
    result = sandbox.run("--nerd-font", env_extra=env)
    assert result.returncode != 0
    assert "Could not download" in result.stderr
    assert "; no font was installed." in result.stderr
    assert not _font_dir(sandbox).exists()


@pytest.mark.parametrize("tool", ["fc-list", "curl", "xz", "mktemp", "fc-cache"])
def test_nerd_font_missing_tool_fails_naming_it(sandbox: Sandbox, tool: str) -> None:
    (sandbox.fakebin / tool).unlink()
    result = sandbox.run("--nerd-font", env_extra=_font_archive(sandbox))
    assert result.returncode != 0
    assert f"--nerd-font needs {tool}" in result.stderr
    assert "packages/apt.txt" in result.stderr
    assert not _font_dir(sandbox).exists()


def test_nerd_font_pin_is_an_https_release_with_a_sha256() -> None:
    script = INSTALL_SH.read_text()
    assert PINNED_FONT_URL.search(script)
    assert PINNED_FONT_SHA.search(script)


def test_nerd_font_name_matches_the_font_the_config_uses() -> None:
    # TreeTab's tab panel still writes in the Nerd Font; the bar uses Inter.
    layouts = (ROOT / "src" / "modules" / "layouts.py").read_text()
    assert 'font="CaskaydiaCove Nerd Font"' in layouts
    assert 'NERD_FONT_NAME="CaskaydiaCove Nerd Font"' in INSTALL_SH.read_text()


@pytest.mark.parametrize("package", ["curl", "xz-utils", "fontconfig"])
def test_shipped_package_list_has_the_font_tools(package: str) -> None:
    assert package in _shipped_packages()


# --- Inter and JetBrains Mono (--fonts) ----------------------------------------

PINNED_INTER_URL = re.compile(
    r'^INTER_URL="(https://github\.com/rsms/inter/releases/download/'
    r'v[0-9.]+/Inter-[0-9.]+\.zip)"$',
    re.MULTILINE,
)
PINNED_INTER_SHA = re.compile(r'^INTER_SHA256="([0-9a-f]{64})"$', re.MULTILINE)
PINNED_MONO_URL = re.compile(
    r'^JETBRAINS_MONO_URL="(https://github\.com/JetBrains/JetBrainsMono/'
    r'releases/download/v[0-9.]+/JetBrainsMono-[0-9.]+\.zip)"$',
    re.MULTILINE,
)
PINNED_MONO_SHA = re.compile(r'^JETBRAINS_MONO_SHA256="([0-9a-f]{64})"$', re.MULTILINE)


def _repin(
    sandbox: Sandbox, pattern: re.Pattern[str], name: str, archive: Path
) -> None:
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    script = sandbox.repo / "install.sh"
    text, count = pattern.subn(f'{name}="{digest}"', script.read_text())
    assert count == 1
    script.write_text(text)


def _fonts_archives(
    sandbox: Sandbox, pin: bool = True, pin_mono: bool = True
) -> dict[str, str]:
    """Inter's zip and JetBrains Mono's tarball, laid out like upstream's."""
    import zipfile

    served = sandbox.root / "served"
    served.mkdir()
    script = INSTALL_SH.read_text()
    inter_url = PINNED_INTER_URL.search(script)
    mono_url = PINNED_MONO_URL.search(script)
    assert inter_url and mono_url

    inter = served / inter_url.group(1).rsplit("/", 1)[1]
    with zipfile.ZipFile(inter, "w") as archive:
        archive.writestr("extras/ttf/Inter-Medium.ttf", "inter medium\n")
        archive.writestr("extras/ttf/Inter-SemiBold.ttf", "inter semibold\n")
        archive.writestr("extras/ttf/InterDisplay-Medium.ttf", "display\n")
        archive.writestr("InterVariable.ttf", "variable\n")

    mono = served / mono_url.group(1).rsplit("/", 1)[1]
    with zipfile.ZipFile(mono, "w") as archive:
        archive.writestr("fonts/ttf/JetBrainsMono-Regular.ttf", "mono\n")
        archive.writestr("fonts/ttf/JetBrainsMonoNL-Regular.ttf", "nl\n")
        archive.writestr("fonts/variable/JetBrainsMono[wght].ttf", "variable\n")
    if pin:
        _repin(sandbox, PINNED_INTER_SHA, "INTER_SHA256", inter)
        if pin_mono:
            _repin(sandbox, PINNED_MONO_SHA, "JETBRAINS_MONO_SHA256", mono)
    return {"FAKE_CURL_DIR": str(served)}


def _fonts_home(sandbox: Sandbox) -> Path:
    return sandbox.home / ".local/share/fonts"


def test_fonts_installs_the_static_inter_and_jetbrains_mono(sandbox: Sandbox) -> None:
    result = sandbox.run("--fonts", env_extra=_fonts_archives(sandbox))
    assert result.returncode == 0, result.stderr

    fonts = _fonts_home(sandbox)
    # Pango matches "Inter Medium" only on the static files; the variable font
    # is a family of its own ("Inter Variable").
    assert sorted(p.name for p in (fonts / "qtile-Inter").iterdir()) == [
        "Inter-Medium.ttf",
        "Inter-SemiBold.ttf",
    ]
    assert sorted(p.name for p in (fonts / "qtile-JetBrainsMono").iterdir()) == [
        "JetBrainsMono-Regular.ttf"
    ]
    assert sorted(p.name for p in fonts.iterdir()) == [
        "qtile-Inter",
        "qtile-JetBrainsMono",
    ]
    curls = (sandbox.log / "curl.called").read_text().splitlines()
    script = INSTALL_SH.read_text()
    assert [line.split()[-1] for line in curls] == [
        PINNED_INTER_URL.search(script).group(1),
        PINNED_MONO_URL.search(script).group(1),
    ]
    assert all("--proto =https" in line for line in curls)
    assert (sandbox.log / "fc-cache.args").read_text().splitlines() == [
        f"-f {fonts / 'qtile-Inter'}",
        f"-f {fonts / 'qtile-JetBrainsMono'}",
    ]


def test_fonts_skips_a_font_that_is_already_installed(sandbox: Sandbox) -> None:
    env = _fonts_archives(sandbox) | {"FAKE_FC_FAMILIES": "Inter"}
    result = sandbox.run("--fonts", env_extra=env)
    assert result.returncode == 0, result.stderr
    assert "Inter is already installed — skipping (--fonts)" in result.stdout
    assert not (_fonts_home(sandbox) / "qtile-Inter").exists()
    assert (_fonts_home(sandbox) / "qtile-JetBrainsMono").is_dir()


def test_fonts_checksum_mismatch_installs_nothing(sandbox: Sandbox) -> None:
    result = sandbox.run("--fonts", env_extra=_fonts_archives(sandbox, pin=False))
    assert result.returncode != 0
    assert "Checksum mismatch" in result.stderr
    assert list(_fonts_home(sandbox).iterdir()) == []  # temp dir removed


def test_fonts_keeps_a_font_folder_of_your_own(sandbox: Sandbox) -> None:
    # Say the variable Inter, which fontconfig names "Inter Variable".
    own = _fonts_home(sandbox) / "Inter"
    own.mkdir(parents=True)
    (own / "InterVariable.ttf").write_text("mine\n")
    result = sandbox.run("--fonts", env_extra=_fonts_archives(sandbox))
    assert result.returncode == 0, result.stderr
    assert (own / "InterVariable.ttf").read_text() == "mine\n"
    assert (_fonts_home(sandbox) / "qtile-Inter").is_dir()


def test_fonts_names_the_font_that_failed(sandbox: Sandbox) -> None:
    env = _fonts_archives(sandbox, pin_mono=False)
    result = sandbox.run("--fonts", env_extra=env)
    assert result.returncode != 0
    assert "JetBrains Mono was not installed" in result.stderr
    assert (_fonts_home(sandbox) / "qtile-Inter").is_dir()
    assert not (_fonts_home(sandbox) / "qtile-JetBrainsMono").exists()


@pytest.mark.parametrize("tool", ["unzip", "curl", "fc-list"])
def test_fonts_missing_tool_fails_naming_it(sandbox: Sandbox, tool: str) -> None:
    (sandbox.fakebin / tool).unlink()
    result = sandbox.run("--fonts", env_extra=_fonts_archives(sandbox))
    assert result.returncode != 0
    assert f"--fonts needs {tool}" in result.stderr
    assert not (_fonts_home(sandbox) / "qtile-Inter").exists()


def test_fonts_already_installed_needs_no_download_tools(sandbox: Sandbox) -> None:
    (sandbox.fakebin / "unzip").unlink()
    env = {"FAKE_FC_FAMILIES": "Inter\nJetBrains Mono"}
    result = sandbox.run("--fonts", env_extra=env)
    assert result.returncode == 0, result.stderr
    assert "JetBrains Mono is already installed — skipping (--fonts)" in result.stdout
    assert not sandbox.curl_called


def test_fonts_pins_are_https_downloads_with_a_sha256() -> None:
    script = INSTALL_SH.read_text()
    for pattern in (
        PINNED_INTER_URL,
        PINNED_INTER_SHA,
        PINNED_MONO_URL,
        PINNED_MONO_SHA,
    ):
        assert pattern.search(script), pattern.pattern


@pytest.mark.parametrize("package", ["unzip"])
def test_shipped_package_list_has_the_fonts_tools(package: str) -> None:
    assert package in _shipped_packages()


# --- MacTahoe desktop themes (--desktop-themes) --------------------------------

PINNED_THEME = re.compile(
    r'^MACTAHOE_(GTK|ICONS|KDE)_URL="(https://github\.com/vinceliuice/'
    r'MacTahoe-(?:gtk-theme|icon-theme|kde)/archive/[0-9a-f]{40}\.tar\.gz)"$',
    re.MULTILINE,
)
PINNED_THEME_SHA = re.compile(
    r'^MACTAHOE_(GTK|ICONS|KDE)_SHA256="([0-9a-f]{64})"$', re.MULTILINE
)
BUILD_TOOLS = ("sassc", "glib-compile-resources", "xmllint", "gtk-update-icon-cache")
GTK_THEMES = (
    "MacTahoe-Dark",
    "MacTahoe-Light",
    "MacTahoe-Dark-purple",
    "MacTahoe-Light-purple",
    "MacTahoe-Dark-blue-nord",
    "MacTahoe-Light-blue-nord",
)
ICON_THEMES = (
    "MacTahoe-light",
    "MacTahoe-dark",
    "MacTahoe-purple-light",
    "MacTahoe-purple-dark",
    "MacTahoe-nord-light",
    "MacTahoe-nord-dark",
)

# Stand-ins for MacTahoe's installers: they record their arguments, create
# what the real ones would, and try sudo the way the real GTK one does when a
# build tool is missing.
FAKE_GTK_INSTALL = """
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/gtk-install.args"
# The exported TERM, as setterm would see it (bash sets its own TERM).
printf '%s\\n' "$(printenv TERM)" >> "$FAKEBIN_LOG/gtk-install.term"
sudo true && printf 'sudo ran\\n' >> "$FAKEBIN_LOG/gtk-install.sudo"
# Like upstream's install_app: the switcher app is removed (a link itself,
# not its target) and copied before the themes are built.
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
for file in "$HOME/.local/bin/gnome-theme-switcher" \\
        "$HOME/.local/share/applications/org.gnome.GTK4ThemeSwitcher.desktop"; do
    rm -rf "$file"
    printf 'new\\n' > "$file"
done
[[ -z "${FAKE_GTK_FAIL:-}" ]] || exit 3
# Ctrl-C in the middle of the build: SIGINT to install.sh, the parent of
# the subshell that runs this installer.
if [[ -n "${FAKE_GTK_SIGNAL:-}" ]]; then
    read -r _ _ _ install_sh _ < "/proc/$PPID/stat"
    kill -"$FAKE_GTK_SIGNAL" "$install_sh"
    exit 130
fi
dest="$2"
if [[ "$*" == *"-s nord"* ]]; then
    names=(MacTahoe-Dark-blue-nord MacTahoe-Light-blue-nord)
else
    names=(MacTahoe-Dark MacTahoe-Light MacTahoe-Dark-purple MacTahoe-Light-purple)
fi
for name in "${names[@]}"; do mkdir -p "$dest/$name/gtk-3.0"; done
"""

FAKE_ICONS_INSTALL = """
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/icons-install.args"
printf '%s\\n' "$(printenv TERM)" >> "$FAKEBIN_LOG/icons-install.term"
dest="$2"
for name in MacTahoe MacTahoe-light MacTahoe-dark MacTahoe-purple \\
        MacTahoe-purple-light MacTahoe-purple-dark MacTahoe-nord \\
        MacTahoe-nord-light MacTahoe-nord-dark; do
    [[ "$name" == "${FAKE_ICONS_SKIP:-}" ]] && continue
    mkdir -p "$dest/$name"
    printf '[Icon Theme]\\n' > "$dest/$name/index.theme"
done
"""


def _tarball(root: Path, top: str, files: dict[str, str]) -> Path:
    tree = root / "trees" / top
    for name, text in files.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text)
    archive = root / f"{top}.tar.gz"
    subprocess.run(
        ["tar", "-czf", str(archive), "-C", str(tree.parent), top],
        check=True,
        timeout=30,
    )
    return archive


def _theme_archives(sandbox: Sandbox, pin: bool = True) -> dict[str, str]:
    served = sandbox.root / "served"
    served.mkdir(exist_ok=True)
    trees = {
        "GTK": {"install.sh": FAKE_GTK_INSTALL},
        "ICONS": {
            "install.sh": FAKE_ICONS_INSTALL,
            "cursors/dist/index.theme": "[Icon Theme]\nName=MacTahoe Cursors\n",
            "cursors/dist/cursors/left_ptr": "cursor\n",
        },
        "KDE": {
            "Kvantum/MacTahoe/MacTahoe.kvconfig": "light\n",
            "Kvantum/MacTahoe/MacTahoeDark.kvconfig": "dark\n",
            "plasma/look-and-feel/x": "not for us\n",
        },
    }
    script = sandbox.repo / "install.sh"
    text = script.read_text()
    for kind, url in PINNED_THEME.findall(INSTALL_SH.read_text()):
        name = url.rsplit("/", 1)[1]
        archive = _tarball(sandbox.root, f"{kind}-top", trees[kind])
        shutil.move(archive, served / name)
        if pin:
            digest = hashlib.sha256((served / name).read_bytes()).hexdigest()
            text, count = re.subn(
                rf'^MACTAHOE_{kind}_SHA256="[0-9a-f]{{64}}"$',
                f'MACTAHOE_{kind}_SHA256="{digest}"',
                text,
                flags=re.MULTILINE,
            )
            assert count == 1
    script.write_text(text)
    for tool in BUILD_TOOLS:
        _write_executable(sandbox.fakebin / tool, f"#!{BASH}\nexit 0\n")
    printenv = shutil.which("printenv")
    assert printenv
    if not (sandbox.fakebin / "printenv").exists():
        (sandbox.fakebin / "printenv").symlink_to(printenv)
    return {"FAKE_CURL_DIR": str(served)}


def _themes(sandbox: Sandbox) -> Path:
    return sandbox.home / ".themes"


def _icons(sandbox: Sandbox) -> Path:
    return sandbox.home / ".local/share/icons"


def _kvantum(sandbox: Sandbox) -> Path:
    return sandbox.home / ".config/Kvantum/MacTahoe"


def _logged(sandbox: Sandbox, name: str) -> list[str]:
    path = sandbox.log / name
    return path.read_text().splitlines() if path.exists() else []


def test_desktop_themes_installs_every_theme_the_theme_files_name(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run("--desktop-themes", env_extra=_theme_archives(sandbox))
    assert result.returncode == 0, result.stderr

    assert _logged(sandbox, "gtk-install.args") == [
        f"-d {_themes(sandbox)} -o normal -t default -t purple",
        f"-d {_themes(sandbox)} -o normal -t blue -s nord",
    ]
    assert _logged(sandbox, "icons-install.args") == [
        f"-d {_icons(sandbox)} -t default purple nord"
    ]
    for name in GTK_THEMES:
        assert (_themes(sandbox) / name / "gtk-3.0").is_dir(), name
    for name in ICON_THEMES:
        assert (_icons(sandbox) / name / "index.theme").is_file(), name
    cursors = _icons(sandbox) / "MacTahoe-cursors"
    assert (cursors / "cursors" / "left_ptr").read_text() == "cursor\n"
    assert sorted(p.name for p in _kvantum(sandbox).iterdir()) == [
        "MacTahoe.kvconfig",
        "MacTahoeDark.kvconfig",
    ]
    assert not (sandbox.home / ".local/share/plasma").exists()
    assert "tools/theme.py set nord" in result.stdout


def test_desktop_themes_never_lets_the_gtk_installer_use_sudo(
    sandbox: Sandbox,
) -> None:
    result = sandbox.run("--desktop-themes", env_extra=_theme_archives(sandbox))
    assert result.returncode == 0, result.stderr
    assert not sandbox.sudo_called
    assert _logged(sandbox, "gtk-install.sudo") == []


def test_desktop_themes_removes_the_theme_switcher_it_did_not_ask_for(
    sandbox: Sandbox,
) -> None:
    kept = (
        sandbox.home / ".local/share/applications/org.gnome.GTK4ThemeSwitcher.desktop"
    )
    kept.parent.mkdir(parents=True)
    kept.write_text("mine\n")

    result = sandbox.run("--desktop-themes", env_extra=_theme_archives(sandbox))

    assert result.returncode == 0, result.stderr
    assert not (sandbox.home / ".local/bin/gnome-theme-switcher").exists()
    # It was there before the run, so it is yours: it stays as it was.
    assert kept.read_text() == "mine\n"


@pytest.mark.parametrize("had_it", [False, True])
def test_desktop_themes_cleans_up_the_switcher_when_the_gtk_installer_fails(
    sandbox: Sandbox, had_it: bool
) -> None:
    switcher = sandbox.home / ".local/bin/gnome-theme-switcher"
    if had_it:
        switcher.parent.mkdir(parents=True)
        switcher.write_text("mine\n")
    env = _theme_archives(sandbox) | {"FAKE_GTK_FAIL": "1"}

    result = sandbox.run("--desktop-themes", env_extra=env)

    assert result.returncode != 0
    assert "MacTahoe's GTK installer failed (exit 3)" in result.stderr
    if had_it:
        assert switcher.read_text() == "mine\n"
    else:
        assert not switcher.exists()


def test_desktop_themes_gives_the_installers_a_terminal_type(sandbox: Sandbox) -> None:
    # Upstream runs `setterm -cursor off`, which fails without TERM.
    result = sandbox.run("--desktop-themes", env_extra=_theme_archives(sandbox))
    assert result.returncode == 0, result.stderr
    assert _logged(sandbox, "gtk-install.term") == ["dumb", "dumb"]
    assert _logged(sandbox, "icons-install.term") == ["dumb"]


def test_desktop_themes_keeps_your_terminal_type(sandbox: Sandbox) -> None:
    env = _theme_archives(sandbox) | {"TERM": "xterm-kitty"}
    result = sandbox.run("--desktop-themes", env_extra=env)
    assert result.returncode == 0, result.stderr
    assert _logged(sandbox, "gtk-install.term") == ["xterm-kitty", "xterm-kitty"]


def test_desktop_themes_keeps_a_switcher_you_linked_from_elsewhere(
    sandbox: Sandbox,
) -> None:
    target = sandbox.root / "dotfiles" / "gnome-theme-switcher"
    target.parent.mkdir()
    target.write_text("mine\n")
    link = sandbox.home / ".local/bin/gnome-theme-switcher"
    link.parent.mkdir(parents=True)
    link.symlink_to(target)

    result = sandbox.run("--desktop-themes", env_extra=_theme_archives(sandbox))

    assert result.returncode == 0, result.stderr
    assert link.is_symlink() and link.resolve() == target
    assert target.read_text() == "mine\n"


@pytest.mark.parametrize(("signal", "status"), [("INT", 130), ("TERM", 143)])
@pytest.mark.parametrize("had_it", [True, False])
def test_desktop_themes_puts_your_switcher_back_when_interrupted(
    sandbox: Sandbox, signal: str, status: int, had_it: bool
) -> None:
    switcher = sandbox.home / ".local/bin/gnome-theme-switcher"
    if had_it:
        switcher.parent.mkdir(parents=True)
        switcher.write_text("mine\n")
    env = _theme_archives(sandbox) | {"FAKE_GTK_SIGNAL": signal}

    result = sandbox.run("--desktop-themes", env_extra=env)

    assert result.returncode == status
    if had_it:
        assert switcher.read_text() == "mine\n"
    else:
        assert not switcher.exists()
    assert _logged(sandbox, "icons-install.args") == []


def test_desktop_themes_keeps_your_switcher_when_it_cannot_be_put_back(
    sandbox: Sandbox,
) -> None:
    switcher = sandbox.home / ".local/bin/gnome-theme-switcher"
    switcher.parent.mkdir(parents=True)
    switcher.write_text("mine\n")
    env = _theme_archives(sandbox)
    # mv fails only for the restore, as on a full disk.
    real_mv = os.readlink(sandbox.fakebin / "mv")
    (sandbox.fakebin / "mv").unlink()
    _write_executable(
        sandbox.fakebin / "mv",
        f'#!{BASH}\n[[ "$*" == *.saved.* ]] && exit 1\nexec {real_mv} "$@"\n',
    )

    result = sandbox.run("--desktop-themes", env_extra=env)

    assert result.returncode == 0, result.stderr
    line = next(x for x in result.stdout.splitlines() if "Could not put back" in x)
    saved = Path(line.rsplit("Your copy is at ", 1)[1].rstrip("."))
    assert saved.read_text() == "mine\n"
    assert not list(switcher.parent.glob("*.saved.*"))


def test_desktop_themes_refuses_an_archive_with_an_unexpected_layout(
    sandbox: Sandbox,
) -> None:
    env = _theme_archives(sandbox)
    served = Path(env["FAKE_CURL_DIR"])
    kde_url = next(
        u for k, u in PINNED_THEME.findall(INSTALL_SH.read_text()) if k == "KDE"
    )
    kde = served / kde_url.rsplit("/", 1)[1]
    tree = sandbox.root / "two-tops"
    (tree / "a").mkdir(parents=True)
    (tree / "b").mkdir()
    subprocess.run(["tar", "-czf", str(kde), "-C", str(tree), "a", "b"], check=True)
    script = sandbox.repo / "install.sh"
    digest = hashlib.sha256(kde.read_bytes()).hexdigest()
    script.write_text(
        re.sub(
            r'^MACTAHOE_KDE_SHA256="[0-9a-f]{64}"$',
            f'MACTAHOE_KDE_SHA256="{digest}"',
            script.read_text(),
            flags=re.MULTILINE,
        )
    )

    result = sandbox.run("--desktop-themes", env_extra=env)

    assert result.returncode == 1
    assert "Unexpected layout in kde.tar.gz" in result.stderr
    assert _logged(sandbox, "gtk-install.args") == []
    assert _logged(sandbox, "icons-install.args") == []


@pytest.mark.parametrize("tool", BUILD_TOOLS)
def test_desktop_themes_stops_before_downloading_without_a_build_tool(
    sandbox: Sandbox, tool: str
) -> None:
    env = _theme_archives(sandbox)
    (sandbox.fakebin / tool).unlink()
    result = sandbox.run("--desktop-themes", env_extra=env)
    assert result.returncode != 0
    assert f"--desktop-themes needs {tool}" in result.stderr
    assert "packages/apt.txt" in result.stderr
    assert not sandbox.curl_called
    assert not _themes(sandbox).exists()


def test_desktop_themes_already_installed_is_skipped(sandbox: Sandbox) -> None:
    for name in GTK_THEMES:
        (_themes(sandbox) / name / "gtk-3.0").mkdir(parents=True)
    for name in (*ICON_THEMES, "MacTahoe-cursors"):
        (_icons(sandbox) / name).mkdir(parents=True)
        (_icons(sandbox) / name / "index.theme").write_text("")
    _kvantum(sandbox).mkdir(parents=True)
    (_kvantum(sandbox) / "MacTahoeDark.kvconfig").write_text("")
    (_kvantum(sandbox) / "MacTahoe.kvconfig").write_text("")

    result = sandbox.run("--desktop-themes", env_extra=_theme_archives(sandbox))

    assert result.returncode == 0, result.stderr
    assert "MacTahoe themes are already installed — skipping" in result.stdout
    assert not sandbox.curl_called


def test_desktop_themes_checksum_mismatch_installs_nothing(sandbox: Sandbox) -> None:
    result = sandbox.run(
        "--desktop-themes", env_extra=_theme_archives(sandbox, pin=False)
    )
    assert result.returncode != 0
    assert "Checksum mismatch" in result.stderr
    assert not _themes(sandbox).exists()
    assert not _icons(sandbox).exists()
    assert _logged(sandbox, "gtk-install.args") == []


def test_desktop_themes_names_a_theme_the_installers_did_not_create(
    sandbox: Sandbox,
) -> None:
    env = _theme_archives(sandbox) | {"FAKE_ICONS_SKIP": "MacTahoe-nord-dark"}
    result = sandbox.run("--desktop-themes", env_extra=env)
    assert result.returncode == 0, result.stderr
    assert (
        "The MacTahoe installers did not create: icon theme MacTahoe-nord-dark"
        in result.stdout
    )


def test_desktop_themes_reports_a_failed_gtk_installer(sandbox: Sandbox) -> None:
    env = _theme_archives(sandbox) | {"FAKE_GTK_FAIL": "1"}
    result = sandbox.run("--desktop-themes", env_extra=env)
    assert result.returncode != 0
    assert "MacTahoe's GTK installer failed" in result.stderr
    assert not (sandbox.home / ".local/bin/gnome-theme-switcher").exists()


def test_desktop_themes_pins_three_https_archives_with_a_sha256() -> None:
    script = INSTALL_SH.read_text()
    assert sorted(kind for kind, _ in PINNED_THEME.findall(script)) == [
        "GTK",
        "ICONS",
        "KDE",
    ]
    assert sorted(kind for kind, _ in PINNED_THEME_SHA.findall(script)) == [
        "GTK",
        "ICONS",
        "KDE",
    ]


def test_desktop_themes_cover_every_desktop_theme_the_themes_name() -> None:
    import tomllib

    named: dict[str, set[str]] = {"gtk": set(), "icon": set(), "cursor": set()}
    for path in (ROOT / "themes").glob("*.toml"):
        data = tomllib.loads(path.read_text())
        for mode in ("light", "dark"):
            desktop = data.get(mode, {}).get("desktop")
            if desktop:
                named["gtk"].add(desktop["gtk_theme"])
                named["icon"].add(desktop["icon_theme"])
                named["cursor"].add(desktop["cursor_theme"])
    assert named["gtk"] == set(GTK_THEMES)
    assert named["icon"] == set(ICON_THEMES)
    assert named["cursor"] == {"MacTahoe-cursors"}


@pytest.mark.parametrize(
    "package", ["sassc", "libgio-2.0-dev-bin", "libxml2-utils", "gtk-update-icon-cache"]
)
def test_shipped_package_list_has_the_theme_build_tools(package: str) -> None:
    assert package in _shipped_packages()


# --- Script text --------------------------------------------------------------


def _leading_comment_block(script: str) -> str:
    lines = script.splitlines()[1:]  # skip the shebang
    block = []
    for line in lines:
        if not line.startswith("#"):
            break
        block.append(line)
    return "\n".join(block)


def test_header_documents_the_uv_lock_sync_and_the_backup() -> None:
    header = _leading_comment_block(INSTALL_SH.read_text())
    assert "uv.lock" in header
    assert ".venv.bak" in header


@pytest.mark.parametrize("legacy", ["pip install", "pip-sync", "pip-compile"])
def test_script_has_no_pip_tooling_left(legacy: str) -> None:
    assert legacy not in INSTALL_SH.read_text()


def test_script_does_not_reference_the_removed_requirements_files() -> None:
    assert "requirements" not in INSTALL_SH.read_text()


def test_usage_documents_uv_force_backup_and_the_default_interpreter(
    sandbox: Sandbox,
) -> None:
    result = subprocess.run(
        [BASH, str(sandbox.repo / "install.sh"), "--help"],
        env={"PATH": str(sandbox.fakebin), "HOME": str(sandbox.home)},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0
    assert "uv" in result.stdout
    assert "--force" in result.stdout and ".venv.bak" in result.stdout
    assert f"default: {SYSTEM_PYTHON}" in result.stdout
    assert "QTILE_SESSION_FILE" in result.stdout
    assert f"default: {DEFAULT_SESSION_FILE}" in result.stdout
    assert "--skip-session" in result.stdout
    assert "--skip-xsession" not in result.stdout
    assert "--system-packages" in result.stdout
    assert "--nerd-font" in result.stdout
    assert "--fonts" in result.stdout
    assert "--desktop-themes" in result.stdout
    assert "pip" not in result.stdout.lower()
