"""The cover of a song, from the file its player names."""

import os
from pathlib import Path

import cairocffi
import pytest
from src.widgets import cover
from src.widgets.cover import load_cover, local_path


@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file:///tmp/a.png", "/tmp/a.png"),
        ("file://localhost/tmp/a.png", "/tmp/a.png"),
        ("file:///tmp/My%20Song%23.png", "/tmp/My Song#.png"),
        # Nothing is ever downloaded.
        ("https://example.com/a.png", ""),
        ("file://server/share/a.png", ""),
        ("data:image/png;base64,AAAA", ""),
        ("/tmp/a.png", ""),
        ("file://[bad", ""),
        ("file:///tmp/a%00.png", ""),
        ("", ""),
        (None, ""),
        (7, ""),
    ],
)
def test_only_a_file_of_this_computer_has_a_path(url, path) -> None:
    assert local_path(url) == path


def _png(path: Path, width: int, height: int) -> str:
    """Red, with a green square in the middle."""
    surface = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, width, height)
    ctx = cairocffi.Context(surface)
    ctx.set_source_rgb(1, 0, 0)
    ctx.paint()
    side = min(width, height)
    ctx.set_source_rgb(0, 1, 0)
    ctx.rectangle((width - side) / 2, (height - side) / 2, side, side)
    ctx.fill()
    surface.write_to_png(str(path))
    return str(path)


@pytest.mark.parametrize("size", [(300, 300), (400, 200), (90, 270), (10, 10)])
def test_a_cover_fills_the_square_from_its_middle(tmp_path: Path, size) -> None:
    picture = load_cover(_png(tmp_path / "a.png", *size), 56)

    assert picture is not None
    assert (picture.get_width(), picture.get_height()) == (56, 56)
    data, stride = bytes(picture.get_data()), picture.get_stride()
    for x, y in ((3, 3), (52, 3), (28, 28), (3, 52), (52, 52)):
        blue, green, red, alpha = data[y * stride + x * 4 :][:4]
        assert green > 240 and red < 15 and blue < 15 and alpha == 255


def test_a_missing_or_broken_file_is_no_cover(tmp_path: Path) -> None:
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not a picture")

    assert load_cover(str(broken), 56) is None
    assert load_cover(str(tmp_path / "gone.png"), 56) is None
    assert load_cover(str(tmp_path), 56) is None


def test_a_pipe_is_not_waited_for(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")

    assert load_cover(str(tmp_path / "pipe"), 56) is None


def test_a_huge_file_is_not_read(tmp_path: Path, monkeypatch) -> None:
    path = _png(tmp_path / "a.png", 20, 20)
    monkeypatch.setattr(cover, "_LARGEST", 10)

    assert load_cover(path, 56) is None
