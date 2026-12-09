"""Tests for ``src/utils/screen_focus.py``: focus by position and primary."""

from types import SimpleNamespace

import pytest
from src.utils.screen_focus import focus_primary_screen, focus_screen_from_left


class FakeQtile:
    def __init__(self, *screens: SimpleNamespace) -> None:
        self.screens = list(screens)
        self.focused: list[int] = []

    def focus_screen(self, n: int) -> None:
        self.focused.append(n)


def _screen(x: int, port: str, serial: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(x=x, y=0, output=SimpleNamespace(port=port, serial=serial))


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        "QTILE_PRIMARY_MONITOR",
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
