"""Keyboard focus by monitor position and to the primary monitor.

Qtile numbers screens in output detection order, which need not match where
the monitors sit, so ``lazy.to_screen(n)`` can land on the wrong one.
"""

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
