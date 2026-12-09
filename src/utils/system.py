"""Monitor ordering and layout for the Wayland session.

Qtile has no config option to place outputs, so the layout is applied with
``wlr-randr`` (the wlr-output-management protocol). ``wlr-randr`` is a Wayland
client of the compositor itself: it must only run from a task on Qtile's event
loop after startup, never at config import, or both sides wait on each other.
"""

import asyncio
import json
import os
import shutil
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from libqtile.utils import ASYNC_PIDS

_INTERNAL_OUTPUT_PREFIXES = ("eDP", "LVDS", "DSI")
_DEFAULT_WIDTH = 1920
_MAX_LAYOUT_MONITORS = 3
# wlr-randr transforms that swap width and height.
_ROTATED_TRANSFORMS = frozenset({"90", "270", "flipped-90", "flipped-270"})

WLR_RANDR = "wlr-randr"
# Seconds before a wlr-randr call is killed: it talks to a live compositor, so
# a hang must never pin the startup task forever.
WLR_RANDR_TIMEOUT = 5.0
# sh blocks on stdin until it closes, then execs the command it is given.
_GATE = ("/bin/sh", "-c", 'read -r _; exec "$@"', "sh")

type Runner = Callable[[Sequence[str]], Awaitable[tuple[int, str, str]]]


@dataclass(frozen=True, slots=True)
class MonitorInfo:
    name: str
    width: int
    serial: str | None
    is_internal: bool
    # Where the output is now; ``wlr-randr`` reports no position when off.
    enabled: bool = True
    x: int = 0
    y: int = 0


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
    will set), else the current one, divided by the output scale. A rotated
    output is as wide as its mode is tall."""
    modes = [mode for mode in head.get("modes") or [] if isinstance(mode, dict)]
    chosen = next((mode for mode in modes if mode.get("preferred")), None)
    if chosen is None:
        chosen = next((mode for mode in modes if mode.get("current")), None)
    side = "height" if head.get("transform") in _ROTATED_TRANSFORMS else "width"
    try:
        width = int(chosen[side]) if chosen else _DEFAULT_WIDTH
        scale = float(head.get("scale") or 1.0)
    except TypeError, ValueError, KeyError:
        return _DEFAULT_WIDTH
    if width <= 0 or scale <= 0:
        return _DEFAULT_WIDTH
    return round(width / scale)


def _position(head: dict[str, Any]) -> tuple[int, int]:
    position = head.get("position")
    if not isinstance(position, dict):
        return 0, 0
    x, y = position.get("x"), position.get("y")
    return (x if isinstance(x, int) else 0, y if isinstance(y, int) else 0)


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
        x, y = _position(head)
        monitors.append(
            MonitorInfo(
                name=name,
                width=_logical_width(head),
                serial=serial if isinstance(serial, str) and serial else None,
                is_internal=_is_internal_output(name, overrides),
                enabled=head.get("enabled") is not False,
                x=x,
                y=y,
            )
        )
    return monitors


def _serial_priority() -> list[str]:
    configured = os.environ.get("QTILE_SCREEN_SERIAL_ORDER", "")
    return [item.strip() for item in configured.split(",") if item.strip()]


def _port_priority() -> list[str]:
    configured = os.environ.get("QTILE_SCREEN_PORT_ORDER", "")
    return [item.strip() for item in configured.split(",") if item.strip()]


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


def _primary_monitor() -> str:
    return os.environ.get("QTILE_PRIMARY_MONITOR", "").strip()


def bar_ranks(outputs: Sequence[tuple[str, str | None]]) -> list[int]:
    """Bar rank of each ``(port, serial)`` output: 0 carries the main bar.

    Ranks follow the left-to-right order, except that the output named by
    ``QTILE_PRIMARY_MONITOR`` (serial or port) moves to rank 0. Wayland has no
    primary output; this is only which screen gets the tray and the focus.
    """
    monitors = [
        MonitorInfo(name=port, width=0, serial=serial, is_internal=False)
        for port, serial in outputs
    ]
    ordered = order_monitors(monitors)
    primary = _primary_monitor()
    if primary:
        match = next(
            (m for m in ordered if primary in (m.serial, m.name)),
            None,
        )
        if match is not None:
            ordered.remove(match)
            ordered.insert(0, match)
    rank = {id(monitor): index for index, monitor in enumerate(ordered)}
    return [rank[id(monitor)] for monitor in monitors]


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


def _target_positions(monitors: list[MonitorInfo]) -> dict[str, int]:
    """Output name -> x for the monitors the layout turns on, left to right."""
    positions: dict[str, int] = {}
    x_position = 0
    for monitor in monitors[:_MAX_LAYOUT_MONITORS]:
        positions[monitor.name] = x_position
        x_position += monitor.width
    return positions


def layout_in_place(
    monitors: list[MonitorInfo], all_connected: list[MonitorInfo]
) -> bool:
    """Whether every connected output already sits where the layout puts it:
    selected ones on at their x (y 0), every other one off."""
    targets = _target_positions(monitors)
    for monitor in all_connected:
        if monitor.name not in targets:
            if monitor.enabled:
                return False
        elif not monitor.enabled or (monitor.x, monitor.y) != (
            targets[monitor.name],
            0,
        ):
            return False
    return True


def build_layout_command(
    monitors: list[MonitorInfo],
    all_connected: list[MonitorInfo] | None = None,
) -> list[str]:
    """``wlr-randr`` argv placing up to three monitors left to right and
    turning every other connected output off. Wayland has no primary output."""
    if not monitors:
        return []

    targets = _target_positions(monitors)

    command = [WLR_RANDR]
    for name, x_position in targets.items():
        command.extend(
            ["--output", name, "--on", "--preferred", "--pos", f"{x_position},0"]
        )

    off_pool = all_connected if all_connected is not None else monitors
    for monitor in off_pool:
        if monitor.name not in targets:
            command.extend(["--output", monitor.name, "--off"])

    return command


async def run_wlr_randr(argv: Sequence[str]) -> tuple[int, str, str]:
    """Run one command without blocking the event loop.

    Returns ``(returncode, stdout, stderr)``. Raises ``OSError`` when it cannot
    start and ``TimeoutError`` (after killing it) when it outlives the timeout.
    """
    program = shutil.which(argv[0])
    if program is None:
        raise FileNotFoundError(argv[0])
    # Qtile's Wayland backend reaps every exited child on SIGCHLD except the
    # PIDs in ASYNC_PIDS; a reaped child's status is lost and asyncio reports
    # 255. wlr-randr can finish before create_subprocess_exec returns, so it
    # starts behind a gate: sh waits for stdin to close, which happens only
    # once the PID is registered, then execs the program under the same PID.
    proc = await asyncio.create_subprocess_exec(
        *_GATE,
        program,
        *argv[1:],
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    ASYNC_PIDS.add(proc.pid)
    try:
        # communicate() closes stdin, which opens the gate.
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(b""), WLR_RANDR_TIMEOUT
        )
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise
    finally:
        ASYNC_PIDS.discard(proc.pid)
    return (
        proc.returncode or 0,
        stdout.decode(errors="replace"),
        stderr.decode(errors="replace"),
    )


async def outputs_from_left(run: Runner) -> list[str]:
    """Names of the enabled outputs as they sit now, left to right.

    Qtile updates its screen positions only after a debounced screen change,
    so right after ``wlr-randr`` moves outputs this is the reliable source.
    Any failure yields an empty list.
    """
    try:
        code, stdout, _ = await run([WLR_RANDR, "--json"])
    except OSError:  # TimeoutError included
        return []
    if code != 0:
        return []
    enabled = [m for m in parse_wlr_randr_json(stdout) if m.enabled]
    return [m.name for m in sorted(enabled, key=lambda m: (m.x, m.y))]


def _failure(reason: str, code: int, stderr: str) -> str:
    """``reason (exit N): stderr`` so the startup log says why it failed."""
    detail = stderr.strip()
    return f"{reason} (exit {code}): {detail}" if detail else f"{reason} (exit {code})"


async def apply_layout(run: Runner) -> tuple[bool, str]:
    """Query the outputs and apply the ordered, lid-aware layout.

    Returns ``(applied, description)``. Every failure is reported, never
    raised, and leaves the compositor's automatic layout in place.
    """
    try:
        code, stdout, stderr = await run([WLR_RANDR, "--json"])
        if code != 0:
            return False, _failure("query-failed", code, stderr)
        monitors = parse_wlr_randr_json(stdout)
        if not monitors:
            return False, "no-outputs"

        selected = select_layout_monitors(monitors)
        if layout_in_place(selected, monitors):
            return True, "already-in-place"
        command = build_layout_command(selected, all_connected=monitors)
        code, _, stderr = await run(command)
    # TimeoutError subclasses OSError, so it must be caught first.
    except TimeoutError:
        return False, "wlr-randr-timeout"
    except OSError:
        return False, "wlr-randr-not-found"

    if code != 0:
        return False, _failure("layout-command-failed", code, stderr)
    return True, " ".join(command)
