"""Runtime fixes for Qtile 0.37.1 bugs this config runs into.

Each function patches one Qtile class in place. Each one is idempotent:
calling it again leaves the already patched method alone. The replacement
keeps Qtile's own method as ``__wrapped__``.
"""

from typing import Any


def premultiply_tray_pixmaps() -> None:
    """Premultiply the alpha of the pixmaps tray items send (such as zapfast's).

    Qtile 0.37.1 only swaps the bytes of each ARGB pixel to the little-endian
    order Cairo reads, but Cairo's ARGB32 format is premultiplied: a fully
    transparent pixel sent as white (alpha 0, RGB 255) is drawn white, so a
    light icon shows up as a white square.
    """
    from libqtile.widget.helpers.status_notifier.statusnotifier import (
        StatusNotifierItem,
    )

    original = StatusNotifierItem._reorder_bytes
    if getattr(original, "_premultiplied", False):
        return

    def reorder_and_premultiply(self: Any, icon_bytes: bytes) -> bytearray:
        arr: bytearray = original(self, icon_bytes)
        # Little-endian ARGB32: bytes are B, G, R, A.
        for i in range(0, len(arr) - 3, 4):
            alpha = arr[i + 3]
            if alpha == 255:
                continue
            arr[i] = (arr[i] * alpha + 127) // 255
            arr[i + 1] = (arr[i + 1] * alpha + 127) // 255
            arr[i + 2] = (arr[i + 2] * alpha + 127) // 255
        return arr

    reorder_and_premultiply._premultiplied = True  # type: ignore[attr-defined]
    reorder_and_premultiply.__wrapped__ = original  # type: ignore[attr-defined]
    StatusNotifierItem._reorder_bytes = reorder_and_premultiply  # type: ignore[method-assign]
