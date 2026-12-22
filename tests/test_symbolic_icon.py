"""Symbolic icons drawn in the theme's colour."""

import cairocffi
import pytest
from src.widgets import symbolic_icon
from src.widgets.symbolic_icon import ICON_DIR, SymbolicIcon, load_svg, paint_icon

SIZE = 16


def _render(name: str, colour: str, *, size: int = SIZE) -> cairocffi.ImageSurface:
    surface = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, size, size)
    paint_icon(cairocffi.Context(surface), load_svg(name), colour, 0, 0, size)
    surface.flush()
    return surface


def _pixels(surface: cairocffi.ImageSurface) -> list[tuple[int, int, int, int]]:
    """(r, g, b, alpha) of every pixel, with the colour un-premultiplied."""
    data = bytes(surface.get_data())
    pixels = []
    for i in range(0, len(data), 4):
        b, g, r, a = data[i : i + 4]
        if a:
            r, g, b = (round(c * 255 / a) for c in (r, g, b))
        pixels.append((r, g, b, a))
    return pixels


def test_an_icon_is_drawn_in_the_colour_asked_for():
    drawn = [p for p in _pixels(_render("am-memory", "#4C7BD9")) if p[3] == 255]

    assert drawn
    assert {p[:3] for p in drawn} == {(0x4C, 0x7B, 0xD9)}


def test_an_icon_leaves_the_rest_transparent():
    pixels = _pixels(_render("am-memory", "#ffffff"))

    assert any(p[3] == 0 for p in pixels)


def test_an_icon_scales_to_the_size_asked_for():
    small = sum(p[3] for p in _pixels(_render("am-memory", "#ffffff", size=16)))
    big = sum(p[3] for p in _pixels(_render("am-memory", "#ffffff", size=32)))

    assert big == pytest.approx(4 * small, rel=0.15)


def test_an_svg_without_its_namespace_still_loads():
    # money-symbolic ships without xmlns; librsvg refuses such a file.
    raw = (ICON_DIR / "money-symbolic.svg").read_bytes()
    assert b"http://www.w3.org/2000/svg" not in raw

    assert b'xmlns="http://www.w3.org/2000/svg"' in load_svg("money")
    assert any(p[3] for p in _pixels(_render("money", "#ffffff")))


def test_an_unknown_icon_is_an_error_naming_it():
    with pytest.raises(FileNotFoundError, match="no-such-icon"):
        load_svg("no-such-icon")


def test_the_icons_carry_their_licence():
    assert (
        (ICON_DIR / "COPYING")
        .read_text()
        .startswith(" " * 20 + "GNU GENERAL PUBLIC LICENSE")
    )
    listed = (ICON_DIR / "README.md").read_text()
    for svg in ICON_DIR.glob("*.svg"):
        assert f"`{svg.name}`" in listed


def test_the_widget_is_as_wide_as_its_icon_and_padding():
    icon = SymbolicIcon(icon="am-memory", colour="#ffffff", size=16, padding=5)

    assert icon.calculate_length() == 26


def test_space_before_the_icon_adds_to_its_width():
    icon = SymbolicIcon(icon="am-memory", size=16, padding=4, space_before=10)

    assert icon.calculate_length() == 34


def test_a_missing_icon_leaves_an_empty_widget_and_a_warning(caplog, monkeypatch):
    icon = SymbolicIcon(icon="no-such-icon", colour="#ffffff")
    monkeypatch.setattr(symbolic_icon.base._Widget, "_configure", lambda *_a: None)

    with caplog.at_level("WARNING", logger="libqtile"):
        icon._configure(None, None)

    assert icon.svg is None
    assert any("no-such-icon" in r.getMessage() for r in caplog.records)
