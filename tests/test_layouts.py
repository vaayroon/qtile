"""Layouts over the REAL ``src/modules/layouts.py``.

Loaded from disk with ``src`` on ``sys.path`` and ``dotenv.dotenv_values``
stubbed, so the developer's own ``.env`` never leaks in.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("libqtile.layout")

SRC = Path(__file__).resolve().parent.parent / "src"
_OWN_PREFIXES = ("settings", "utils")


@pytest.fixture
def layouts_module(monkeypatch):
    monkeypatch.setattr("dotenv.dotenv_values", lambda *_a, **_k: {})
    monkeypatch.syspath_prepend(str(SRC))

    def _owned(name: str) -> bool:
        return any(name == p or name.startswith(p + ".") for p in _OWN_PREFIXES)

    for name in [n for n in sys.modules if _owned(n)]:
        monkeypatch.delitem(sys.modules, name)

    spec = importlib.util.spec_from_file_location(
        "_layouts_under_test", SRC / "modules" / "layouts.py"
    )
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        for name in set(sys.modules) - before:
            if _owned(name):
                del sys.modules[name]


def _layout(module, name: str):
    return next(lay for lay in module.layouts if type(lay).__name__ == name)


@pytest.fixture
def classic_layouts(request):
    # The choice first: settings.py reads it when it loads.
    from src.utils import themes

    themes.save_choice(themes.Choice("classic", None), themes.state_path())
    return request.getfixturevalue("layouts_module")


def test_classic_tree_tab_keeps_its_colours(classic_layouts):
    tree = _layout(classic_layouts, "TreeTab")

    assert {
        key: getattr(tree, key)
        for key in ("bg_color", "active_bg", "active_fg", "inactive_bg", "inactive_fg")
    } == {
        "bg_color": "#141414",
        "active_bg": "#90C435",
        "active_fg": "#000000",
        "inactive_bg": "#384323",
        "inactive_fg": "#a0a0a0",
    }


def test_classic_floating_borders_keep_their_colours(classic_layouts):
    floating = _layout(classic_layouts, "Floating")

    assert (floating.border_focus, floating.border_normal) == ("#90C435", "#1D2330")


@pytest.fixture
def themed_layouts(request):
    # The theme first: settings.py reads it when it loads.
    request.getfixturevalue("distinct_palette")
    return request.getfixturevalue("layouts_module")


def test_layouts_take_the_colour_of_their_roles(themed_layouts, distinct_palette):
    tree = _layout(themed_layouts, "TreeTab")
    floating = _layout(themed_layouts, "Floating")

    assert (tree.bg_color, tree.active_bg, tree.active_fg) == (
        distinct_palette["tree_bg"],
        distinct_palette["tree_active_bg"],
        distinct_palette["tree_active_fg"],
    )
    assert (tree.inactive_bg, tree.inactive_fg) == (
        distinct_palette["tree_inactive_bg"],
        distinct_palette["tree_inactive_fg"],
    )
    assert (floating.border_focus, floating.border_normal) == (
        distinct_palette["floating"],
        distinct_palette["border_normal"],
    )


BORDERED = (
    "MonadWide",
    "RatioTile",
    "VerticalTile",
    "Matrix",
    "Zoomy",
    "MonadTall",
    "Max",
    "Tile",
    "Stack",
    "Floating",
)


@pytest.mark.parametrize("name", BORDERED)
def test_every_layout_draws_the_themes_border(themed_layouts, distinct_palette, name):
    # Qtile's own is a pure blue line of one pixel.
    focused = distinct_palette["floating" if name == "Floating" else "accent"]
    layout = _layout(themed_layouts, name)

    assert (
        layout.border_focus,
        layout.border_normal,
        layout.border_width,
        layout.margin,
    ) == (focused, distinct_palette["border_normal"], 2, 6)


def test_no_layout_is_left_out(themed_layouts):
    names = {type(lay).__name__ for lay in themed_layouts.layouts}

    assert names == {*BORDERED, "TreeTab"}


def test_tree_tab_titles_and_urgent_tabs_take_their_roles(
    themed_layouts, distinct_palette
):
    tree = _layout(themed_layouts, "TreeTab")

    assert tree.section_fg == distinct_palette["tree_inactive_fg"]
    assert (tree.urgent_bg, tree.urgent_fg) == (
        distinct_palette["alert"],
        distinct_palette["bg"],
    )
