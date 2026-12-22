"""Generated wallpapers: the picture, its size, the cache and the failures."""

import functools
import logging
from pathlib import Path

import cairocffi
import pytest
from src.utils import wallpaper
from src.utils.themes import Wallpaper

NORD_DARK = Wallpaper(
    top="#23272F", bottom="#23272F", glow=("#4C7BD9", "#8FB3E8", "#82AC5D")
)
NORD_LIGHT = Wallpaper(
    top="#FFFFFF", bottom="#F3F4F6", glow=("#4C7BD9", "#8FB3E8", "#82AC5D")
)


@pytest.fixture
def caplog_qtile(caplog):
    caplog.set_level(logging.WARNING, logger="libqtile")
    return caplog


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


@functools.cache
def _png(path: Path) -> tuple[bytes, int]:
    surface = cairocffi.ImageSurface.create_from_png(str(path))
    return bytes(surface.get_data()), surface.get_stride()


def _pixel(path: Path, x: int, y: int) -> tuple[int, int, int]:
    data, stride = _png(path)
    offset = y * stride + x * 4
    # ARGB32 is stored little-endian: B, G, R, A.
    blue, green, red = data[offset], data[offset + 1], data[offset + 2]
    return red, green, blue


def _distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return max(abs(x - y) for x, y in zip(a, b, strict=True))


def _size(path: Path) -> tuple[int, int]:
    surface = cairocffi.ImageSurface.create_from_png(str(path))
    return surface.get_width(), surface.get_height()


def test_the_wallpaper_is_a_png_of_the_monitors_size(tmp_path):
    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)

    assert path is not None
    assert path.parent == tmp_path
    assert _size(path) == (480, 270)


@pytest.mark.parametrize("theme", [NORD_DARK, NORD_LIGHT], ids=["dark", "light"])
def test_the_corner_away_from_the_glows_is_the_top_colour(tmp_path, theme):
    path = wallpaper.wallpaper_path(theme, 480, 270, cache_dir=tmp_path)

    assert path is not None
    assert _distance(_pixel(path, 0, 0), _rgb(theme.top)) <= 2


def test_the_first_glow_tints_the_bottom_left(tmp_path):
    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)

    assert path is not None
    # Where the mockup puts the first glow: (420, 860) of 1920x1080.
    seen = _pixel(path, 105, 215)
    glow = _rgb(NORD_DARK.glow[0])
    assert _distance(seen, glow) < _distance(_rgb(NORD_DARK.bottom), glow)


def test_the_glow_fades_out_without_a_hard_edge(tmp_path):
    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)

    assert path is not None
    # Along a line out of the first glow, no step between neighbours is large.
    row = [_pixel(path, x, 215) for x in range(105, 330)]
    steps = [_distance(a, b) for a, b in zip(row, row[1:], strict=False)]
    assert max(steps) <= 3


@pytest.mark.parametrize(
    ("width", "height"), [(1920, 1080), (2560, 1080), (1080, 1920)]
)
def test_every_monitor_shape_is_filled(tmp_path, width, height):
    path = wallpaper.wallpaper_path(NORD_DARK, width, height, cache_dir=tmp_path)

    assert path is not None
    assert _size(path) == (width, height)


def test_a_wallpaper_already_drawn_is_not_drawn_again(tmp_path, monkeypatch):
    first = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)
    monkeypatch.setattr(wallpaper, "render", _must_not_render)

    again = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)

    assert again == first


def _must_not_render(*_args, **_kwargs):
    raise AssertionError("rendered again")


def test_each_theme_size_and_renderer_version_has_its_own_file(tmp_path, monkeypatch):
    dark = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)
    light = wallpaper.wallpaper_path(NORD_LIGHT, 480, 270, cache_dir=tmp_path)
    bigger = wallpaper.wallpaper_path(NORD_DARK, 640, 360, cache_dir=tmp_path)
    monkeypatch.setattr(wallpaper, "RENDERER_VERSION", wallpaper.RENDERER_VERSION + 1)
    redrawn = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)

    assert len({dark, light, bigger, redrawn}) == 4


def test_the_cache_lives_in_the_xdg_cache_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    assert wallpaper.cache_dir() == tmp_path / "cache" / "qtile" / "wallpapers"


def test_without_xdg_cache_home_the_cache_lives_in_dot_cache(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert wallpaper.cache_dir() == tmp_path / ".cache" / "qtile" / "wallpapers"


def test_the_default_cache_directory_is_created(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    path = wallpaper.wallpaper_path(NORD_DARK, 48, 27)

    assert path is not None
    assert path.parent == tmp_path / "cache" / "qtile" / "wallpapers"
    assert path.is_file()


def test_your_own_image_is_used_as_it_is(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    image = tmp_path / "Pictures" / "beach.png"
    image.parent.mkdir()
    image.write_bytes(b"png")
    monkeypatch.setattr(wallpaper, "render", _must_not_render)

    path = wallpaper.wallpaper_path(
        Wallpaper(image="~/Pictures/beach.png"), 480, 270, cache_dir=tmp_path
    )

    assert path == image


def test_a_missing_image_is_logged_and_gives_no_wallpaper(tmp_path, caplog_qtile):
    missing = tmp_path / "gone.png"

    path = wallpaper.wallpaper_path(
        Wallpaper(image=str(missing)), 480, 270, cache_dir=tmp_path
    )

    assert path is None
    assert str(missing) in caplog_qtile.text


def test_a_wallpaper_that_cannot_be_written_is_logged_and_leaves_nothing(
    tmp_path, caplog_qtile
):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the directory should be")

    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=blocked / "w")

    assert path is None
    assert "wallpaper" in caplog_qtile.text
    assert sorted(p.name for p in tmp_path.iterdir()) == ["blocked"]


def test_a_failed_drawing_leaves_no_temporary_file(tmp_path, monkeypatch, caplog_qtile):
    def broken(*_args, **_kwargs):
        raise RuntimeError("cairo failed")

    monkeypatch.setattr(wallpaper, "render", broken)

    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, cache_dir=tmp_path)

    assert path is None
    assert "cairo failed" in caplog_qtile.text
    assert list(tmp_path.iterdir()) == []
