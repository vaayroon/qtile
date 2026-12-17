"""Tests for ``src/utils/screen_focus.py``: focus by position and primary."""

from types import SimpleNamespace

import libqtile.core.manager  # noqa: F401  (as in Qtile: scratchpad imports cleanly)
import pytest
from src.utils import screen_focus
from src.utils.screen_focus import (
    focus_primary_screen,
    focus_screen_from_left,
    show_groups_from_left,
    startup_group_order,
    zoom_under_pointer,
)


class FakeQtile:
    def __init__(self, *screens: SimpleNamespace, pointer=(0, 0)) -> None:
        self.screens = list(screens)
        self.focused: list[int] = []
        self.current_window: SimpleNamespace | None = None
        self.pointer = pointer
        self.warps: list[tuple[int, int]] = []
        self.core = SimpleNamespace(
            get_mouse_position=lambda: self.pointer, warp_pointer=self._warp
        )

    def _warp(self, x: int, y: int) -> None:
        self.pointer = (x, y)
        self.warps.append((x, y))

    def focus_screen(self, n: int) -> None:
        self.focused.append(n)


def _screen(x: int, port: str, serial: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        x=x,
        y=0,
        width=1920,
        height=1080,
        output=SimpleNamespace(port=port, serial=serial),
    )


def _window(x: int, y: int, width: int, height: int) -> SimpleNamespace:
    return SimpleNamespace(x=x, y=y, width=width, height=height)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        "QTILE_PRIMARY_MONITOR",
        "QTILE_SCREEN_GROUPS",
        "QTILE_SCREEN_SERIAL_ORDER",
        "QTILE_SCREEN_PORT_ORDER",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(("n", "expected"), [(0, 1), (1, 0), (2, 2)])
def test_focus_from_left_follows_positions_not_screen_numbers(n, expected):
    # Measured live: Qtile numbers screens in detection order, so screen 0
    # can be the right monitor.
    qtile = FakeQtile(_screen(1920, "DP-1"), _screen(0, "DP-2"), _screen(3840, "X"))

    focus_screen_from_left(qtile, n)

    assert qtile.focused == [expected]


def test_focus_from_left_without_that_many_monitors_does_nothing():
    qtile = FakeQtile(_screen(0, "DP-1"), _screen(1920, "DP-2"))

    focus_screen_from_left(qtile, 2)

    assert qtile.focused == []


def test_pointer_follows_to_the_focused_window():
    # Qtile itself only moves the pointer to a monitor without windows.
    qtile = FakeQtile(_screen(0, "DP-1"), _screen(1920, "DP-2"), pointer=(100, 100))
    qtile.current_window = _window(1920, 40, 800, 600)

    focus_screen_from_left(qtile, 1)

    assert qtile.warps == [(2320, 340)]


def test_pointer_follows_to_the_centre_of_an_empty_monitor():
    qtile = FakeQtile(_screen(0, "DP-1"), _screen(1920, "DP-2"), pointer=(100, 100))

    focus_screen_from_left(qtile, 1)

    assert qtile.warps == [(2880, 540)]


def test_pointer_stays_on_the_monitor_when_the_window_centre_is_outside():
    qtile = FakeQtile(_screen(0, "DP-1"), _screen(1920, "DP-2"), pointer=(100, 100))
    qtile.current_window = _window(3800, 0, 800, 600)

    focus_screen_from_left(qtile, 1)

    assert qtile.warps == [(2880, 540)]


@pytest.mark.parametrize("x", [1920, 2000, 3839])
def test_pointer_already_on_the_monitor_does_not_move(x):
    qtile = FakeQtile(_screen(0, "DP-1"), _screen(1920, "DP-2"), pointer=(x, 5))
    qtile.current_window = _window(1920, 40, 800, 600)

    focus_screen_from_left(qtile, 1)

    assert qtile.warps == []


def test_pointer_follows_to_the_primary_monitor(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "0x2,0x1")
    monkeypatch.setenv("QTILE_PRIMARY_MONITOR", "0x1")
    qtile = FakeQtile(
        _screen(1920, "DP-1", "0x1"), _screen(0, "DP-2", "0x2"), pointer=(100, 100)
    )

    focus_primary_screen(qtile)

    assert qtile.warps == [(2880, 540)]


def test_focus_primary_goes_to_the_configured_monitor(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "0x2,0x1")
    monkeypatch.setenv("QTILE_PRIMARY_MONITOR", "0x1")
    qtile = FakeQtile(_screen(1920, "DP-1", "0x1"), _screen(0, "DP-2", "0x2"))

    focus_primary_screen(qtile)

    assert qtile.focused == [0]


def test_focus_primary_defaults_to_the_first_in_the_configured_order(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "0x2,0x1")
    qtile = FakeQtile(_screen(1920, "DP-1", "0x1"), _screen(0, "DP-2", "0x2"))

    focus_primary_screen(qtile)

    assert qtile.focused == [1]


class FakeGroup:
    def __init__(self, qtile: FakeQtile, name: str) -> None:
        self.qtile = qtile
        self.name = name

    def toscreen(self, screen: int) -> None:
        # Like Qtile: a group already shown elsewhere swaps with this screen's.
        screens = self.qtile.screens
        current = next((s for s in screens if s.group is self), None)
        if current is not None:
            current.group = screens[screen].group
        screens[screen].group = self


def _qtile_with_groups(screens: list[SimpleNamespace], count: int) -> FakeQtile:
    qtile = FakeQtile(*screens)
    qtile.groups = [FakeGroup(qtile, f"g{n}") for n in range(1, count + 1)]
    for screen, group in zip(qtile.screens, qtile.groups, strict=False):
        screen.group = group
    return qtile


def _shown(qtile: FakeQtile, ports: list[str]) -> list[str]:
    by_port = {screen.output.port: screen.group.name for screen in qtile.screens}
    return [by_port[port] for port in ports]


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("", [0, 1, 2, 3]),
        ("2,1", [1, 0, 2, 3]),
        ("3", [2, 0, 1, 3]),
        # Unknown, out-of-range and repeated numbers are skipped.
        ("x, 9, 0, 2, 2", [1, 0, 2, 3]),
        # "²" passes str.isdigit() but int() rejects it.
        ("², 2", [1, 0, 2, 3]),
    ],
)
def test_startup_group_order_reads_workspace_numbers_left_to_right(spec, expected):
    assert startup_group_order(spec, 4) == expected


def test_workspaces_go_left_to_right_by_default():
    # Measured live: Qtile gave workspace 1 to the first output detected, the
    # right monitor, because it numbers screens in detection order.
    qtile = _qtile_with_groups([_screen(1920, "DP-1"), _screen(0, "DP-2")], 7)

    show_groups_from_left(qtile, ["DP-2", "DP-1"])

    assert _shown(qtile, ["DP-2", "DP-1"]) == ["g1", "g2"]


def test_workspaces_per_monitor_come_from_qtile_screen_groups(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_GROUPS", "3,5")
    qtile = _qtile_with_groups([_screen(1920, "DP-1"), _screen(0, "DP-2")], 7)

    show_groups_from_left(qtile, ["DP-2", "DP-1"])

    assert _shown(qtile, ["DP-2", "DP-1"]) == ["g3", "g5"]


def test_scratchpads_are_not_workspaces():
    from libqtile.scratchpad import ScratchPad

    qtile = _qtile_with_groups([_screen(0, "DP-1"), _screen(1920, "DP-2")], 3)
    pad = ScratchPad("scratchpad")
    qtile.groups.insert(0, pad)

    show_groups_from_left(qtile, ["DP-1", "DP-2"])

    assert _shown(qtile, ["DP-1", "DP-2"]) == ["g1", "g2"]


def test_outputs_qtile_does_not_show_are_skipped():
    qtile = _qtile_with_groups([_screen(0, "DP-1")], 3)

    show_groups_from_left(qtile, ["HDMI-A-1", "DP-1"])

    assert _shown(qtile, ["DP-1"]) == ["g1"]


class PointerQtile:
    """Qtile with a pointer position, its screens and a spawn recorder."""

    def __init__(self, pointer: tuple[int, int], *screens: SimpleNamespace) -> None:
        self.screens = list(screens)
        self.core = SimpleNamespace(get_mouse_position=lambda: pointer)
        self.spawned: list[list[str]] = []
        self.windows_map: dict[int, object] = {}

    def find_closest_screen(self, x: int, y: int) -> SimpleNamespace:
        # Like Qtile's lookup for screens in one row: the one holding the point.
        return next(s for s in self.screens if s.x <= x < s.x + 1920 and y >= 0)

    def spawn(self, cmd: list[str]) -> None:
        self.spawned.append(cmd)


def test_zoom_opens_wooz_on_the_monitor_under_the_pointer(monkeypatch):
    monkeypatch.setattr(screen_focus.shutil, "which", lambda name: f"/bin/{name}")
    qtile = PointerQtile((2500, 300), _screen(0, "DP-2"), _screen(1920, "DP-1"))

    zoom_under_pointer(qtile)

    assert qtile.spawned == [["wooz", "--output", "DP-1"]]


def test_zoom_without_wooz_says_how_to_install_it(monkeypatch):
    monkeypatch.setattr(screen_focus.shutil, "which", lambda _name: None)
    qtile = PointerQtile((10, 10), _screen(0, "DP-2"))

    zoom_under_pointer(qtile)

    ((program, *args),) = qtile.spawned
    assert program == "notify-send"
    assert "wooz" in " ".join(args)


class FakeWindow:
    def __init__(self, wm_class: list[str] | None) -> None:
        self.wm_class = wm_class
        self.killed = False

    def get_wm_class(self) -> list[str] | None:
        return self.wm_class

    def kill(self) -> None:
        self.killed = True


def test_zoom_closes_an_open_zoom_instead_of_opening_another(monkeypatch):
    # ctrl+1 toggles: a second wooz would open on top of the first one.
    monkeypatch.setattr(screen_focus.shutil, "which", lambda name: f"/bin/{name}")
    qtile = PointerQtile((10, 10), _screen(0, "DP-2"))
    zoom = FakeWindow(["dev.negrel.wooz"])
    other = FakeWindow(["kitty"])
    qtile.windows_map = {1: other, 2: zoom, 3: SimpleNamespace()}

    zoom_under_pointer(qtile)

    assert zoom.killed
    assert not other.killed
    assert qtile.spawned == []
