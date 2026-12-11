"""Contract tests for ``autostart.sh``.

The script runs under dash (the strictest common ``/bin/sh``) with ``PATH``
limited to a ``fakebin`` directory of recording fakes and ``POWER_SUPPLY_DIR``
pointing at a fake sysfs, so no real applet is started. The fakes run in the
background, but ``capture_output`` only returns once every process holding the
output pipe has exited, so their logs are complete when ``run`` returns.
"""

import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
AUTOSTART_SH = ROOT / "autostart.sh"
SH = shutil.which("dash")

PROGRAMS = (
    "dbus-update-activation-environment",
    "gnome-keyring-daemon",
    "pasystray",
    "udiskie",
    "nm-applet",
    "blueman-applet",
    "systemctl",
    "mako",
    "upowertray",
)

# --no-block: a portal stuck waiting on the compositor must not hold up the
# keyring and the tray applets started after it.
PORTAL_RESTART = (
    "--user --no-block restart"
    " xdg-desktop-portal-wlr xdg-desktop-portal-gtk xdg-desktop-portal"
)

FAKE_PROGRAM = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/${0##*/}.args"
"""


@dataclass
class Sandbox:
    fakebin: Path
    power: Path
    log: Path

    def add_supply(
        self,
        name: str,
        supply_type: str,
        newline: bool = True,
        scope: str | None = None,
    ) -> None:
        supply = self.power / name
        supply.mkdir()
        (supply / "type").write_text(supply_type + ("\n" if newline else ""))
        if scope is not None:
            (supply / "scope").write_text(scope + "\n")

    def remove_program(self, name: str) -> None:
        (self.fakebin / name).unlink()

    def run(self) -> subprocess.CompletedProcess[str]:
        assert SH, "dash is required to check that autostart.sh is POSIX sh"
        return subprocess.run(
            [SH, str(AUTOSTART_SH)],
            env={
                "PATH": str(self.fakebin),
                "FAKEBIN_LOG": str(self.log),
                "POWER_SUPPLY_DIR": str(self.power),
            },
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def args(self, program: str) -> str | None:
        path = self.log / f"{program}.args"
        return path.read_text().rstrip("\n") if path.exists() else None


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    fakebin = tmp_path / "fakebin"
    power = tmp_path / "power_supply"
    log = tmp_path / "log"
    for directory in (fakebin, power, log):
        directory.mkdir()
    for program in PROGRAMS:
        path = fakebin / program
        path.write_text(FAKE_PROGRAM)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return Sandbox(fakebin, power, log)


# --- Script text --------------------------------------------------------------


def test_shebang_is_posix_sh() -> None:
    assert AUTOSTART_SH.read_text().splitlines()[0] == "#!/bin/sh"


def test_script_is_executable() -> None:
    assert AUTOSTART_SH.stat().st_mode & stat.S_IXUSR


def test_script_parses_under_dash() -> None:
    assert SH, "dash is required to check that autostart.sh is POSIX sh"
    result = subprocess.run(
        [SH, "-n", str(AUTOSTART_SH)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("machine_specific", ["zsh", "BAT1"])
def test_script_has_no_machine_specific_values(machine_specific: str) -> None:
    code = [
        line
        for line in AUTOSTART_SH.read_text().splitlines()
        if not line.lstrip().startswith("#")
    ]
    assert not [line for line in code if machine_specific in line]


# --- Behavior -----------------------------------------------------------------


def test_every_program_starts_with_its_arguments(sandbox: Sandbox) -> None:
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    # Two calls, run in the background in either order: the whole environment
    # for D-Bus activation (gnome-keyring), and only what the portals need
    # for systemd user services, as Ubuntu's Xsession.d does for X sessions.
    dbus_calls = sandbox.args("dbus-update-activation-environment")
    assert dbus_calls is not None
    assert sorted(dbus_calls.splitlines()) == [
        "--all",
        "--systemd WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP",
    ]
    assert sandbox.args("gnome-keyring-daemon") == "--start --components=secrets"
    assert sandbox.args("pasystray") == "--notify=none --notify=new"
    # --appindicator: its default GtkStatusIcon (XEmbed) cannot show on Wayland.
    assert sandbox.args("udiskie") == "-t --appindicator"
    assert sandbox.args("nm-applet") == ""
    assert sandbox.args("blueman-applet") == ""
    assert sandbox.args("systemctl") == PORTAL_RESTART
    # The notification daemon: notification-daemon crashes under Wayland.
    assert sandbox.args("mako") == ""
    # The battery icon; it replaced the bar's Battery widget.
    assert sandbox.args("upowertray") == ""
    assert result.stdout == ""


def test_portals_restart_only_after_systemd_has_the_new_display(
    sandbox: Sandbox,
) -> None:
    # The portals are systemd user services and outlive a logout, still bound
    # to the previous compositor, so screen sharing finds no monitor. They must
    # restart after systemd learns this session's WAYLAND_DISPLAY, not before.
    sequence_fake = """#!/bin/sh
printf '%s %s\\n' "${0##*/}" "$*" >> "$FAKEBIN_LOG/sequence"
"""
    for program in ("dbus-update-activation-environment", "systemctl"):
        (sandbox.fakebin / program).write_text(sequence_fake)
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    sequence = (sandbox.log / "sequence").read_text().splitlines()
    export = (
        "dbus-update-activation-environment"
        " --systemd WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP"
    )
    restart = f"systemctl {PORTAL_RESTART}"
    assert (
        export in sequence
        and restart in sequence
        and sequence.index(export) < sequence.index(restart)
    ), sequence


def test_cbatticon_is_no_longer_started(sandbox: Sandbox) -> None:
    # Its XEmbed icon cannot show under Wayland; upowertray (a
    # StatusNotifierItem applet) replaced it. A fake cbatticon and a
    # real-looking battery prove it.
    fake = sandbox.fakebin / "cbatticon"
    fake.write_text(FAKE_PROGRAM)
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    sandbox.add_supply("BAT0", "Battery")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert sandbox.args("cbatticon") is None
    assert "cbatticon" not in AUTOSTART_SH.read_text()


def test_runtime_dependencies_are_declared_packages() -> None:
    packages = (ROOT / "packages" / "apt.txt").read_text().split()
    # With cbatticon gone, UPower's CriticalPowerAction is what shuts down or
    # hibernates a laptop on a critical battery, so it must be installed.
    assert "upower" in packages
    # udiskie --appindicator fails or shows no icon without this typelib.
    assert "gir1.2-ayatanaappindicator3-0.1" in packages
    # autostart.sh starts mako; notify-send is how scripts and users test it.
    assert "mako-notifier" in packages
    assert "libnotify-bin" in packages


@pytest.mark.parametrize(
    "missing",
    ["gnome-keyring-daemon", "pasystray", "udiskie", "systemctl", "mako", "upowertray"],
)
def test_missing_program_is_reported_and_the_rest_still_start(
    sandbox: Sandbox, missing: str
) -> None:
    sandbox.remove_program(missing)
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"autostart: {missing} not found, skipping\n"
    for program in PROGRAMS:
        if program != missing:
            assert sandbox.args(program) is not None, program


def test_a_failing_portal_restart_is_reported_and_the_rest_still_start(
    sandbox: Sandbox,
) -> None:
    # systemctl exits non-zero when a portal unit is not installed.
    failing = sandbox.fakebin / "systemctl"
    failing.write_text(FAKE_PROGRAM + "exit 5\n")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert result.stdout == "autostart: systemctl failed with exit status 5\n"
    for program in PROGRAMS:
        assert sandbox.args(program) is not None, program
