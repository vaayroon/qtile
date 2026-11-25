from collections.abc import Callable
from typing import Any

from libqtile import bar
from libqtile.config import Output, Screen
from libqtile.log_utils import logger

from utils.system import MonitorInfo, order_monitors

from .widgets import init_widgets_screen1, init_widgets_screen2, init_widgets_screen3

BAR_SIZE = 20
BAR_OPACITY = 1.0
# Wayland has no root window to paint, so each screen paints its own.
SCREEN_BACKGROUND = "#000000"


def _build_screen(widget_factory: Callable[[], list[Any]]) -> Screen:
    return Screen(
        top=bar.Bar(
            widgets=widget_factory(),
            opacity=BAR_OPACITY,
            size=BAR_SIZE,
        ),
        background=SCREEN_BACKGROUND,
    )


def _format_backend_outputs(outputs: list[Output]) -> str:
    if not outputs:
        return "none"

    parts: list[str] = []
    for index, output in enumerate(outputs):
        port = getattr(output, "port", "unknown")
        make = getattr(output, "make", "unknown")
        model = getattr(output, "model", "unknown")
        serial = getattr(output, "serial", "unknown")
        parts.append(f"#{index}:{port} {make} {model} (serial={serial})")

    return "; ".join(parts)


def _output_ranks(outputs: list[Output]) -> list[int]:
    """Position of each output in the configured monitor order.

    The internal flag does not matter here: the lid only decides which outputs
    ``wlr-randr`` enables, and Qtile only reports enabled ones.
    """
    monitors = [
        MonitorInfo(
            name=getattr(output, "port", None) or f"output-{index}",
            width=0,
            serial=getattr(output, "serial", None) or None,
            is_internal=False,
        )
        for index, output in enumerate(outputs)
    ]
    order = {id(monitor): rank for rank, monitor in enumerate(order_monitors(monitors))}
    return [order[id(monitor)] for monitor in monitors]


def generate_screens_module(outputs: list[Output]) -> list[Screen]:
    """Qtile's ``generate_screens``: one screen per output, in output order.

    Qtile pairs screen ``i`` with output ``i``, so each screen gets the bar of
    its output's rank in ``QTILE_SCREEN_SERIAL_ORDER``/``QTILE_SCREEN_PORT_ORDER``.
    """
    logger.info(
        "Qtile backend outputs (%d): %s",
        len(outputs),
        _format_backend_outputs(outputs),
    )

    widget_factories: list[Callable[[], list[Any]]] = [
        init_widgets_screen1,
        init_widgets_screen2,
        init_widgets_screen3,
    ]
    ranks = _output_ranks(outputs) or [0]
    return [
        _build_screen(widget_factories[min(rank, len(widget_factories) - 1)])
        for rank in ranks
    ]
