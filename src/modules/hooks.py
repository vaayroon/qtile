import asyncio

from libqtile import hook
from libqtile.log_utils import logger
from libqtile.utils import create_task

from utils.desktop_entries import refresh_desktop_entries
from utils.scratchpads import load_scratchpads
from utils.startup import run_autostart, run_steps
from utils.system import apply_layout, run_wlr_randr


async def _apply_layout() -> None:
    try:
        applied, source = await apply_layout(run_wlr_randr)
    except Exception:
        logger.exception("startup: display layout failed")
        return
    logger.info("Display layout applied=%s source=%s", applied, source)


def schedule_layout() -> asyncio.Task[None] | None:
    """Apply the monitor layout as a task on Qtile's event loop.

    wlr-randr talks to this very compositor, so the hook must return and let
    the loop serve it instead of waiting for it.
    """
    return create_task(_apply_layout())


@hook.subscribe.startup_once
def start_once() -> None:
    # Each step is isolated: one failing never skips the others.
    run_steps(
        [
            ("layout", schedule_layout),
            ("autostart", run_autostart),
        ]
    )


def _refresh_launchers() -> None:
    report = refresh_desktop_entries(load_scratchpads())
    if report is not None and (report.written or report.removed):
        logger.info(
            "Rofi launchers written=%s removed=%s", report.written, report.removed
        )


@hook.subscribe.startup
def on_startup() -> None:
    # `startup` fires on start, restart and every config reload, so an edited
    # registry reaches rofi without rerunning the generator tool.
    run_steps([("rofi launchers", _refresh_launchers)])
