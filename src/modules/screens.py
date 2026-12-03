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


# Screens already handed to Qtile, by output identity: (rank, screen).
_screen_cache: dict[tuple[str, str | None], tuple[int, Screen]] = {}


def _output_key(index: int, output: Output) -> tuple[str, str | None]:
    port = getattr(output, "port", None) or f"output-{index}"
    return port, getattr(output, "serial", None) or None


def generate_screens_module(outputs: list[Output]) -> list[Screen]:
    """Qtile's ``generate_screens``: one screen per output, in output order.

    Qtile pairs screen ``i`` with output ``i``, so each screen gets the bar of
    its output's rank in ``QTILE_SCREEN_SERIAL_ORDER``/``QTILE_SCREEN_PORT_ORDER``.

    Qtile calls this on every screen reconfiguration (twice at startup under
    Wayland) but only finalizes the screens whose output disappeared, because
    ``Screen.__eq__`` compares outputs. A new ``Screen`` for an output Qtile
    already shows would leave the old bar mapped on top of the new one, and
    groups pointing at the dead screen. So an output keeps its ``Screen`` while
    its rank holds; when the rank changes, its old bar is closed here.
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
    keys = [_output_key(index, output) for index, output in enumerate(outputs)]
    ranks = _output_ranks(outputs)
    if not keys:
        keys, ranks = [("output-0", None)], [0]

    screens: list[Screen] = []
    current: dict[tuple[str, str | None], tuple[int, Screen]] = {}
    for key, rank in zip(keys, ranks, strict=True):
        cached = _screen_cache.get(key)
        if cached is not None and cached[0] == rank:
            screen = cached[1]
        else:
            if cached is not None and cached[1].top is not None:
                old_bar = cached[1].top
                if getattr(old_bar, "window", None) is not None:
                    # A widget failing to close must not leave Qtile without
                    # the new screens; the old bar is dropped either way.
                    try:
                        old_bar.finalize()
                    except Exception:
                        logger.exception("Could not close the old bar of %s", key[0])
            factory = widget_factories[min(rank, len(widget_factories) - 1)]
            screen = _build_screen(factory)
        current[key] = (rank, screen)
        screens.append(screen)

    _screen_cache.clear()
    _screen_cache.update(current)
    return screens
