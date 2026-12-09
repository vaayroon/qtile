"""Unit tests for ``src/utils/system.py``.

Nothing here touches the real machine. ``wlr-randr`` is never spawned: the
async layout entry point takes its process runner as a parameter, and the tests
pass fakes that record their argv and return canned results (or raise).
``/proc`` is never read: the module's ``Path`` name is redirected into
``tmp_path`` so the lid-state lookup walks a fake tree. The environment
variables the code reads are cleared by an autouse fixture, because a
developer's shell may export them; each test sets only what it depends on.
Every test therefore passes identically on a CI runner with no compositor and
no ``wlr-randr`` binary.
"""

import asyncio
import json
import time

import pytest
from libqtile.utils import ASYNC_PIDS, reap_zombies
from src.utils import system
from src.utils.system import (
    MonitorInfo,
    _internal_output_overrides,
    _is_internal_output,
    _monitor_sort_key,
    _port_priority,
    _read_lid_state,
    _serial_priority,
    apply_layout,
    build_layout_command,
    order_monitors,
    parse_wlr_randr_json,
    select_layout_monitors,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        "QTILE_INTERNAL_OUTPUTS",
        "QTILE_SCREEN_SERIAL_ORDER",
        "QTILE_SCREEN_PORT_ORDER",
    ):
        monkeypatch.delenv(name, raising=False)


# --- helpers -----------------------------------------------------------------


def _mon(
    name: str,
    *,
    serial: str | None = None,
    width: int = 1920,
    internal: bool = False,
) -> MonitorInfo:
    return MonitorInfo(name=name, width=width, serial=serial, is_internal=internal)


def _names(monitors: list[MonitorInfo]) -> list[str]:
    return [monitor.name for monitor in monitors]


def _mode(width: int, height: int, *, preferred=False, current=False) -> dict:
    return {
        "width": width,
        "height": height,
        "refresh": 60.0,
        "preferred": preferred,
        "current": current,
    }


def _head(
    name: str,
    *,
    serial: str | None = "",
    enabled: bool = True,
    modes: list[dict] | None = None,
    scale: float = 1.0,
    x: int = 0,
) -> dict:
    """One output as ``wlr-randr --json`` 0.4.1 prints it."""
    head = {
        "name": name,
        "description": f"{name} description",
        "make": "make",
        "model": "model",
        "serial": serial,
        "physical_size": {"width": 600, "height": 340},
        "enabled": enabled,
        "modes": modes
        if modes is not None
        else [_mode(1920, 1080, preferred=True, current=enabled)],
    }
    if enabled:
        head.update(
            {
                "position": {"x": x, "y": 0},
                "transform": "normal",
                "scale": scale,
                "adaptive_sync": False,
            }
        )
    return head


def _json(*heads: dict) -> str:
    return json.dumps(list(heads))


# --- _read_lid_state ---------------------------------------------------------


@pytest.fixture
def proc_root(monkeypatch, tmp_path):
    """Redirect ``system.Path`` so absolute paths resolve under ``tmp_path``."""
    monkeypatch.setattr(system, "Path", lambda p: tmp_path / str(p).lstrip("/"))
    return tmp_path


def _write_lid(root, text: str, name: str = "LID0") -> None:
    lid = root / "proc/acpi/button/lid" / name
    lid.mkdir(parents=True)
    (lid / "state").write_text(text, encoding="utf-8")


@pytest.mark.usefixtures("proc_root")
def test_read_lid_state_without_lid_dir_is_none():
    assert _read_lid_state() is None


def test_read_lid_state_closed(proc_root):
    _write_lid(proc_root, "state:      closed\n")

    assert _read_lid_state() is True


def test_read_lid_state_open(proc_root):
    _write_lid(proc_root, "state:      open\n")

    assert _read_lid_state() is False


def test_read_lid_state_garbage_is_none(proc_root):
    _write_lid(proc_root, "no idea\n")

    assert _read_lid_state() is None


def test_read_lid_state_skips_unreadable_state_file(proc_root):
    # A directory named "state" exists but read_text() raises an OSError.
    (proc_root / "proc/acpi/button/lid/LID0/state").mkdir(parents=True)

    assert _read_lid_state() is None


# --- internal output helpers -------------------------------------------------


def test_internal_output_overrides_unset_is_empty():
    assert _internal_output_overrides() == set()


def test_internal_output_overrides_parses_and_strips(monkeypatch):
    monkeypatch.setenv("QTILE_INTERNAL_OUTPUTS", "eDP-1, DP-5,,")

    assert _internal_output_overrides() == {"eDP-1", "DP-5"}


@pytest.mark.parametrize("name", ["eDP-1", "LVDS-1", "DSI-1"])
def test_is_internal_output_matches_builtin_prefixes(name):
    assert _is_internal_output(name, set()) is True


def test_is_internal_output_external_port_is_false():
    assert _is_internal_output("DP-0", set()) is False


def test_is_internal_output_honours_override():
    assert _is_internal_output("DP-5", {"DP-5"}) is True


# --- priorities --------------------------------------------------------------


def test_serial_priority_unset_is_empty():
    assert _serial_priority() == []


def test_serial_priority_parses_and_strips(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "AAA, BBB,,")

    assert _serial_priority() == ["AAA", "BBB"]


def test_port_priority_unset_is_empty():
    # The old default (DP-0,HDMI-0,DP-2) named X11 NVIDIA ports; under Wayland
    # only DP-2 could match, which put it leftmost ahead of DP-1.
    assert _port_priority() == []


def test_port_priority_whitespace_only_is_empty(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_PORT_ORDER", "   ")

    assert _port_priority() == []


def test_port_priority_reads_env(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_PORT_ORDER", "DP-1,HDMI-1")

    assert _port_priority() == ["DP-1", "HDMI-1"]


# --- _monitor_sort_key -------------------------------------------------------


def test_monitor_sort_key_serial_rank_beats_port_rank():
    serial_index = {"S0": 0, "S1": 1}
    port_index = {"DP-0": 0, "DP-2": 1}
    by_port = _mon("DP-0", serial="S1")
    by_serial = _mon("DP-2", serial="S0")

    assert _monitor_sort_key(by_serial, serial_index, port_index) < _monitor_sort_key(
        by_port, serial_index, port_index
    )


def test_monitor_sort_key_unknown_serial_ranks_after_known():
    serial_index = {"S0": 0, "S1": 1}

    unknown = _monitor_sort_key(_mon("DP-0", serial="other"), serial_index, {})
    missing = _monitor_sort_key(_mon("DP-0", serial=None), serial_index, {})

    assert unknown[0] == len(serial_index)
    assert missing[0] == len(serial_index)


def test_monitor_sort_key_unknown_port_ranks_after_known():
    port_index = {"DP-0": 0, "HDMI-0": 1}

    key = _monitor_sort_key(_mon("DP-9"), {}, port_index)

    assert key[1] == len(port_index)


def test_monitor_sort_key_ties_fall_back_to_name():
    first = _monitor_sort_key(_mon("DP-7"), {}, {})
    second = _monitor_sort_key(_mon("DP-8"), {}, {})

    assert first[:2] == second[:2]
    assert first[2] == "DP-7"
    assert first < second


# --- select_layout_monitors --------------------------------------------------


def _lid(monkeypatch, state):
    monkeypatch.setattr(system, "_read_lid_state", lambda: state)


def test_select_layout_monitors_empty_input(monkeypatch):
    _lid(monkeypatch, True)

    assert select_layout_monitors([]) == []


def test_select_layout_monitors_closed_lid_drops_internal_when_external_present(
    monkeypatch,
):
    _lid(monkeypatch, True)
    monitors = [_mon("eDP-1", internal=True), _mon("HDMI-0")]

    assert _names(select_layout_monitors(monitors)) == ["HDMI-0"]


def test_select_layout_monitors_closed_lid_keeps_lone_internal(monkeypatch):
    _lid(monkeypatch, True)
    monitors = [_mon("eDP-1", internal=True)]

    assert _names(select_layout_monitors(monitors)) == ["eDP-1"]


@pytest.mark.parametrize("lid_state", [False, None])
def test_select_layout_monitors_open_or_unknown_lid_keeps_all(monkeypatch, lid_state):
    _lid(monkeypatch, lid_state)
    monitors = [_mon("eDP-1", internal=True), _mon("HDMI-0")]

    assert set(_names(select_layout_monitors(monitors))) == {"eDP-1", "HDMI-0"}


def test_select_layout_monitors_serial_order_beats_port_order(monkeypatch):
    _lid(monkeypatch, None)
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "SER1")
    monitors = [_mon("DP-0"), _mon("DP-2", serial="SER1")]

    assert _names(select_layout_monitors(monitors)) == ["DP-2", "DP-0"]


def test_select_layout_monitors_without_order_is_alphabetical(monkeypatch):
    _lid(monkeypatch, None)
    monitors = [_mon(n) for n in ("DP-5", "DP-2", "HDMI-A-1", "DP-1")]

    assert _names(select_layout_monitors(monitors)) == [
        "DP-1",
        "DP-2",
        "DP-5",
        "HDMI-A-1",
    ]


# --- order_monitors ----------------------------------------------------------


def test_order_monitors_ignores_the_lid(monkeypatch):
    # Bars follow the outputs Qtile reports: the lid only decides which outputs
    # wlr-randr turns on, never which bar an enabled output gets.
    monkeypatch.setattr(system, "_read_lid_state", lambda: True)
    monitors = [_mon("HDMI-0"), _mon("eDP-1", internal=True)]

    assert _names(order_monitors(monitors)) == ["HDMI-0", "eDP-1"]


def test_order_monitors_serial_order_beats_port_order(monkeypatch):
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "SER1")
    monitors = [_mon("DP-0"), _mon("DP-2", serial="SER1")]

    assert _names(order_monitors(monitors)) == ["DP-2", "DP-0"]


# --- parse_wlr_randr_json ----------------------------------------------------


@pytest.mark.parametrize("text", ["", "   ", "not json", "{}", '{"name": "DP-1"}'])
def test_parse_wlr_randr_json_unusable_output_is_empty(text):
    assert parse_wlr_randr_json(text) == []


def test_parse_wlr_randr_json_keeps_every_output_in_order():
    text = _json(_head("DP-1"), _head("HDMI-A-1", enabled=False), _head("eDP-1"))

    assert _names(parse_wlr_randr_json(text)) == ["DP-1", "HDMI-A-1", "eDP-1"]


def test_parse_wlr_randr_json_reads_serial_and_blank_serial_is_none():
    text = _json(_head("DP-1", serial="SN123"), _head("DP-2", serial=""))

    first, second = parse_wlr_randr_json(text)

    assert first.serial == "SN123"
    assert second.serial is None


def test_parse_wlr_randr_json_null_serial_is_none():
    (monitor,) = parse_wlr_randr_json(_json(_head("DP-1", serial=None)))

    assert monitor.serial is None


def test_parse_wlr_randr_json_width_is_the_preferred_mode():
    modes = [
        _mode(1280, 720, current=True),
        _mode(2560, 1440, preferred=True),
    ]

    (monitor,) = parse_wlr_randr_json(_json(_head("DP-1", modes=modes)))

    assert monitor.width == 2560


def test_parse_wlr_randr_json_width_falls_back_to_the_current_mode():
    modes = [_mode(1280, 720), _mode(1600, 900, current=True)]

    (monitor,) = parse_wlr_randr_json(_json(_head("DP-1", modes=modes)))

    assert monitor.width == 1600


def test_parse_wlr_randr_json_width_without_modes_defaults_to_1920():
    (monitor,) = parse_wlr_randr_json(_json(_head("DP-1", modes=[])))

    assert monitor.width == 1920


def test_parse_wlr_randr_json_width_is_divided_by_the_scale():
    modes = [_mode(3840, 2160, preferred=True, current=True)]

    (monitor,) = parse_wlr_randr_json(_json(_head("DP-1", modes=modes, scale=2.0)))

    assert monitor.width == 1920


@pytest.mark.parametrize("transform", ["90", "270", "flipped-90", "flipped-270"])
def test_parse_wlr_randr_json_rotated_width_is_the_mode_height(transform):
    head = _head("DP-1", modes=[_mode(1920, 1080, preferred=True, current=True)])
    head["transform"] = transform

    (monitor,) = parse_wlr_randr_json(_json(head))

    assert monitor.width == 1080


@pytest.mark.parametrize("transform", ["normal", "180", "flipped", "flipped-180"])
def test_parse_wlr_randr_json_unrotated_width_is_the_mode_width(transform):
    head = _head("DP-1", modes=[_mode(1920, 1080, preferred=True, current=True)])
    head["transform"] = transform

    (monitor,) = parse_wlr_randr_json(_json(head))

    assert monitor.width == 1920


def test_parse_wlr_randr_json_marks_internal_outputs(monkeypatch):
    monkeypatch.setenv("QTILE_INTERNAL_OUTPUTS", "DP-5")
    text = _json(_head("eDP-1"), _head("DP-5"), _head("DP-1"))

    flags = [monitor.is_internal for monitor in parse_wlr_randr_json(text)]

    assert flags == [True, True, False]


def test_parse_wlr_randr_json_skips_entries_without_a_name():
    text = json.dumps([{"modes": []}, _head("DP-1"), "junk"])

    assert _names(parse_wlr_randr_json(text)) == ["DP-1"]


# --- build_layout_command ----------------------------------------------------


def test_build_layout_command_empty():
    assert build_layout_command([]) == []


def test_build_layout_command_single_monitor():
    assert build_layout_command([_mon("DP-1")]) == [
        "wlr-randr",
        "--output",
        "DP-1",
        "--on",
        "--preferred",
        "--pos",
        "0,0",
    ]


def test_build_layout_command_positions_follow_widths():
    monitors = [
        _mon("DP-1", width=1920),
        _mon("HDMI-A-1", width=2560),
        _mon("DP-2", width=1280),
    ]

    command = build_layout_command(monitors)

    positions = [command[i + 1] for i, arg in enumerate(command) if arg == "--pos"]
    assert positions == ["0,0", "1920,0", "4480,0"]


def test_build_layout_command_has_no_primary_flag():
    command = build_layout_command([_mon("DP-1"), _mon("HDMI-A-1")])

    assert "--primary" not in command


def test_build_layout_command_fourth_monitor_is_turned_off():
    monitors = [_mon("DP-1"), _mon("DP-2"), _mon("DP-3"), _mon("DP-4")]

    command = build_layout_command(monitors)

    assert command[-3:] == ["--output", "DP-4", "--off"]
    assert command.count("--off") == 1
    assert command.count("--on") == 3


def test_build_layout_command_turns_off_unselected_connected_monitor():
    selected = [_mon("DP-1")]
    extra = _mon("eDP-1", internal=True)

    command = build_layout_command(selected, all_connected=[*selected, extra])

    assert command[-3:] == ["--output", "eDP-1", "--off"]


# --- apply_layout ------------------------------------------------------------


def _runner(results, calls):
    """Fake async runner: pops ``(returncode, stdout, stderr)`` results in order."""
    pending = list(results)

    async def run(argv):
        calls.append(list(argv))
        result = pending.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    return run


def test_apply_layout_queries_then_applies_the_layout(monkeypatch):
    monkeypatch.setattr(system, "_read_lid_state", lambda: None)
    calls = []
    query = (0, _json(_head("DP-1"), _head("HDMI-A-1")), "")
    run = _runner([query, (0, "", "")], calls)

    ok, description = asyncio.run(apply_layout(run))

    expected = build_layout_command(
        order_monitors([_mon("DP-1"), _mon("HDMI-A-1")]),
        all_connected=[_mon("DP-1"), _mon("HDMI-A-1")],
    )
    assert calls == [["wlr-randr", "--json"], expected]
    assert (ok, description) == (True, " ".join(expected))


def test_apply_layout_closed_lid_turns_the_internal_panel_off(monkeypatch):
    monkeypatch.setattr(system, "_read_lid_state", lambda: True)
    calls = []
    query = (0, _json(_head("eDP-1"), _head("DP-1")), "")
    run = _runner([query, (0, "", "")], calls)

    asyncio.run(apply_layout(run))

    assert calls[1][-3:] == ["--output", "eDP-1", "--off"]


def test_apply_layout_leaves_outputs_already_in_place(monkeypatch):
    # The layout runs again on every screen change, and applying it is itself
    # a screen change: a layout already in place must not be applied again.
    monkeypatch.setattr(system, "_read_lid_state", lambda: None)
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "0x2,0x1")
    calls = []
    query = (
        0,
        _json(_head("DP-1", serial="0x1", x=1920), _head("DP-2", serial="0x2")),
        "",
    )
    run = _runner([query], calls)

    assert asyncio.run(apply_layout(run)) == (True, "already-in-place")
    assert calls == [["wlr-randr", "--json"]]


def test_apply_layout_moves_a_replugged_output_back_into_order(monkeypatch):
    # Measured live: unplugging DP-2 and plugging it back makes wlroots place
    # it at x=3840, right of DP-1, against the configured order.
    monkeypatch.setattr(system, "_read_lid_state", lambda: None)
    monkeypatch.setenv("QTILE_SCREEN_SERIAL_ORDER", "0x2,0x1")
    calls = []
    query = (
        0,
        _json(
            _head("DP-1", serial="0x1", x=1920),
            _head("DP-2", serial="0x2", x=3840),
        ),
        "",
    )
    run = _runner([query, (0, "", "")], calls)

    ok, _ = asyncio.run(apply_layout(run))

    assert ok
    assert calls[1] == [
        "wlr-randr",
        *["--output", "DP-2", "--on", "--preferred", "--pos", "0,0"],
        *["--output", "DP-1", "--on", "--preferred", "--pos", "1920,0"],
    ]


def test_apply_layout_turns_off_an_output_that_should_be_off(monkeypatch):
    # In place except for the internal panel, still on with the lid closed.
    monkeypatch.setattr(system, "_read_lid_state", lambda: True)
    calls = []
    query = (0, _json(_head("DP-1"), _head("eDP-1", x=1920)), "")
    run = _runner([query, (0, "", "")], calls)

    asyncio.run(apply_layout(run))

    assert calls[1][-3:] == ["--output", "eDP-1", "--off"]


def test_apply_layout_without_wlr_randr_reports_not_found():
    calls = []
    missing = FileNotFoundError(2, "No such file or directory", "wlr-randr")
    run = _runner([missing], calls)

    assert asyncio.run(apply_layout(run)) == (False, "wlr-randr-not-found")
    assert len(calls) == 1


@pytest.mark.parametrize("stdout", ["[]", "garbage"])
def test_apply_layout_without_outputs_changes_nothing(stdout):
    calls = []
    run = _runner([(0, stdout, "")], calls)

    assert asyncio.run(apply_layout(run)) == (False, "no-outputs")
    assert calls == [["wlr-randr", "--json"]]


def test_apply_layout_reports_why_the_query_failed():
    # A compositor without wlr-output-management, or no WAYLAND_DISPLAY, must
    # not look like "no monitors" in the log.
    calls = []
    error = "compositor doesn't support wlr-output-management-unstable-v1\n"
    run = _runner([(1, "", error)], calls)

    assert asyncio.run(apply_layout(run)) == (
        False,
        "query-failed (exit 1): compositor doesn't support "
        "wlr-output-management-unstable-v1",
    )
    assert calls == [["wlr-randr", "--json"]]


def test_apply_layout_reports_why_the_layout_command_failed(monkeypatch):
    monkeypatch.setattr(system, "_read_lid_state", lambda: None)
    calls = []
    run = _runner(
        [(0, _json(_head("DP-1", x=1920)), ""), (1, "", "  unknown output DP-9\n")],
        calls,
    )

    assert asyncio.run(apply_layout(run)) == (
        False,
        "layout-command-failed (exit 1): unknown output DP-9",
    )
    assert len(calls) == 2


def test_apply_layout_failure_without_stderr_still_has_the_exit_code(monkeypatch):
    monkeypatch.setattr(system, "_read_lid_state", lambda: None)
    run = _runner([(0, _json(_head("DP-1", x=1920)), ""), (2, "", "")], [])

    assert asyncio.run(apply_layout(run)) == (
        False,
        "layout-command-failed (exit 2)",
    )


def test_apply_layout_timeout_is_reported():
    calls = []
    run = _runner([TimeoutError()], calls)

    assert asyncio.run(apply_layout(run)) == (False, "wlr-randr-timeout")


def test_outputs_from_left_sorts_the_enabled_outputs_by_position():
    calls = []
    query = (
        0,
        _json(
            _head("DP-1", x=1920),
            _head("eDP-1", enabled=False),
            _head("DP-2", x=0),
        ),
        "",
    )

    ports = asyncio.run(system.outputs_from_left(_runner([query], calls)))

    assert ports == ["DP-2", "DP-1"]
    assert calls == [["wlr-randr", "--json"]]


@pytest.mark.parametrize(
    "result",
    [(1, "", "boom"), (0, "not json", ""), FileNotFoundError(), TimeoutError()],
)
def test_outputs_from_left_is_empty_when_the_query_fails(result):
    assert asyncio.run(system.outputs_from_left(_runner([result], []))) == []


def test_run_wlr_randr_returns_code_stdout_and_stderr(tmp_path):
    script = tmp_path / "fake"
    script.write_text(
        "#!/bin/sh\necho out-$1\necho err-$1 >&2\nexit 3\n", encoding="utf-8"
    )
    script.chmod(0o755)

    assert asyncio.run(system.run_wlr_randr([str(script), "x"])) == (
        3,
        "out-x\n",
        "err-x\n",
    )


def test_run_wlr_randr_keeps_its_exit_code_under_qtiles_zombie_reaper(tmp_path):
    # Qtile's Wayland backend reaps every exited child on SIGCHLD, except the
    # PIDs in ASYNC_PIDS. At login another child's SIGCHLD can run the reaper
    # after wlr-randr exits but before asyncio collects it: the status is lost
    # and asyncio reports 255, so the startup layout was never applied.
    started = tmp_path / "started"
    script = tmp_path / "fake"
    script.write_text(
        f"#!/bin/sh\ntouch {started}\nsleep 0.1\nexit 3\n", encoding="utf-8"
    )
    script.chmod(0o755)

    async def run_with_reaper_first() -> int:
        task = asyncio.create_task(system.run_wlr_randr([str(script)]))
        while not started.exists():
            await asyncio.sleep(0.01)
        # Block the loop so the child exits before asyncio can collect it,
        # then let Qtile's reaper run first, as it does for another child.
        time.sleep(0.3)
        reap_zombies()
        return (await task)[0]

    assert asyncio.run(run_with_reaper_first()) == 3
    assert not ASYNC_PIDS


def test_run_wlr_randr_cannot_exit_before_its_pid_is_registered(tmp_path, monkeypatch):
    # Measured at login: wlr-randr --json finished while asyncio was still
    # setting up the process, before its PID reached ASYNC_PIDS, so its own
    # SIGCHLD let Qtile's reaper take the status (exit 255 again).
    script = tmp_path / "fake"
    script.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    script.chmod(0o755)
    spawn = asyncio.create_subprocess_exec

    async def spawn_then_reap(*args, **kwargs):
        proc = await spawn(*args, **kwargs)
        # The slowest setup: the child had time to exit, and the reaper ran.
        time.sleep(0.3)
        reap_zombies()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn_then_reap)

    assert asyncio.run(system.run_wlr_randr([str(script)]))[0] == 3
    assert not ASYNC_PIDS


def test_run_wlr_randr_without_the_program_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        asyncio.run(system.run_wlr_randr([str(tmp_path / "missing")]))


def test_run_wlr_randr_kills_a_hung_process(tmp_path, monkeypatch):
    script = tmp_path / "hang"
    script.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(system, "WLR_RANDR_TIMEOUT", 0.2)

    with pytest.raises(TimeoutError):
        asyncio.run(system.run_wlr_randr([str(script)]))
