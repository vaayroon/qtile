"""Screen generation over the REAL ``src/modules/screens.py``.

The module is loaded from disk under a throwaway package (bypassing
``modules/__init__``) with only its sibling ``widgets`` module stubbed, so the
tests never import the real widget stack. Qtile hands ``generate_screens`` the
outputs it already knows, so nothing here spawns a process or reads a display.
"""

import importlib.util
import logging
import os
import subprocess
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("libqtile.config")

import cairocffi  # noqa: E402
from libqtile import widget  # noqa: E402
from libqtile.config import ScreenRect  # noqa: E402

SRC = Path(__file__).resolve().parent.parent / "src"
PACKAGE = "_screens_pkg"


def _factory(name: str):
    return lambda: [widget.TextBox(name)]


@pytest.fixture
def screens_module(monkeypatch):
    for name in (
        "QTILE_INTERNAL_OUTPUTS",
        "QTILE_PRIMARY_MONITOR",
        "QTILE_SCREEN_SERIAL_ORDER",
        "QTILE_SCREEN_PORT_ORDER",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.syspath_prepend(str(SRC))

    package = types.ModuleType(PACKAGE)
    package.__path__ = [str(SRC / "modules")]
    stub = types.ModuleType(f"{PACKAGE}.widgets")
    stub.init_widgets_screen1 = _factory("screen1")
    stub.init_widgets_screen2 = _factory("screen2")
    stub.init_widgets_screen3 = _factory("screen3")
    # settings.py reads the saved theme when it is imported: a copy another test
    # imported would carry that test's theme.
    monkeypatch.delitem(sys.modules, "settings", raising=False)
    monkeypatch.setitem(sys.modules, PACKAGE, package)
    monkeypatch.setitem(sys.modules, f"{PACKAGE}.widgets", stub)

    spec = importlib.util.spec_from_file_location(
        f"{PACKAGE}.screens", SRC / "modules" / "screens.py"
    )
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        for name in set(sys.modules) - before:
            if name in ("utils", "settings") or name.startswith("utils."):
                del sys.modules[name]


def _bar_labels(screens) -> list[str]:
    return [screen.top.widgets[0].text for screen in screens]


def _output(
    port: str | None,
    serial: str | None = None,
    size: tuple[int, int] | None = (192, 108),
):
    rect = ScreenRect(0, 0, *size) if size is not None else None
    return SimpleNamespace(
        port=port, make="make", model="model", serial=serial, rect=rect
    )


def _png_size(path: str) -> tuple[int, int]:
    surface = cairocffi.ImageSurface.create_from_png(path)
    return surface.get_width(), surface.get_height()


def test_one_screen_per_output_in_port_order(screens_module):
    screens = screens_module.generate_screens_module(
        [_output("DP-0"), _output("HDMI-0")]
    )

    assert _bar_labels(screens) == ["screen1", "screen2"]


def test_bars_follow_the_monitor_order_not_the_output_order(
    screens_module, monkeypatch
):
    # Qtile pairs the returned screens with its outputs by index, so screen i
    # must carry the bar of output i's rank in the configured order.
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "LEFT,MIDDLE,RIGHT")
    outputs = [
        _output("DP-1", serial="RIGHT"),
        _output("DP-2", serial="LEFT"),
        _output("HDMI-A-1", serial="MIDDLE"),
    ]

    screens = screens_module.generate_screens_module(outputs)

    assert _bar_labels(screens) == ["screen3", "screen1", "screen2"]


def test_port_order_ranks_outputs_without_known_serials(screens_module, monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_PORT_ORDER", "HDMI-A-1,DP-1")

    screens = screens_module.generate_screens_module(
        [_output("DP-1"), _output("HDMI-A-1")]
    )

    assert _bar_labels(screens) == ["screen2", "screen1"]


def test_the_primary_monitor_gets_the_main_bar_wherever_it_sits(
    screens_module, monkeypatch
):
    # Position and primary are separate: the right monitor can carry the tray.
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "LEFT,RIGHT")
    monkeypatch.setenv("QTILE_PRIMARY_MONITOR", "RIGHT")
    outputs = [_output("DP-1", serial="RIGHT"), _output("DP-2", serial="LEFT")]

    screens = screens_module.generate_screens_module(outputs)

    assert _bar_labels(screens) == ["screen1", "screen2"]


def test_a_primary_in_the_middle_keeps_the_others_in_position_order(
    screens_module, monkeypatch
):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "LEFT,MIDDLE,RIGHT")
    monkeypatch.setenv("QTILE_PRIMARY_MONITOR", "MIDDLE")
    outputs = [
        _output("HDMI-A-1", serial="LEFT"),
        _output("DP-1", serial="MIDDLE"),
        _output("eDP-1", serial="RIGHT"),
    ]

    screens = screens_module.generate_screens_module(outputs)

    assert _bar_labels(screens) == ["screen2", "screen1", "screen3"]


def test_the_primary_monitor_can_be_named_by_port(screens_module, monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_PORT_ORDER", "DP-1,DP-2")
    monkeypatch.setenv("QTILE_PRIMARY_MONITOR", "DP-2")

    screens = screens_module.generate_screens_module([_output("DP-1"), _output("DP-2")])

    assert _bar_labels(screens) == ["screen2", "screen1"]


def test_an_unknown_primary_monitor_keeps_the_leftmost_as_primary(
    screens_module, monkeypatch
):
    # An X11 port name such as HDMI-0 matches no Wayland output.
    monkeypatch.setenv("QTILE_SCREEN_PORT_ORDER", "DP-1,DP-2")
    monkeypatch.setenv("QTILE_PRIMARY_MONITOR", "HDMI-0")

    screens = screens_module.generate_screens_module([_output("DP-1"), _output("DP-2")])

    assert _bar_labels(screens) == ["screen1", "screen2"]


def test_no_outputs_builds_exactly_one_screen(screens_module):
    assert _bar_labels(screens_module.generate_screens_module([])) == ["screen1"]


def test_extra_outputs_reuse_the_screen3_widgets(screens_module):
    # No configured order, so only the name tie-break ranks.
    outputs = [_output(f"HDMI-A-{n}") for n in range(1, 6)]

    screens = screens_module.generate_screens_module(outputs)

    assert _bar_labels(screens) == [
        "screen1",
        "screen2",
        "screen3",
        "screen3",
        "screen3",
    ]


def test_output_without_port_still_gets_a_screen(screens_module):
    screens = screens_module.generate_screens_module([_output(None)])

    assert _bar_labels(screens) == ["screen1"]


def test_screens_paint_the_themes_screen_colour(screens_module):
    from settings import palette

    (screen,) = screens_module.generate_screens_module([_output("DP-1")])

    assert screen.background == palette.screen_bg


def test_each_screen_gets_the_themes_wallpaper_at_its_outputs_size(screens_module):
    screens = screens_module.generate_screens_module(
        [_output("DP-1", size=(192, 108)), _output("DP-2", size=(108, 192))]
    )

    assert [_png_size(s.wallpaper) for s in screens] == [(192, 108), (108, 192)]
    assert {s.wallpaper_mode for s in screens} == {"fill"}
    cache = Path(os.environ["XDG_CACHE_HOME"]) / "qtile" / "wallpapers"
    assert {Path(s.wallpaper).parent for s in screens} == {cache}


@pytest.fixture
def classic_chosen():
    from src.utils import themes

    themes.save_choice(themes.Choice("classic", None), themes.state_path())


@pytest.mark.usefixtures("classic_chosen")
def test_a_theme_without_a_wallpaper_keeps_the_solid_colour(screens_module):
    from settings import palette

    (screen,) = screens_module.generate_screens_module([_output("DP-1")])

    assert screen.wallpaper is None
    assert screen.background == palette.screen_bg


def test_an_output_without_a_size_gets_no_wallpaper(screens_module):
    (screen,) = screens_module.generate_screens_module([_output("DP-1", size=None)])

    assert screen.wallpaper is None


def test_no_outputs_gets_no_wallpaper(screens_module):
    (screen,) = screens_module.generate_screens_module([])

    assert screen.wallpaper is None


def test_screens_take_the_wallpaper_settings_already_loaded(screens_module):
    # One theme lookup per config load, so a broken theme is logged once.
    import settings

    assert screens_module.WALLPAPER is settings.wallpaper


def test_a_kept_screen_follows_its_outputs_new_size(screens_module):
    (first,) = screens_module.generate_screens_module(
        [_output("DP-1", serial="A", size=(192, 108))]
    )
    (again,) = screens_module.generate_screens_module(
        [_output("DP-1", serial="A", size=(96, 54))]
    )

    assert again is first
    assert _png_size(again.wallpaper) == (96, 54)


def test_the_bar_is_32px_slightly_see_through_with_a_line_below(screens_module):
    from settings import palette

    (screen,) = screens_module.generate_screens_module([_output("DP-1")])
    top = screen.top

    assert top.size == 32
    # 0xE0 alpha: 88% opaque, so the wallpaper shows a little through the bar.
    assert top._user_config["background"] == palette.bg + "E0"
    assert top._user_config["border_width"] == [0, 0, 1, 0]
    assert top._user_config["border_color"] == palette.line


def test_regenerating_the_same_outputs_reuses_the_screens(screens_module):
    # Qtile calls generate_screens on every screen reconfiguration (twice at
    # startup on Wayland) and only finalizes screens whose output vanished, so a
    # fresh Screen per call leaves the previous bar mapped and orphaned.
    outputs = [_output("DP-1", serial="A"), _output("DP-2", serial="B")]

    first = screens_module.generate_screens_module(outputs)
    second = screens_module.generate_screens_module(
        [_output("DP-1", serial="A"), _output("DP-2", serial="B")]
    )

    assert [a is b for a, b in zip(first, second, strict=True)] == [True, True]


def test_an_output_that_changes_rank_gets_a_new_bar_and_the_old_one_closes(
    screens_module, monkeypatch
):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "A,B")
    (screen_a, screen_b) = screens_module.generate_screens_module(
        [_output("DP-1", serial="A"), _output("DP-2", serial="B")]
    )
    finalized = []
    for name, screen in (("A", screen_a), ("B", screen_b)):
        # Qtile configured both bars, so each owns a window.
        monkeypatch.setattr(screen.top, "window", object())
        monkeypatch.setattr(
            screen.top, "finalize", lambda name=name: finalized.append(name)
        )

    # Unplugging A moves B from the second bar to the first one.
    (new_b,) = screens_module.generate_screens_module([_output("DP-2", serial="B")])

    assert (new_b is not screen_b, _bar_labels([new_b]), finalized) == (
        True,
        ["screen1"],
        ["B"],
    )


def test_a_bar_that_fails_to_close_does_not_stop_the_new_screens(
    screens_module, monkeypatch, caplog
):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "A,B")
    (_screen_a, screen_b) = screens_module.generate_screens_module(
        [_output("DP-1", serial="A"), _output("DP-2", serial="B")]
    )
    monkeypatch.setattr(screen_b.top, "window", object())

    def broken_finalize():
        raise RuntimeError("widget finalize failed")

    monkeypatch.setattr(screen_b.top, "finalize", broken_finalize)

    with caplog.at_level(logging.ERROR):
        (new_b,) = screens_module.generate_screens_module([_output("DP-2", serial="B")])

    assert _bar_labels([new_b]) == ["screen1"]
    assert any("DP-2" in message for message in caplog.messages)


def test_generating_screens_spawns_no_process(screens_module, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("screens.py must not start a process")

    monkeypatch.setattr(subprocess, "Popen", boom)

    assert len(screens_module.generate_screens_module([_output("DP-1")])) == 1
