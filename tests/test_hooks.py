"""Tests for the startup hook glue in ``src/modules/hooks.py``.

The AST tests need nothing from Qtile. The glue tests load the REAL module from
disk (bypassing ``modules/__init__``), which needs ``libqtile``, and unsubscribe
the hook again afterwards so the global hook registry stays clean.
"""

import ast
import asyncio
import importlib.util
import logging
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
GLUE_FILES = [
    SRC / "modules" / "hooks.py",
    SRC / "modules" / "__init__.py",
    SRC / "config.py",
]


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _import_roots(tree: ast.Module) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


@pytest.mark.parametrize("path", GLUE_FILES, ids=lambda p: p.name)
def test_init_hooks_is_gone(path: Path) -> None:
    assert "init_hooks" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", GLUE_FILES, ids=lambda p: p.name)
def test_config_load_path_never_imports_subprocess(path: Path) -> None:
    assert "subprocess" not in _import_roots(_tree(path))


def test_modules_package_imports_hooks_module() -> None:
    """Without this import the ``startup_once`` hook would never be subscribed."""
    imports = [
        node
        for node in _tree(SRC / "modules" / "__init__.py").body
        if isinstance(node, ast.ImportFrom)
        and node.level == 1
        and node.module is None
        and any(alias.name == "hooks" for alias in node.names)
    ]
    assert len(imports) == 1


# --- glue, loaded from disk --------------------------------------------------


@pytest.fixture
def subprocess_calls(monkeypatch) -> list[list[str]]:
    """Records (and refuses) any process started while the glue is loaded.

    ``run``, ``call`` and ``check_*`` all go through ``Popen``.
    """
    calls: list[list[str]] = []

    class RefusingPopen(subprocess.Popen):  # keeps `Popen[bytes]` annotations valid
        def __init__(self, args, *_args, **_kwargs) -> None:
            calls.append(list(args))
            raise AssertionError(f"no process may start: {args!r}")

    monkeypatch.setattr(subprocess, "Popen", RefusingPopen)
    return calls


@pytest.fixture
def hooks_module(monkeypatch, request):
    request.getfixturevalue("subprocess_calls")  # refuse processes during load
    hook = pytest.importorskip("libqtile.hook")
    monkeypatch.syspath_prepend(str(SRC))
    spec = importlib.util.spec_from_file_location(
        "_hooks_under_test", SRC / "modules" / "hooks.py"
    )
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    try:
        spec.loader.exec_module(module)
        try:
            yield module
        finally:
            hook.unsubscribe.startup_once(module.start_once)
            hook.unsubscribe.startup(module.on_startup)
            hook.unsubscribe.screen_change(module.on_screen_change)
            hook.unsubscribe.client_focus_by_click(module.raise_clicked_float)
            hook.unsubscribe.client_focus(module.raise_password_prompt)
            hook.unsubscribe.client_focus(module.raise_rusty_files_extra)
            hook.unsubscribe.group_window_remove(module.return_to_rusty_files)
    finally:
        for name in set(sys.modules) - before:
            if name == "utils" or name.startswith("utils."):
                del sys.modules[name]


@pytest.fixture
def steps(hooks_module, monkeypatch) -> list[str]:
    """Replaces the startup steps with recorders; returns the call log."""
    ran: list[str] = []

    def layout() -> None:
        ran.append("layout")

    def autostart() -> bool:
        ran.append("autostart")
        return True

    def focus() -> None:
        ran.append("focus")

    monkeypatch.setattr(hooks_module, "schedule_startup_screens", layout)
    monkeypatch.setattr(hooks_module, "run_autostart", autostart)
    monkeypatch.setattr(hooks_module, "focus_primary", focus)
    return ran


def test_loading_the_glue_runs_no_subprocess(hooks_module, subprocess_calls) -> None:
    assert callable(hooks_module.start_once)
    assert subprocess_calls == []


def test_start_once_is_subscribed_to_startup_once(hooks_module) -> None:
    from libqtile import hook

    assert hooks_module.start_once in hook.subscriptions["qtile"]["startup_once"]


def test_start_once_runs_steps_in_order(hooks_module, steps) -> None:
    hooks_module.start_once()
    assert steps == ["layout", "focus", "autostart"]


@pytest.mark.parametrize("failing", ["layout", "focus", "autostart"])
def test_start_once_isolates_a_raising_step(
    hooks_module, steps, monkeypatch, caplog, failing
) -> None:
    attr = {
        "layout": "schedule_startup_screens",
        "focus": "focus_primary",
        "autostart": "run_autostart",
    }[failing]

    def explode():
        steps.append(failing)
        raise RuntimeError(f"{failing} exploded")

    monkeypatch.setattr(hooks_module, attr, explode)
    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        hooks_module.start_once()
    assert steps == ["layout", "focus", "autostart"]
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[0] is RuntimeError


def test_focus_primary_focuses_the_primary_screen_of_qtile(
    hooks_module, monkeypatch
) -> None:
    # At login the keyboard starts on the monitor with the main bar, not on
    # whichever output Qtile detected first.
    seen: list[object] = []
    monkeypatch.setattr(hooks_module, "focus_primary_screen", seen.append)

    hooks_module.focus_primary()

    assert seen == [hooks_module.qtile]


def test_start_once_no_longer_paints_the_x_root_window(hooks_module) -> None:
    assert not hasattr(hooks_module, "set_root_background")


def test_schedule_layout_runs_wlr_randr_in_the_background(
    hooks_module, monkeypatch, caplog
) -> None:
    # The compositor's event loop must keep running while wlr-randr talks to
    # it, so the layout is a task, not a blocking call inside the hook.
    seen: list[object] = []

    async def fake_apply_layout(run) -> tuple[bool, str]:
        seen.append(run)
        return True, "wlr-randr --output DP-1 --on"

    monkeypatch.setattr(hooks_module, "apply_layout", fake_apply_layout)

    async def main() -> list[object]:
        task = hooks_module.schedule_layout()
        before = list(seen)
        await task
        return before

    with caplog.at_level(logging.INFO, logger="libqtile"):
        before = asyncio.run(main())

    assert before == []
    assert seen == [hooks_module.run_wlr_randr]
    assert "applied=True" in caplog.text


def test_schedule_layout_logs_a_raising_layout(
    hooks_module, monkeypatch, caplog
) -> None:
    async def explode(_run) -> tuple[bool, str]:
        raise RuntimeError("layout exploded")

    monkeypatch.setattr(hooks_module, "apply_layout", explode)

    async def main() -> None:
        await hooks_module.schedule_layout()

    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        asyncio.run(main())

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info[0] is RuntimeError


def test_startup_screens_show_the_workspaces_once_the_layout_is_in_place(
    hooks_module, monkeypatch
) -> None:
    # Qtile hands out workspaces before the layout moves the monitors, so they
    # are shown again from left to right once wlr-randr has placed them.
    events: list[object] = []

    async def fake_apply_layout(_run) -> tuple[bool, str]:
        events.append("layout")
        return True, "wlr-randr ..."

    async def fake_outputs_from_left(run) -> list[str]:
        events.append(("query", run))
        return ["DP-2", "DP-1"]

    def fake_show(qtile, ports) -> None:
        events.append(("groups", qtile, ports))

    monkeypatch.setattr(hooks_module, "apply_layout", fake_apply_layout)
    monkeypatch.setattr(hooks_module, "outputs_from_left", fake_outputs_from_left)
    monkeypatch.setattr(hooks_module, "show_groups_from_left", fake_show)

    async def main() -> None:
        await hooks_module.schedule_startup_screens()

    asyncio.run(main())

    assert events == [
        "layout",
        ("query", hooks_module.run_wlr_randr),
        ("groups", hooks_module.qtile, ["DP-2", "DP-1"]),
    ]


def test_startup_screens_log_a_raising_workspace_step(
    hooks_module, monkeypatch, caplog
) -> None:
    async def fake_apply_layout(_run) -> tuple[bool, str]:
        return True, "already-in-place"

    async def fake_outputs_from_left(_run) -> list[str]:
        return ["DP-1"]

    def explode(_qtile, _ports) -> None:
        raise RuntimeError("groups exploded")

    monkeypatch.setattr(hooks_module, "apply_layout", fake_apply_layout)
    monkeypatch.setattr(hooks_module, "outputs_from_left", fake_outputs_from_left)
    monkeypatch.setattr(hooks_module, "show_groups_from_left", explode)

    async def main() -> None:
        await hooks_module.schedule_startup_screens()

    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        asyncio.run(main())

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info[0] is RuntimeError


def test_on_screen_change_is_subscribed_to_screen_change(hooks_module) -> None:
    # Outputs plugged in after startup are placed by wlroots to the right of
    # the others; only a new layout run puts them back in the configured order.
    from libqtile import hook

    assert hooks_module.on_screen_change in hook.subscriptions["qtile"]["screen_change"]


def test_on_screen_change_schedules_the_layout(hooks_module, monkeypatch) -> None:
    # Only the layout: a hotplug never moves the workspaces the user is on.
    ran: list[str] = []
    monkeypatch.setattr(hooks_module, "schedule_layout", lambda: ran.append("layout"))
    monkeypatch.setattr(
        hooks_module, "schedule_startup_screens", lambda: ran.append("startup")
    )

    hooks_module.on_screen_change(None)

    assert ran == ["layout"]


def test_on_screen_change_isolates_a_raising_layout(
    hooks_module, monkeypatch, caplog
) -> None:
    def explode():
        raise RuntimeError("layout exploded")

    monkeypatch.setattr(hooks_module, "schedule_layout", explode)
    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        hooks_module.on_screen_change(None)

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info[0] is RuntimeError


def test_schedule_layout_never_runs_two_layouts_at_once(
    hooks_module, monkeypatch
) -> None:
    # A screen change while wlr-randr runs must not start a second, racing
    # run; it runs once more afterwards, so the last change is not missed.
    active = 0
    peak = 0
    runs = 0

    async def fake_apply_layout(_run) -> tuple[bool, str]:
        nonlocal active, peak, runs
        active += 1
        runs += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return True, "already-in-place"

    monkeypatch.setattr(hooks_module, "apply_layout", fake_apply_layout)

    async def main() -> None:
        first = hooks_module.schedule_layout()
        for _ in range(3):
            hooks_module.schedule_layout()
        await first

    asyncio.run(main())

    assert peak == 1
    assert runs == 2


def test_schedule_layout_starts_again_after_a_finished_run(
    hooks_module, monkeypatch
) -> None:
    runs = 0

    async def fake_apply_layout(_run) -> tuple[bool, str]:
        nonlocal runs
        runs += 1
        return True, "already-in-place"

    monkeypatch.setattr(hooks_module, "apply_layout", fake_apply_layout)

    async def main() -> None:
        await hooks_module.schedule_layout()
        await hooks_module.schedule_layout()

    asyncio.run(main())

    assert runs == 2


def test_on_startup_is_subscribed_to_startup(hooks_module) -> None:
    # `startup`, not `startup_once`: only `startup` fires on a config reload.
    from libqtile import hook

    assert hooks_module.on_startup in hook.subscriptions["qtile"]["startup"]


def test_on_startup_refreshes_the_launchers_for_the_registry(
    hooks_module, monkeypatch
) -> None:
    registry = [object()]
    seen: list[object] = []
    monkeypatch.setattr(hooks_module, "load_scratchpads", lambda: registry)
    monkeypatch.setattr(hooks_module, "refresh_desktop_entries", seen.append)

    hooks_module.on_startup()

    assert seen == [registry]


def test_on_startup_isolates_a_raising_refresh(
    hooks_module, monkeypatch, caplog
) -> None:
    def explode(_apps):
        raise RuntimeError("refresh exploded")

    monkeypatch.setattr(hooks_module, "load_scratchpads", list)
    monkeypatch.setattr(hooks_module, "refresh_desktop_entries", explode)

    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        hooks_module.on_startup()

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info[0] is RuntimeError


class _Clicked:
    def __init__(self, floating: bool) -> None:
        self.floating = floating
        self.raised = 0

    def move_to_top(self) -> None:
        self.raised += 1


def test_a_click_raise_is_subscribed(hooks_module) -> None:
    from libqtile import hook

    subscribers = hook.subscriptions["qtile"]["client_focus_by_click"]
    assert hooks_module.raise_clicked_float in subscribers


def test_a_clicked_floating_window_comes_to_the_front(hooks_module) -> None:
    window = _Clicked(floating=True)
    hooks_module.raise_clicked_float(window)
    assert window.raised == 1


def test_a_clicked_tiled_window_stays_where_it_is(hooks_module) -> None:
    window = _Clicked(floating=False)
    hooks_module.raise_clicked_float(window)
    assert window.raised == 0


# --- the GPG password prompt over a scratchpad -------------------------------


class _Focused:
    def __init__(self, wm_class: list[str] | None) -> None:
        self._wm_class = wm_class
        self.fronted = 0

    def get_wm_class(self) -> list[str] | None:
        return self._wm_class

    def bring_to_front(self) -> None:
        self.fronted += 1


def test_the_prompt_raise_is_subscribed(hooks_module) -> None:
    from libqtile import hook

    subscribers = hook.subscriptions["qtile"]["client_focus"]
    assert hooks_module.raise_password_prompt in subscribers


def test_the_password_prompt_comes_to_the_front(hooks_module) -> None:
    # Scratchpads live in a layer above the other floats and would cover it.
    window = _Focused(["gcr-prompter"])
    hooks_module.raise_password_prompt(window)
    assert window.fronted == 1


@pytest.mark.parametrize("wm_class", [["firefox"], None])
def test_other_windows_keep_their_layer_on_focus(hooks_module, wm_class) -> None:
    window = _Focused(wm_class)
    hooks_module.raise_password_prompt(window)
    assert window.fronted == 0


# --- the preview of Rusty Files over its scratchpad --------------------------


class _Group:
    def __init__(self, *windows: _Focused) -> None:
        # Oldest focus first, as Qtile keeps it.
        self.focus_history = list(windows)
        self.current_window = windows[-1] if windows else None
        self.focused: list[tuple[_Focused, bool]] = []

    def focus(self, window: _Focused, warp: bool = True) -> None:
        self.focused.append((window, warp))


def test_the_rusty_files_hooks_are_subscribed(hooks_module) -> None:
    from libqtile import hook

    subscribed = hook.subscriptions["qtile"]
    assert hooks_module.raise_rusty_files_extra in subscribed["client_focus"]
    assert hooks_module.return_to_rusty_files in subscribed["group_window_remove"]


@pytest.mark.parametrize(
    ("wm_class", "fronted"),
    [("com.rustyfiles.directlook", 1), ("com.rustyfiles.linux", 0), ("firefox", 0)],
)
def test_the_preview_comes_to_the_front(hooks_module, wm_class, fronted) -> None:
    window = _Focused([wm_class])
    hooks_module.raise_rusty_files_extra(window)
    assert window.fronted == fronted


def test_closing_the_preview_returns_to_rusty_files(hooks_module) -> None:
    older = _Focused(["com.rustyfiles.linux"])
    files = _Focused(["com.rustyfiles.linux"])
    other = _Focused(["firefox"])
    preview = _Focused(["com.rustyfiles.directlook"])
    group = _Group(older, files, other, preview)

    hooks_module.return_to_rusty_files(group, preview)

    assert group.focused == [(files, False)]


def test_a_preview_closed_without_the_focus_leaves_it_alone(hooks_module) -> None:
    preview = _Focused(["com.rustyfiles.directlook"])
    group = _Group(_Focused(["com.rustyfiles.linux"]), preview, _Focused(["firefox"]))

    hooks_module.return_to_rusty_files(group, preview)

    assert group.focused == []


@pytest.mark.parametrize("closed", ["com.rustyfiles.linux", "firefox"])
def test_closing_another_window_keeps_qtiles_choice(hooks_module, closed) -> None:
    window = _Focused([closed])
    group = _Group(_Focused(["com.rustyfiles.linux"]), window)

    hooks_module.return_to_rusty_files(group, window)

    assert group.focused == []


def test_a_preview_without_rusty_files_keeps_qtiles_choice(hooks_module) -> None:
    preview = _Focused(["com.rustyfiles.directlook"])
    group = _Group(_Focused(["firefox"]), preview)

    hooks_module.return_to_rusty_files(group, preview)

    assert group.focused == []
