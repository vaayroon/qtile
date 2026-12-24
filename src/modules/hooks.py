import asyncio
from typing import Any

from libqtile import hook, qtile
from libqtile.log_utils import logger
from libqtile.utils import create_task

from utils.desktop_entries import refresh_desktop_entries
from utils.qtile_patches import PROMPT_APP_ID
from utils.scratchpads import load_scratchpads
from utils.screen_focus import focus_primary_screen, show_groups_from_left
from utils.startup import run_autostart, run_steps
from utils.system import apply_layout, outputs_from_left, run_wlr_randr
from utils.window_match import rusty_files_extra, rusty_files_main


async def _apply_layout() -> None:
    try:
        applied, source = await apply_layout(run_wlr_randr)
    except Exception:
        logger.exception("startup: display layout failed")
        return
    logger.info("Display layout applied=%s source=%s", applied, source)


# The running layout task, and whether a screen change arrived during it.
_layout_task: asyncio.Task[None] | None = None
_layout_again = False


async def _layout_until_settled() -> None:
    global _layout_again
    await _apply_layout()
    while _layout_again:
        _layout_again = False
        await _apply_layout()


def schedule_layout() -> asyncio.Task[None] | None:
    """Apply the monitor layout as a task on Qtile's event loop.

    wlr-randr talks to this very compositor, so the hook must return and let
    the loop serve it instead of waiting for it. A call while a run is in
    progress never starts a second one: the run repeats once it ends, so it
    sees the latest outputs.
    """
    global _layout_task, _layout_again
    if _layout_task is not None and not _layout_task.done():
        _layout_again = True
        return _layout_task
    _layout_task = create_task(_layout_until_settled())
    return _layout_task


async def _startup_screens() -> None:
    layout = schedule_layout()
    if layout is not None:
        await layout
    ports = await outputs_from_left(run_wlr_randr)
    run_steps([("workspaces", lambda: show_groups_from_left(qtile, ports))])


def schedule_startup_screens() -> asyncio.Task[None] | None:
    """Place the monitors, then show the workspaces from left to right."""
    return create_task(_startup_screens())


def focus_primary() -> None:
    """Start the keyboard on the monitor with the main bar."""
    focus_primary_screen(qtile)


@hook.subscribe.startup_once
def start_once() -> None:
    # Each step is isolated: one failing never skips the others.
    run_steps(
        [
            ("layout", schedule_startup_screens),
            ("focus primary", focus_primary),
            ("autostart", run_autostart),
        ]
    )


@hook.subscribe.screen_change
def on_screen_change(_event: object) -> None:
    # wlroots places an output plugged in later to the right of the others;
    # the layout puts it back in the configured order. Applying the layout is
    # itself a screen change, so apply_layout leaves a layout in place alone.
    run_steps([("layout", schedule_layout)])


def _refresh_launchers() -> None:
    report = refresh_desktop_entries(load_scratchpads())
    if report is not None and (report.written or report.removed):
        logger.info(
            "Rofi launchers written=%s removed=%s", report.written, report.removed
        )


@hook.subscribe.client_focus_by_click
def raise_clicked_float(client: Any) -> None:
    # bring_front_click = "floating_only" would do this with bring_to_front,
    # which under Wayland pins the window above every other float. move_to_top
    # keeps all floats in one layer, ordered by the last raise (click or key).
    if getattr(client, "floating", False):
        client.move_to_top()


@hook.subscribe.client_focus
def raise_password_prompt(client: Any) -> None:
    # Qtile shows a scratchpad in a layer above every other float, so the GPG
    # prompt would open under it. bring_to_front puts it in that same layer.
    if PROMPT_APP_ID in (client.get_wm_class() or []):
        client.bring_to_front()


@hook.subscribe.client_focus
def raise_rusty_files_extra(client: Any) -> None:
    # Its preview, opened from the scratchpad, would also open under it.
    if rusty_files_extra(client):
        client.bring_to_front()


@hook.subscribe.group_window_remove
def return_to_rusty_files(group: Any, window: Any) -> None:
    # Qtile would focus the next float, whichever it is, and that hides the
    # scratchpad. This runs before it removes the window and chooses.
    if window is not group.current_window or not rusty_files_extra(window):
        return
    for previous in reversed(group.focus_history):
        if rusty_files_main(previous):
            group.focus(previous, warp=False)
            return


@hook.subscribe.startup
def on_startup() -> None:
    # `startup` fires on start, restart and every config reload, so an edited
    # registry reaches rofi without rerunning the generator tool.
    run_steps([("rofi launchers", _refresh_launchers)])
