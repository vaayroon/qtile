"""The icon of an app, found by the name it has on the bus."""

import logging

import pytest
from src.widgets import app_icon as module

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"/>'


@pytest.fixture
def theme(tmp_path, monkeypatch):
    """Icons by name, as the icon theme "Icons" would find them."""
    icons = {}

    def find(name, _size, wanted, _extensions):
        return icons.get(name) if wanted == "Icons" else None

    def add(name, content=SVG):
        path = tmp_path / f"{name}.svg"
        path.write_text(content)
        icons[name] = str(path)

    monkeypatch.setattr(module, "getIconPath", find)
    module.app_icon.cache_clear()
    yield add
    module.app_icon.cache_clear()


@pytest.mark.parametrize(
    ("app", "icon"),
    [("brave", "brave"), ("ytm_rs", "ytm-rs"), ("VLC", "vlc"), ("My_App", "my-app")],
)
def test_the_icon_is_found_by_the_name_on_the_bus(theme, app, icon):
    # A bus name cannot have the dash that icon names often have.
    theme(icon)

    found = module.app_icon(app, "Icons", 18)

    assert (found.name, found.width, found.height) == (icon, 18, 18)


@pytest.mark.parametrize("app", ["", "unknown"])
def test_an_unknown_app_has_no_icon(theme, app):
    theme("brave")

    assert module.app_icon(app, "Icons", 18) is None


def test_a_broken_icon_is_logged_and_left_out(theme, caplog):
    theme("brave", "not an image")

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        assert module.app_icon("brave", "Icons", 18) is None

    assert any("brave" in r.getMessage() for r in caplog.records)


def test_a_broken_icon_theme_is_logged_once_and_leaves_no_icon(
    theme, monkeypatch, caplog
):
    # The bar asks on every redraw, and must be drawn all the same.
    theme("brave")

    def broken(*_args):
        raise ValueError("bad index.theme")

    monkeypatch.setattr(module, "getIconPath", broken)

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        assert module.app_icon("brave", "Icons", 18) is None
        assert module.app_icon("brave", "Icons", 18) is None

    assert len([r for r in caplog.records if "bad index" in r.getMessage()]) == 1
