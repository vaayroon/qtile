"""Runtime fixes for Qtile 0.37.1 bugs this config runs into.

Each function patches one Qtile class in place. Each one is idempotent:
calling it again leaves the already patched method alone. The replacement
keeps Qtile's own method as ``__wrapped__``. ``apply_all`` applies them at
config load and never raises.
"""

import functools
import logging
from typing import Any

logger = logging.getLogger("libqtile")

# Applied in this order by apply_all; looked up by name so each stays patchable.
_PATCHES = ("premultiply_tray_pixmaps", "guard_internal_kill")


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


def guard_internal_kill() -> None:
    """Keep ``Internal.kill`` from dropping another window's ``windows_map`` entry.

    Qtile 0.37.1 reuses window ids (``new_wid`` returns the highest id in use
    plus one) and ``Internal.kill`` deletes ``windows_map[self.wid]`` on every
    call. A second kill of an internal window (such as a tray menu) then
    removes the window that reused its id: that window stays in its group's
    layouts, is never unmanaged when it closes, and the next relayout places
    the dead view, which segfaults the compositor.
    """
    from libqtile.backend.wayland.window import Internal

    original = Internal.kill
    if getattr(original, "_guarded", False):
        return

    # wraps keeps the expose_command mark, so kill stays an IPC command.
    @functools.wraps(original)
    def kill(self: Any) -> None:
        owner = self.qtile.windows_map.get(self.wid)
        original(self)
        if owner is not None and owner is not self:
            # The id was reused by another window: put its entry back.
            self.qtile.windows_map[self.wid] = owner

    kill._guarded = True  # type: ignore[attr-defined]
    Internal.kill = kill  # type: ignore[method-assign]


def apply_all() -> list[str]:
    """Apply every patch; return the names of those that applied.

    A patch that fails (a Qtile upgrade renamed what it patches, say) is
    logged and skipped: under Wayland a config that cannot load leaves no
    session to log in to, which is worse than the bug the patch works around.
    """
    applied = []
    for name in _PATCHES:
        try:
            globals()[name]()
        except Exception:
            logger.exception("qtile_patches: %s failed; Qtile runs without it", name)
        else:
            applied.append(name)
    return applied
