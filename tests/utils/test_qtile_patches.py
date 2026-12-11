"""Unit tests for ``src/utils/qtile_patches.py``.

Each test starts from Qtile's own method (the patches replace class
attributes, and loading ``widgets.py`` elsewhere in the suite applies them) and
``monkeypatch`` puts back whatever was there before, so no test leaks a patch.
"""

import pytest

pytest.importorskip("libqtile.widget.helpers.status_notifier.statusnotifier")

from libqtile.widget.helpers.status_notifier.statusnotifier import (  # noqa: E402
    StatusNotifierItem,
)
from src.utils import qtile_patches  # noqa: E402


def _unpatched(cls, name):
    method = getattr(cls, name)
    return getattr(method, "__wrapped__", method)


# --- tray pixmaps ------------------------------------------------------------


@pytest.fixture
def tray_item(monkeypatch):
    """An item whose class has Qtile's own ``_reorder_bytes`` again."""
    monkeypatch.setattr(
        StatusNotifierItem,
        "_reorder_bytes",
        _unpatched(StatusNotifierItem, "_reorder_bytes"),
    )
    return object.__new__(StatusNotifierItem)


def _pixels(*argb):
    """SNI pixmap bytes: each pixel is A, R, G, B in network byte order."""
    return bytes(channel for pixel in argb for channel in pixel)


def test_transparent_white_pixel_is_drawn_transparent(tray_item):
    qtile_patches.premultiply_tray_pixmaps()

    # Cairo reads little-endian premultiplied ARGB32: B, G, R, A.
    assert tray_item._reorder_bytes(_pixels((0, 255, 255, 255))) == bytearray(
        [0, 0, 0, 0]
    )


def test_partially_transparent_pixel_is_scaled_by_its_alpha(tray_item):
    qtile_patches.premultiply_tray_pixmaps()

    assert tray_item._reorder_bytes(_pixels((128, 255, 100, 2))) == bytearray(
        [1, 50, 128, 128]
    )


def test_opaque_pixels_keep_their_colour(tray_item):
    qtile_patches.premultiply_tray_pixmaps()

    data = _pixels((255, 10, 20, 30), (255, 255, 255, 255))

    assert tray_item._reorder_bytes(data) == bytearray(
        [30, 20, 10, 255, 255, 255, 255, 255]
    )


def test_premultiplying_twice_patches_once(tray_item):
    qtile_patches.premultiply_tray_pixmaps()
    patched = StatusNotifierItem._reorder_bytes

    qtile_patches.premultiply_tray_pixmaps()

    assert StatusNotifierItem._reorder_bytes is patched
    # Applied once: a half-transparent channel is halved, not quartered.
    assert tray_item._reorder_bytes(_pixels((128, 0, 0, 255)))[0] == 128
