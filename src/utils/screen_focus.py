"""Keyboard focus and login workspaces by monitor position.

Qtile numbers screens in output detection order, which need not match where
the monitors sit, so ``lazy.to_screen(n)`` can land on the wrong one.
"""

import os
import shutil
from collections.abc import Sequence
from typing import Any

from .system import bar_ranks


def focus_screen_from_left(qtile: Any, n: int) -> None:
    """Focus the ``n``-th monitor counting from the left (0-based)."""
    order = sorted(
        range(len(qtile.screens)),
        key=lambda index: (qtile.screens[index].x, qtile.screens[index].y),
    )
    if n < len(order):
        qtile.focus_screen(order[n])


def focus_primary_screen(qtile: Any) -> None:
    """Focus the screen that carries the main bar (see ``bar_ranks``)."""
    outputs = [
        (screen.output.port or f"output-{index}", screen.output.serial or None)
        for index, screen in enumerate(qtile.screens)
    ]
    if outputs:
        qtile.focus_screen(bar_ranks(outputs).index(0))


def startup_group_order(spec: str, count: int) -> list[int]:
    """Workspace indexes (0-based) to show from left to right.

    ``spec`` lists 1-based workspace numbers, such as ``"2,1"``; the
    workspaces it leaves out follow in their usual order. Unknown,
    out-of-range and repeated numbers are skipped.
    """
    order: list[int] = []
    for item in spec.split(","):
        try:
            index = int(item) - 1
        except ValueError:
            continue
        if 0 <= index < count and index not in order:
            order.append(index)
    order.extend(index for index in range(count) if index not in order)
    return order


def show_groups_from_left(qtile: Any, ports_from_left: Sequence[str]) -> None:
    """Show the workspaces on the monitors from left to right: 1, 2, 3...
    unless ``QTILE_SCREEN_GROUPS`` lists other numbers.

    Qtile hands workspaces out by screen number, in detection order, before
    the layout moves the monitors.
    """
    # libqtile.scratchpad only imports cleanly once Qtile's manager is loaded,
    # which is always the case when Qtile runs this.
    from libqtile.scratchpad import ScratchPad

    workspaces = [g for g in qtile.groups if not isinstance(g, ScratchPad)]
    order = startup_group_order(
        os.environ.get("QTILE_SCREEN_GROUPS", ""), len(workspaces)
    )
    screen_of = {screen.output.port: i for i, screen in enumerate(qtile.screens)}
    screens = [screen_of[port] for port in ports_from_left if port in screen_of]
    for screen_index, group_index in zip(screens, order, strict=False):
        workspaces[group_index].toscreen(screen_index)


ZOOM_PROGRAM = "wooz"
# The app_id wooz gives its window (main.c: xdg_toplevel_set_app_id).
ZOOM_APP_ID = "dev.negrel.wooz"


def zoom_under_pointer(qtile: Any) -> None:
    """Zoom into the monitor under the mouse pointer with wooz.

    wooz opens one fullscreen window per output unless told which one, and a
    Wayland client cannot see where the pointer is, so Qtile picks the output.
    The closest screen, not ``find_screen``: on the edge between two monitors
    the point is in both and ``find_screen`` returns None. A zoom already open
    is closed instead (closing its window makes wooz exit, like Esc), so the
    key toggles rather than stacking zooms.
    """
    open_zooms = [
        window
        for window in list(qtile.windows_map.values())
        if hasattr(window, "get_wm_class")
        and ZOOM_APP_ID in (window.get_wm_class() or [])
    ]
    if open_zooms:
        for window in open_zooms:
            window.kill()
        return
    if shutil.which(ZOOM_PROGRAM) is None:
        qtile.spawn(
            [
                "notify-send",
                "Zoom",
                "wooz is not installed: see docs/setup/ubuntu.md, Screen zoom.",
            ]
        )
        return
    x, y = qtile.core.get_mouse_position()
    screen = qtile.find_closest_screen(x, y)
    qtile.spawn([ZOOM_PROGRAM, "--output", screen.output.port])
