"""Monitor ordering and layout for the Wayland session.

Qtile has no config option to place outputs, so the layout is applied with
``wlr-randr`` (the wlr-output-management protocol). ``wlr-randr`` is a Wayland
client of the compositor itself: it must only run from a task on Qtile's event
loop after startup, never at config import, or both sides wait on each other.
"""

import asyncio
import json
import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_DEFAULT_PORT_PRIORITY = ["DP-0", "HDMI-0", "DP-2"]
_INTERNAL_OUTPUT_PREFIXES = ("eDP", "LVDS", "DSI")
_DEFAULT_WIDTH = 1920
_MAX_LAYOUT_MONITORS = 3

WLR_RANDR = "wlr-randr"
# Seconds before a wlr-randr call is killed: it talks to a live compositor, so
# a hang must never pin the startup task forever.
WLR_RANDR_TIMEOUT = 5.0

type Runner = Callable[[Sequence[str]], Awaitable[tuple[int, str]]]


@dataclass(frozen=True, slots=True)
class MonitorInfo:
    name: str
    width: int
    serial: str | None
    is_internal: bool


def _read_lid_state() -> bool | None:
    lid_dir = Path("/proc/acpi/button/lid")
    if not lid_dir.exists():
        return None

    for state_file in lid_dir.glob("*/state"):
        try:
            state_text = state_file.read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue

        if "closed" in state_text:
            return True
        if "open" in state_text:
            return False

    return None


def _internal_output_overrides() -> set[str]:
    configured = os.environ.get("QTILE_INTERNAL_OUTPUTS", "")
    return {item.strip() for item in configured.split(",") if item.strip()}


def _is_internal_output(name: str, overrides: set[str]) -> bool:
    if name in overrides:
        return True

    return name.startswith(_INTERNAL_OUTPUT_PREFIXES)


def _logical_width(head: dict[str, Any]) -> int:
    """Width in layout coordinates: the preferred mode (what ``--preferred``
    will set), else the current one, divided by the output scale."""
    modes = [mode for mode in head.get("modes") or [] if isinstance(mode, dict)]
    chosen = next((mode for mode in modes if mode.get("preferred")), None)
    if chosen is None:
        chosen = next((mode for mode in modes if mode.get("current")), None)
    try:
        width = int(chosen["width"]) if chosen else _DEFAULT_WIDTH
        scale = float(head.get("scale") or 1.0)
    except TypeError, ValueError, KeyError:
        return _DEFAULT_WIDTH
    if width <= 0 or scale <= 0:
        return _DEFAULT_WIDTH
    return round(width / scale)


def parse_wlr_randr_json(text: str) -> list[MonitorInfo]:
    """Connected outputs from ``wlr-randr --json``, in its order.

    wlr-output-management only lists connected outputs, enabled or not.
    Anything unparsable yields no monitors rather than an exception.
    """
    try:
        heads = json.loads(text)
    except ValueError:
        return []
    if not isinstance(heads, list):
        return []

    overrides = _internal_output_overrides()
    monitors: list[MonitorInfo] = []
    for head in heads:
        if not isinstance(head, dict):
            continue
        name = head.get("name")
        if not isinstance(name, str) or not name:
            continue
        serial = head.get("serial")
        monitors.append(
            MonitorInfo(
                name=name,
                width=_logical_width(head),
                serial=serial if isinstance(serial, str) and serial else None,
                is_internal=_is_internal_output(name, overrides),
            )
        )
    return monitors


def _serial_priority() -> list[str]:
    configured = os.environ.get("QTILE_SCREEN_SERIAL_ORDER", "")
    return [item.strip() for item in configured.split(",") if item.strip()]


def _port_priority() -> list[str]:
    configured = os.environ.get("QTILE_SCREEN_PORT_ORDER", "")
    if configured.strip():
        return [item.strip() for item in configured.split(",") if item.strip()]
    return list(_DEFAULT_PORT_PRIORITY)


def _monitor_sort_key(
    monitor: MonitorInfo,
    serial_index: dict[str, int],
    port_index: dict[str, int],
) -> tuple[int, int, str]:
    serial_rank = serial_index.get(monitor.serial or "", len(serial_index))
    port_rank = port_index.get(monitor.name, len(port_index))
    return (serial_rank, port_rank, monitor.name)


def order_monitors(monitors: list[MonitorInfo]) -> list[MonitorInfo]:
    """Left-to-right order: configured serials, then ports, then name."""
    serial_index = {serial: i for i, serial in enumerate(_serial_priority())}
    port_index = {port: i for i, port in enumerate(_port_priority())}
    return sorted(
        monitors,
        key=lambda monitor: _monitor_sort_key(monitor, serial_index, port_index),
    )


def select_layout_monitors(monitors: list[MonitorInfo]) -> list[MonitorInfo]:
    """Monitors to turn on, ordered; a closed lid drops the internal panel
    when an external monitor is present."""
    if not monitors:
        return []

    candidates = monitors
    external_monitors = [monitor for monitor in monitors if not monitor.is_internal]
    if _read_lid_state() is True and external_monitors:
        candidates = external_monitors

    return order_monitors(candidates)


def build_layout_command(
    monitors: list[MonitorInfo],
    all_connected: list[MonitorInfo] | None = None,
) -> list[str]:
    """``wlr-randr`` argv placing up to three monitors left to right and
    turning every other connected output off. Wayland has no primary output."""
    if not monitors:
        return []

    selected = monitors[:_MAX_LAYOUT_MONITORS]
    selected_names = {monitor.name for monitor in selected}

    command = [WLR_RANDR]
    x_position = 0
    for monitor in selected:
        command.extend(
            [
                "--output",
                monitor.name,
                "--on",
                "--preferred",
                "--pos",
                f"{x_position},0",
            ]
        )
        x_position += monitor.width

    off_pool = all_connected if all_connected is not None else monitors
    for monitor in off_pool:
        if monitor.name not in selected_names:
            command.extend(["--output", monitor.name, "--off"])

    return command


async def run_wlr_randr(argv: Sequence[str]) -> tuple[int, str]:
    """Run one command without blocking the event loop.

    Returns ``(returncode, stdout)``. Raises ``OSError`` when it cannot start
    and ``TimeoutError`` (after killing it) when it outlives the timeout.
    """
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), WLR_RANDR_TIMEOUT)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise
    return proc.returncode or 0, stdout.decode(errors="replace")


async def apply_layout(run: Runner) -> tuple[bool, str]:
    """Query the outputs and apply the ordered, lid-aware layout.

    Returns ``(applied, description)``. Every failure is reported, never
    raised, and leaves the compositor's automatic layout in place.
    """
    try:
        code, stdout = await run([WLR_RANDR, "--json"])
        monitors = parse_wlr_randr_json(stdout) if code == 0 else []
        if not monitors:
            return False, "no-outputs"

        command = build_layout_command(
            select_layout_monitors(monitors), all_connected=monitors
        )
        code, _ = await run(command)
    # TimeoutError subclasses OSError, so it must be caught first.
    except TimeoutError:
        return False, "wlr-randr-timeout"
    except OSError:
        return False, "wlr-randr-not-found"

    if code != 0:
        return False, "layout-command-failed"
    return True, " ".join(command)
