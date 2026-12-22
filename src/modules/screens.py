from collections.abc import Callable
from typing import Any

from libqtile import bar
from libqtile.config import Output, Screen
from libqtile.log_utils import logger

from settings import palette
from utils.system import bar_ranks
from utils.themes import active_wallpaper
from utils.wallpaper import wallpaper_path

from .widgets import init_widgets_screen1, init_widgets_screen2, init_widgets_screen3

BAR_SIZE = 32
BAR_OPACITY = 1.0
# 88% opaque: the screen shows a little through the bar.
BAR_BACKGROUND = palette.bg + "E0"
# Wayland has no root window to paint, so each screen paints its own. The
# colour shows where there is no wallpaper, or while it loads.
SCREEN_BACKGROUND = palette.screen_bg
# The theme's wallpaper, drawn for each output's size; None keeps the colour.
WALLPAPER = active_wallpaper()


def _build_screen(widget_factory: Callable[[], list[Any]]) -> Screen:
    return Screen(
        top=bar.Bar(
            widgets=widget_factory(),
            opacity=BAR_OPACITY,
            size=BAR_SIZE,
            background=BAR_BACKGROUND,
            # A 1px line under the bar.
            border_width=[0, 0, 1, 0],
            border_color=palette.line,
        ),
        background=SCREEN_BACKGROUND,
    )


def _set_wallpaper(screen: Screen, output: Output | None) -> None:
    """Give the screen the theme's wallpaper at its output's size.

    Also for a kept screen: Qtile repaints ``screen.wallpaper`` whenever it
    configures the screen, so a resized output gets a wallpaper of its size.
    """
    rect = getattr(output, "rect", None)
    path = None
    if WALLPAPER is not None and rect is not None:
        path = wallpaper_path(WALLPAPER, rect.width, rect.height)
    screen.wallpaper = str(path) if path is not None else None
    screen.wallpaper_mode = "fill"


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
    """Bar rank of each output: the primary monitor first, then the rest in
    the configured left-to-right order.

    The internal flag does not matter here: the lid only decides which outputs
    ``wlr-randr`` enables, and Qtile only reports enabled ones.
    """
    return bar_ranks(
        [_output_key(index, output) for index, output in enumerate(outputs)]
    )


# Screens already handed to Qtile, by output identity: (rank, screen).
_screen_cache: dict[tuple[str, str | None], tuple[int, Screen]] = {}


def _output_key(index: int, output: Output) -> tuple[str, str | None]:
    port = getattr(output, "port", None) or f"output-{index}"
    return port, getattr(output, "serial", None) or None


def generate_screens_module(outputs: list[Output]) -> list[Screen]:
    """Qtile's ``generate_screens``: one screen per output, in output order.

    Qtile pairs screen ``i`` with output ``i``, so each screen gets the bar of
    its output's rank: ``QTILE_PRIMARY_MONITOR`` first, then the order in
    ``QTILE_SCREEN_SERIAL_ORDER``/``QTILE_SCREEN_PORT_ORDER``.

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
    sources: list[Output | None] = list(outputs)
    if not keys:
        keys, ranks, sources = [("output-0", None)], [0], [None]

    screens: list[Screen] = []
    current: dict[tuple[str, str | None], tuple[int, Screen]] = {}
    for key, rank, output in zip(keys, ranks, sources, strict=True):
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
        _set_wallpaper(screen, output)
        current[key] = (rank, screen)
        screens.append(screen)

    _screen_cache.clear()
    _screen_cache.update(current)
    return screens
