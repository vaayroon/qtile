"""The bar's workspaces: this screen's group as an icon, the rest as chips."""

from types import SimpleNamespace

import cairocffi
import pytest
from src.utils.group_specs import GROUP_ICONS, GROUP_SPECS
from src.widgets.symbolic_icon import ICON_DIR
from src.widgets.workspaces import (
    ALERT,
    CHIP,
    FOCUS,
    OWN,
    Colours,
    Geometry,
    Workspaces,
    cell_kinds,
    group_at,
    layout_cells,
    paint_cells,
)

GEOMETRY = Geometry(icon_cell=30, chip_cell=20, cell_height=24, icon_size=16)
COLOURS = Colours(
    accent="#4c7bd9", on_accent="#ffffff", text="#d9dce3", muted="#a2abbc"
)


def _window(urgent: bool = False):
    return SimpleNamespace(urgent=urgent)


def _group(name: str, *, screen=None, windows=(), label: str | None = None):
    return SimpleNamespace(
        name=name,
        label=name if label is None else label,
        screen=screen,
        windows=list(windows),
    )


@pytest.fixture
def screens():
    return SimpleNamespace(left=object(), middle=object(), right=object())


def test_the_focused_screen_shows_its_group_in_the_accent_pill(screens):
    groups = [_group("a", screen=screens.left), _group("b"), _group("c")]

    kinds = cell_kinds(groups, bar_screen=screens.left, current_screen=screens.left)

    assert [(g.name, k) for g, k in kinds] == [("a", FOCUS), ("b", CHIP), ("c", CHIP)]


def test_a_screen_without_focus_shows_its_group_as_a_plain_icon(screens):
    groups = [_group("a", screen=screens.left), _group("b", screen=screens.middle)]

    kinds = cell_kinds(groups, bar_screen=screens.middle, current_screen=screens.left)

    # The group on the other screen is a chip here: each bar shows its own.
    assert [k for _, k in kinds] == [CHIP, OWN]


def test_a_group_with_an_urgent_window_is_an_alert_chip(screens):
    groups = [
        _group("a", screen=screens.left),
        _group("b", windows=[_window(), _window(urgent=True)]),
        _group("c", windows=[_window()]),
    ]

    kinds = cell_kinds(groups, bar_screen=screens.left, current_screen=screens.left)

    assert [k for _, k in kinds] == [FOCUS, ALERT, CHIP]


def test_an_urgent_window_on_this_screens_group_keeps_the_icon(screens):
    groups = [_group("a", screen=screens.left, windows=[_window(urgent=True)])]

    kinds = cell_kinds(groups, bar_screen=screens.left, current_screen=screens.left)

    assert [k for _, k in kinds] == [FOCUS]


def test_groups_without_a_label_are_left_out(screens):
    # The scratchpad group has an empty label, like in Qtile's GroupBox.
    groups = [_group("a", screen=screens.left), _group("scratchpad", label="")]

    kinds = cell_kinds(groups, bar_screen=screens.left, current_screen=screens.left)

    assert [g.name for g, _ in kinds] == ["a"]


def test_icons_take_a_wide_cell_and_chips_a_narrow_one():
    cells = layout_cells([FOCUS, CHIP, ALERT, OWN], GEOMETRY)

    assert [(c.x, c.width) for c in cells] == [(0, 30), (30, 20), (50, 20), (70, 30)]


def test_cells_can_start_after_a_margin():
    cells = layout_cells([FOCUS, CHIP], GEOMETRY, start=9)

    assert [(c.x, c.width) for c in cells] == [(9, 30), (39, 20)]
    assert [group_at(cells, x) for x in (8, 9, 39)] == [None, 0, 1]


def test_a_click_finds_the_cell_under_the_pointer():
    cells = layout_cells([FOCUS, CHIP, CHIP], GEOMETRY)

    assert [group_at(cells, x) for x in (0, 29, 30, 49, 50, 69)] == [0, 0, 1, 1, 2, 2]
    assert group_at(cells, 70) is None
    assert group_at(cells, -1) is None


def test_every_group_has_an_icon_in_the_assets():
    assert len(GROUP_ICONS) == len(GROUP_SPECS) == 7
    for icon in GROUP_ICONS.values():
        assert (ICON_DIR / f"{icon}-symbolic.svg").is_file(), icon


# --- drawing -----------------------------------------------------------------

HEIGHT = 32


def _paint(kinds, icons):
    width = sum(c.width for c in layout_cells(kinds, GEOMETRY))
    surface = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, width, HEIGHT)
    cells = layout_cells(kinds, GEOMETRY)
    paint_cells(cairocffi.Context(surface), cells, icons, HEIGHT, GEOMETRY, COLOURS)
    surface.flush()
    return surface


def _pixel(surface, x, y):
    data = surface.get_data()
    i = y * surface.get_stride() + x * 4
    b, g, r, a = data[i : i + 4]
    return f"#{r:02x}{g:02x}{b:02x}" if a == 255 else None


def test_the_focused_cell_is_an_accent_pill():
    surface = _paint([FOCUS], ["avatar-default"])

    # A corner of the pill, away from the icon and the rounded edge.
    assert _pixel(surface, 8, 6) == COLOURS.accent
    assert _pixel(surface, 0, 0) is None


def test_a_chip_is_a_small_bar_in_the_muted_colour():
    surface = _paint([CHIP], ["avatar-default"])

    assert _pixel(surface, 10, HEIGHT // 2) == COLOURS.muted
    assert _pixel(surface, 10, 4) is None


def test_an_alert_chip_is_in_the_accent_colour():
    surface = _paint([ALERT], ["avatar-default"])

    assert _pixel(surface, 10, HEIGHT // 2) == COLOURS.accent


def test_an_own_icon_has_no_pill():
    surface = _paint([OWN], ["avatar-default"])

    assert _pixel(surface, 8, 6) is None


def test_the_widget_reacts_to_what_changes_the_groups():
    widget = Workspaces(icons=GROUP_ICONS)

    assert set(widget.HOOKS) >= {
        "setgroup",
        "changegroup",
        "current_screen_change",
        "client_urgent_hint_changed",
        "client_managed",
        "client_killed",
        "group_window_add",
    }
    from libqtile import hook

    assert all(hasattr(hook.subscribe, name) for name in widget.HOOKS)


def _bar_widget(groups, screen, *, margin):
    widget = Workspaces(icons=GROUP_ICONS, margin=margin, **GEOMETRY._asdict())
    shown = []
    widget.qtile = SimpleNamespace(groups=groups, current_screen=screen)
    widget.bar = SimpleNamespace(
        screen=SimpleNamespace(
            set_group=lambda group, warp: shown.append((group.name, warp)),
            **vars(screen),
        )
    )
    return widget, shown


def test_the_widget_keeps_its_margin_for_width_and_clicks():
    screen = SimpleNamespace()
    groups = [_group("a"), _group("b")]
    widget, shown = _bar_widget(groups, screen, margin=9)
    groups[0].screen = widget.bar.screen
    widget.qtile.current_screen = widget.bar.screen

    # A 30px icon cell and a 20px chip, with 9px on each side.
    assert widget.calculate_length() == 68
    for x in (5, 10, 45):
        widget.button_press(x, 0, 1)

    # A click does not move the pointer.
    assert shown == [("a", False), ("b", False)]
