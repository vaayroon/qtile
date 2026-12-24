"""Generated wallpapers: the picture, its size, the cache and the failures."""

import functools
import logging
from pathlib import Path

import cairocffi
import pytest
from src.utils import themes, wallpaper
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
    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)

    assert path is not None
    assert path.parent == tmp_path
    assert _size(path) == (480, 270)


@pytest.mark.parametrize("theme", [NORD_DARK, NORD_LIGHT], ids=["dark", "light"])
def test_the_corner_away_from_the_glows_is_the_top_colour(tmp_path, theme):
    path = wallpaper.wallpaper_path(theme, 480, 270, directory=tmp_path)

    assert path is not None
    assert _distance(_pixel(path, 0, 0), _rgb(theme.top)) <= 2


def test_the_first_glow_tints_the_bottom_left(tmp_path):
    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)

    assert path is not None
    # Where the mockup puts the first glow: (420, 860) of 1920x1080.
    seen = _pixel(path, 105, 215)
    glow = _rgb(NORD_DARK.glow[0])
    assert _distance(seen, glow) < _distance(_rgb(NORD_DARK.bottom), glow)


def test_the_glow_fades_out_without_a_hard_edge(tmp_path):
    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)

    assert path is not None
    # Along a line out of the first glow, no step between neighbours is large.
    row = [_pixel(path, x, 215) for x in range(105, 330)]
    steps = [_distance(a, b) for a, b in zip(row, row[1:], strict=False)]
    assert max(steps) <= 3


@pytest.mark.parametrize(
    ("width", "height", "points"),
    [
        # Wider than 16:9: the full width shows and the top and bottom are cut.
        (2560, 1080, [(420, 860), (1650, 300), (1300, 900)]),
        # Portrait: the full height shows and the sides are cut.
        (1080, 1920, [(1000, 300), (1200, 950), (700, 1050)]),
    ],
    ids=["ultrawide", "portrait"],
)
def test_other_monitor_shapes_are_covered_like_the_mockup(
    tmp_path, width, height, points
):
    reference = wallpaper.wallpaper_path(NORD_DARK, 1920, 1080, directory=tmp_path)
    path = wallpaper.wallpaper_path(NORD_DARK, width, height, directory=tmp_path)

    assert reference is not None
    assert path is not None
    assert _size(path) == (width, height)
    scale = max(width / 1920, height / 1080)
    left, top = (width - 1920 * scale) / 2, (height - 1080 * scale) / 2
    for x, y in points:
        seen = _pixel(path, round(left + x * scale), round(top + y * scale))
        assert _distance(seen, _pixel(reference, x, y)) <= 3, (x, y)


def test_the_waves_have_edges(tmp_path):
    path = wallpaper.wallpaper_path(NORD_DARK, 1920, 1080, directory=tmp_path)

    assert path is not None
    # Both waves start at the left edge, at 760 and 880.
    for y in (760, 880):
        above, below = _pixel(path, 1, y - 4), _pixel(path, 1, y + 4)
        assert _distance(above, below) >= 8, y


def _tint(path: Path, x: int, y: int, base: str, glow: str) -> float:
    """How far the pixel went from the base colour towards the glow, 0 to 1."""
    seen, start, end = _pixel(path, x, y), _rgb(base), _rgb(glow)
    moved = sum((s - b) * (e - b) for s, b, e in zip(seen, start, end, strict=True))
    span = sum((e - b) ** 2 for b, e in zip(start, end, strict=True))
    return moved / span


def test_the_third_glow_is_stronger_on_a_light_wallpaper(tmp_path):
    dark = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)
    light = wallpaper.wallpaper_path(NORD_LIGHT, 480, 270, directory=tmp_path)

    assert dark is not None
    assert light is not None
    # The mockup: 35% on dark, 55% on light, at (1650, 300).
    on_dark = _tint(dark, 412, 75, NORD_DARK.top, NORD_DARK.glow[2])
    on_light = _tint(light, 412, 75, NORD_LIGHT.top, NORD_LIGHT.glow[2])
    assert on_dark == pytest.approx(0.35, abs=0.05)
    assert on_light == pytest.approx(0.55, abs=0.05)


def test_a_wallpaper_already_drawn_is_not_drawn_again(tmp_path, monkeypatch):
    first = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)
    monkeypatch.setattr(wallpaper, "render", _must_not_render)

    again = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)

    assert again == first


def _must_not_render(*_args, **_kwargs):
    raise AssertionError("rendered again")


def test_an_empty_cached_file_is_drawn_again(tmp_path):
    first = wallpaper.wallpaper_path(NORD_DARK, 48, 27, directory=tmp_path)
    assert first is not None
    # What a power cut right after the rename can leave behind.
    first.write_bytes(b"")

    again = wallpaper.wallpaper_path(NORD_DARK, 48, 27, directory=tmp_path)

    assert again == first
    assert _size(again) == (48, 27)


def test_the_png_reaches_the_disk_before_it_gets_its_name(tmp_path, monkeypatch):
    calls = []
    real_fsync, real_replace = wallpaper.os.fsync, wallpaper.os.replace

    def fsync(fd):
        calls.append("fsync")
        real_fsync(fd)

    def replace(source, target):
        calls.append("replace")
        real_replace(source, target)

    monkeypatch.setattr(wallpaper.os, "fsync", fsync)
    monkeypatch.setattr(wallpaper.os, "replace", replace)

    assert wallpaper.wallpaper_path(NORD_DARK, 48, 27, directory=tmp_path)
    assert calls == ["fsync", "replace"]


def test_the_renderer_draws_as_many_glows_as_a_theme_gives():
    count = themes.GLOW_COUNT
    assert len(wallpaper._GLOWS) == count
    assert len(wallpaper._GLOW_ALPHA_DARK) == len(wallpaper._GLOW_ALPHA_LIGHT) == count


def test_each_theme_size_and_renderer_version_has_its_own_file(tmp_path, monkeypatch):
    dark = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)
    light = wallpaper.wallpaper_path(NORD_LIGHT, 480, 270, directory=tmp_path)
    bigger = wallpaper.wallpaper_path(NORD_DARK, 640, 360, directory=tmp_path)
    monkeypatch.setattr(wallpaper, "RENDERER_VERSION", wallpaper.RENDERER_VERSION + 1)
    redrawn = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)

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
    cairocffi.ImageSurface(cairocffi.FORMAT_RGB24, 4, 4).write_to_png(str(image))
    monkeypatch.setattr(wallpaper, "render", _must_not_render)

    path = wallpaper.wallpaper_path(
        Wallpaper(image="~/Pictures/beach.png"), 480, 270, directory=tmp_path
    )

    assert path == image


def test_a_missing_image_is_logged_and_gives_no_wallpaper(tmp_path, caplog_qtile):
    missing = tmp_path / "gone.png"

    path = wallpaper.wallpaper_path(
        Wallpaper(image=str(missing)), 480, 270, directory=tmp_path
    )

    assert path is None
    assert str(missing) in caplog_qtile.text


def test_a_wallpaper_that_cannot_be_written_is_logged_and_leaves_nothing(
    tmp_path, caplog_qtile
):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the directory should be")

    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=blocked / "w")

    assert path is None
    assert "wallpaper" in caplog_qtile.text
    assert sorted(p.name for p in tmp_path.iterdir()) == ["blocked"]


def test_no_home_directory_gives_no_wallpaper(monkeypatch, caplog_qtile):
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)

    def no_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)

    assert wallpaper.wallpaper_path(NORD_DARK, 48, 27) is None
    assert "home directory" in caplog_qtile.text


def test_a_failed_cleanup_still_gives_no_wallpaper(tmp_path, monkeypatch, caplog_qtile):
    def broken(*_args, **_kwargs):
        raise RuntimeError("cairo failed")

    def read_only(_path):
        raise PermissionError("read-only file system")

    monkeypatch.setattr(wallpaper, "render", broken)
    monkeypatch.setattr(wallpaper.os, "unlink", read_only)

    path = wallpaper.wallpaper_path(NORD_DARK, 48, 27, directory=tmp_path)

    assert path is None
    assert "cairo failed" in caplog_qtile.text


def test_a_failed_drawing_leaves_no_temporary_file(tmp_path, monkeypatch, caplog_qtile):
    def broken(*_args, **_kwargs):
        raise RuntimeError("cairo failed")

    monkeypatch.setattr(wallpaper, "render", broken)

    path = wallpaper.wallpaper_path(NORD_DARK, 480, 270, directory=tmp_path)

    assert path is None
    assert "480x270" in caplog_qtile.text
    assert "cairo failed" in caplog_qtile.text
    assert list(tmp_path.iterdir()) == []


def test_an_unreadable_image_is_logged_and_gives_no_wallpaper(tmp_path, caplog_qtile):
    # Qtile would raise while it sets up the screen, and the reload would fail.
    broken = tmp_path / "broken.webp"
    broken.write_text("not an image")

    path = wallpaper.wallpaper_path(
        Wallpaper(image=str(broken)), 480, 270, directory=tmp_path
    )

    assert path is None
    assert any(str(broken) in r.getMessage() for r in caplog_qtile.records)


def test_an_image_is_checked_once_for_all_monitors(tmp_path, monkeypatch):
    image = tmp_path / "beach.png"
    cairocffi.ImageSurface(cairocffi.FORMAT_RGB24, 4, 4).write_to_png(str(image))
    decode = wallpaper.decode_to_image_surface
    decoded = []

    def counted(data):
        decoded.append(data)
        return decode(data)

    monkeypatch.setattr(wallpaper, "decode_to_image_surface", counted)
    for width in (480, 960):
        assert wallpaper.wallpaper_path(Wallpaper(image=str(image)), width, 270)
    assert len(decoded) == 1

    # A new picture under the same name is checked again.
    image.write_text("broken now")
    assert wallpaper.wallpaper_path(Wallpaper(image=str(image)), 480, 270) is None
