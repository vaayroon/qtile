"""Collision test over the REAL ``src/modules/keys.py``.

Nothing is hand-maintained: the module is loaded from disk (bypassing
``modules/__init__``) with only ``settings`` stubbed, so a new top-level
binding that clashes with another one fails loudly.
"""

import importlib.util
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("libqtile.config")

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


@pytest.fixture
def load_keys(monkeypatch):
    """Load keys.py and return its `init_keys`. With `registry`, the module
    sees that list instead of the shipped scratchpad registry."""
    monkeypatch.syspath_prepend(str(SRC))
    stub = types.ModuleType("settings")
    stub.mod = "mod4"
    # keys.py restricts layout commands to the layouts that have them.
    stub.layout_theme = {
        "border_width": 1,
        "margin": 0,
        "border_focus": "#ffffff",
        "border_normal": "#000000",
    }
    monkeypatch.setitem(sys.modules, "settings", stub)
    # An empty `modules` package: keys.py imports modules.layouts, and the
    # real package __init__ would load every module (widgets, screens) too.
    package = types.ModuleType("modules")
    package.__path__ = [str(SRC / "modules")]
    monkeypatch.setitem(sys.modules, "modules", package)
    before = set(sys.modules)

    def load(registry=None, launchers=None):
        if registry is not None:
            scratchpads = importlib.import_module("utils.scratchpads")
            monkeypatch.setattr(scratchpads, "load_scratchpads", lambda: registry)
        # Shipped launchers.toml only, unless a test passes its own provider,
        # so a developer's launchers.local.toml never changes the result.
        launcher_module = importlib.import_module("utils.launchers")
        if launchers is None:
            shipped = ROOT / "launchers.toml"

            def launchers(mod):
                return launcher_module.load_launchers_from(shipped, None, mod=mod)

        monkeypatch.setattr(launcher_module, "load_launchers", launchers)
        spec = importlib.util.spec_from_file_location(
            "_keys_under_test", SRC / "modules" / "keys.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.init_keys

    try:
        yield load
    finally:
        for name in set(sys.modules) - before:
            if name == "utils" or name.startswith(("utils.", "modules.")):
                del sys.modules[name]


@pytest.fixture
def init_keys(load_keys):
    return load_keys()


def _combo(key):
    return (frozenset(key.modifiers), str(key.key))


def _dropdown_targets(keys):
    """`{combo: dropdown name}` for every top-level dropdown_toggle key."""
    targets = {}
    for key in keys:
        for command in getattr(key, "commands", []):
            if command.name == "dropdown_toggle":
                targets[_combo(key)] = command.args[0]
    return targets


TERM_COMBO = (frozenset({"mod4"}), "masculine")
CALC_COMBO = (frozenset(), "XF86Calculator")


def test_shipped_registry_binds_the_term_and_calc_keys(init_keys):
    targets = _dropdown_targets(init_keys())
    assert targets == {TERM_COMBO: "term", CALC_COMBO: "calc"}


def test_keys_for_missing_entries_are_skipped_with_a_warning(load_keys, caplog):
    # A local override that disabled `term` and renamed `calc`.
    from utils.scratchpads import ScratchpadApp

    registry = [
        ScratchpadApp(name="files", command="nautilus", key="n"),
        ScratchpadApp(name="calculator", command="galculator", key="c"),
    ]
    keys = load_keys(registry)()

    assert _dropdown_targets(keys) == {}
    combos = {_combo(k) for k in keys}
    assert TERM_COMBO not in combos
    assert CALC_COMBO not in combos
    # The rest of the config, including the registry-driven chord, survives.
    assert (frozenset({"mod4"}), "s") in combos
    assert any("mod4+masculine" in m and "'term'" in m for m in caplog.messages)
    assert any("XF86Calculator" in m and "'calc'" in m for m in caplog.messages)


def test_top_level_bindings_are_unique(init_keys):
    combos = [_combo(k) for k in init_keys()]
    dupes = {c for c in combos if combos.count(c) > 1}
    assert not dupes


@pytest.mark.parametrize(("key_name", "direction"), [("h", "shrink"), ("l", "grow")])
def test_scratchpad_size_bindings_exist_once(init_keys, key_name, direction):
    combo = (frozenset({"mod4", "control"}), key_name)
    matches = [k for k in init_keys() if _combo(k) == combo]
    assert len(matches) == 1
    (binding,) = matches
    (command,) = binding.commands
    assert command.name == "function"
    # LazyCall args: (function, direction, registry provider)
    assert command.args[1] == direction


@pytest.fixture
def keys_module(load_keys):
    # The module is loaded unregistered, so reach it through its globals.
    return types.SimpleNamespace(**load_keys().__globals__)


def test_cheatsheet_sections_cover_every_binding_once(keys_module):
    sectioned = [
        b for _, bindings in keys_module.cheatsheet_sections() for b in bindings
    ]
    # Same objects, same count: nothing bound is missing from the cheat sheet
    # and nothing appears twice.
    assert sorted(map(id, sectioned)) == sorted(map(id, keys_module.init_keys()))


def test_scratchpad_chord_is_listed_under_the_scratchpad_section(keys_module):
    sections = dict(keys_module.cheatsheet_sections())
    chords = [
        b
        for b in sections[keys_module.SCRATCHPADS_SECTION]
        if hasattr(b, "submappings")
    ]
    assert [(c.modifiers, c.key) for c in chords] == [(["mod4"], "s")]


# ---------------------------------------------------------------------------
# Launcher registry
# ---------------------------------------------------------------------------


def _spawned(key):
    (command,) = key.commands
    assert command.name == "spawn"
    # A spawn takes a command line or an argv list (the screenshot keys).
    spawned = command.args[0]
    return tuple(spawned) if isinstance(spawned, list) else spawned


def _shipped_launchers():
    import tomllib

    with (ROOT / "launchers.toml").open("rb") as handle:
        return tomllib.load(handle)["launcher"]


def test_every_shipped_launcher_is_bound(keys_module):
    from utils.launchers import parse_combo

    bound = {keys_module._combo(k): k for k in keys_module.init_keys()}
    entries = _shipped_launchers()
    assert entries
    for entry in entries:
        for text in entry["keys"]:
            combo = parse_combo(text, "mod4")
            assert combo is not None, text
            key = bound[combo.identity]
            assert _spawned(key) == entry["command"]
            assert key.desc == entry["desc"]


def test_core_launchers_stay_hard_coded(keys_module):
    core = keys_module.key_sections[keys_module.LAUNCHERS_SECTION]
    assert {_combo(k): _spawned(k) for k in core} == {
        (frozenset({"mod4"}), "Return"): "kitty",
        # rofi runs natively on Wayland; dmenu only through XWayland.
        (frozenset({"mod4", "shift"}), "Return"): "rofi -show run",
        (frozenset(), "Menu"): "rofi -show drun",
        (frozenset(), "XF86Favorites"): "rofi -show drun",
        (frozenset(), "XF86HomePage"): "rofi -show drun",
        (frozenset({"mod4", "shift"}), "201"): "rofi -show drun",
        (frozenset({"control", "mod1"}), "p"): (str(ROOT / "passwords.sh"),),
    }


def test_registry_launchers_are_listed_under_the_launchers_section(keys_module):
    sections = dict(keys_module.cheatsheet_sections())
    listed = {_combo(k) for k in sections[keys_module.LAUNCHERS_SECTION]}
    assert (frozenset({"mod4", "mod1"}), "r") in listed


def test_launchers_cannot_take_hard_coded_keys_or_the_chord_leader(load_keys, caplog):
    from utils.launchers import LauncherApp, parse_combo

    def app(name, *combos):
        parsed = tuple(parse_combo(c, "mod4") for c in combos)
        return LauncherApp(name=name, command=name, combos=parsed, desc=name)

    apps = [
        app("terminal", "mod+Return"),
        app("leader", "mod+s"),
        app("shouted", "mod+RETURN", "mod+S"),
        app("both", "mod+Return", "mod+alt+F12"),
    ]
    keys = load_keys(launchers=lambda _mod: apps)()

    by_combo = {_combo(k): k for k in keys}
    assert _spawned(by_combo[(frozenset({"mod4"}), "Return")]) == "kitty"
    assert _spawned(by_combo[(frozenset({"mod4", "mod1"}), "F12")]) == "both"
    # The leader stays the scratchpad chord.
    assert hasattr(by_combo[(frozenset({"mod4"}), "s")], "submappings")
    spawned = {
        _spawned(k)
        for k in keys
        if getattr(k, "commands", None) and k.commands[0].name == "spawn"
    }
    assert not {"terminal", "leader", "shouted"} & spawned
    assert any(
        "mod4+s for entry 'leader' is already bound" in m for m in caplog.messages
    )


def test_a_failing_registry_keeps_the_rest_of_the_keys(load_keys, caplog):
    def boom(_mod):
        raise RuntimeError("boom")

    keys = load_keys(launchers=boom)()

    combos = {_combo(k) for k in keys}
    assert (frozenset({"mod4"}), "Return") in combos
    assert (frozenset({"mod4", "mod1"}), "e") not in combos
    assert any("failed to build the launcher keys" in m for m in caplog.messages)


def test_groups_section_starts_empty_for_modules_groups_to_fill(keys_module):
    assert keys_module.key_sections[keys_module.GROUPS_SECTION] == []


class _FakeQtile:
    def __init__(self):
        self.spawned = []

    def spawn(self, command):
        self.spawned.append(command)


def test_mod_f1_opens_the_cheat_sheet(init_keys):
    (binding,) = [k for k in init_keys() if _combo(k) == (frozenset({"mod4"}), "F1")]
    (command,) = binding.commands
    assert command.name == "function"
    assert command.args[0].__name__ == "show_cheatsheet"


def test_show_cheatsheet_writes_every_row_and_spawns_rofi(
    keys_module, monkeypatch, tmp_path
):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    qtile = _FakeQtile()

    keys_module.show_cheatsheet(qtile)

    path = tmp_path / "run" / "qtile-keybindings.txt"
    lines = path.read_text().splitlines()
    assert any(line.startswith("mod + F1 ") for line in lines)
    assert any(line.startswith("mod + s, then n ") for line in lines)
    assert qtile.spawned == [keys_module.rofi_command(path)]


def test_show_cheatsheet_logs_and_skips_rofi_when_the_file_fails(
    keys_module, monkeypatch, tmp_path, caplog
):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(blocker))
    qtile = _FakeQtile()

    keys_module.show_cheatsheet(qtile)

    assert qtile.spawned == []
    assert any("cheat sheet" in m for m in caplog.messages)


def test_launchers_cannot_take_group_keys(load_keys):
    from libqtile.config import Key
    from libqtile.lazy import lazy

    from utils.launchers import LauncherApp, parse_combo

    group = parse_combo("mod+1", "mod4")
    apps = [LauncherApp(name="g", command="g", combos=(group,), desc="g")]
    init_keys = load_keys(launchers=lambda _mod: apps)
    # What modules.groups does on import, before init_keys runs.
    module = types.SimpleNamespace(**init_keys.__globals__)
    module.key_sections[module.GROUPS_SECTION].append(
        Key(["mod4"], "1", lazy.group["1"].toscreen(), desc="Switch to group 1")
    )

    keys = [k for k in init_keys() if _combo(k) == (frozenset({"mod4"}), "1")]

    assert len(keys) == 1
    assert keys[0].desc == "Switch to group 1"


def test_unknown_keysyms_are_not_bound(load_keys, caplog):
    from utils.launchers import LauncherApp, parse_combo

    combos = (
        parse_combo("mod+alt+bogus_key", "mod4"),
        parse_combo("mod+alt+F11", "mod4"),
    )
    apps = [LauncherApp(name="typo", command="typo", combos=combos, desc="typo")]

    keys = load_keys(launchers=lambda _mod: apps)()

    spawning = [
        k
        for k in keys
        if getattr(k, "commands", None)
        and k.commands[0].name == "spawn"
        and _spawned(k) == "typo"
    ]
    assert [_combo(k) for k in spawning] == [(frozenset({"mod4", "mod1"}), "F11")]
    assert any("not a known key name" in m for m in caplog.messages)


def test_phone_toggle_binding(init_keys):
    """R1.2: exactly one mod+p key, described, bound through lazy.function."""
    keys = [k for k in init_keys() if _combo(k) == (frozenset({"mod4"}), "p")]

    assert len(keys) == 1
    assert keys[0].desc == "Toggle phone mirroring"
    assert [c.name for c in keys[0].commands] == ["function"]
    assert keys[0].commands[0].args[0].__name__ == "phone_toggle"


def test_phone_pair_binding(init_keys):
    """R2.x: exactly one mod+shift+p key, described, bound through lazy.function."""
    keys = [k for k in init_keys() if _combo(k) == (frozenset({"mod4", "shift"}), "p")]

    assert len(keys) == 1
    assert keys[0].desc == "Pair phone over Wi-Fi"
    assert [c.name for c in keys[0].commands] == ["function"]
    assert keys[0].commands[0].args[0].__name__ == "phone_pair_toggle"


def test_lock_screen_runs_swaylock_which_is_packaged(init_keys):
    # i3lock is an X11 client; under Wayland the lock goes through the
    # ext-session-lock protocol, which swaylock speaks.
    combo = (frozenset({"control", "mod1"}), "l")
    (binding,) = [k for k in init_keys() if _combo(k) == combo]
    (command,) = binding.commands
    assert command.name == "spawn"
    argv = command.args[0].split()
    assert argv[0] == "swaylock"
    # -f forks once the screen is locked, like i3lock did; -c paints it black.
    assert "-f" in argv
    assert argv[argv.index("-c") + 1] == "000000"

    packages = (ROOT / "packages" / "apt.txt").read_text().split()
    assert "swaylock" in packages
    assert "i3lock" not in packages


@pytest.mark.parametrize(
    ("combo", "mode"),
    [
        ((frozenset({"mod4", "shift"}), "s"), "region"),
        ((frozenset({"mod4", "mod1"}), "f"), "full"),
    ],
)
def test_screenshot_keys_run_the_repo_script(init_keys, combo, mode):
    # flameshot is an X11 capture tool; screenshot.sh drives grim and slurp.
    (binding,) = [k for k in init_keys() if _combo(k) == combo]
    (command,) = binding.commands
    assert command.name == "spawn"
    assert command.args[0] == [str(ROOT / "screenshot.sh"), mode]


def test_screenshot_tools_are_packaged_and_flameshot_is_gone():
    packages = (ROOT / "packages" / "apt.txt").read_text().split()
    assert {"grim", "slurp", "wl-clipboard"} <= set(packages)
    assert "flameshot" not in packages
    assert "flameshot" not in (ROOT / "launchers.toml").read_text()


def _all_keys(items):
    for item in items:
        if hasattr(item, "submappings"):
            yield from _all_keys(item.submappings)
        else:
            yield item


def test_layout_keys_only_send_commands_the_layout_has(init_keys):
    """A layout command sent to a layout without it is logged as "KB command
    error <name>: No such command". A key that sends one to several layouts
    restricts it with .when(layout=...) to the ones that have it."""
    spec = importlib.util.spec_from_file_location(
        "_layouts_under_test", SRC / "modules" / "layouts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    by_name = {layout.name: layout for layout in module.init_layouts()}

    missing = []
    for key in _all_keys(init_keys()):
        for command in key.commands:
            if command.selectors != [("layout", None)]:
                continue
            targets = command._layouts or set(by_name)
            assert targets <= set(by_name), (command.name, targets)
            missing += [
                (str(key.key), command.name, name)
                for name in sorted(targets)
                if not callable(getattr(by_name[name], command.name, None))
            ]
    assert missing == []


def test_virtual_shell_launcher_opens_a_floating_kitty():
    # kitty --class sets the Wayland app_id, which the POPUP_WM_CLASS floating
    # rule matches; --title alone leaves the app_id "kitty", which tiles.
    import shlex
    import tomllib

    with (ROOT / "launchers.toml").open("rb") as handle:
        entries = tomllib.load(handle)["launcher"]
    shell = next(entry for entry in entries if entry["name"] == "virtual-shell")
    argv = shlex.split(shell["command"])
    assert argv[0] == "kitty"
    assert "--class" in argv
    assert argv[argv.index("--class") + 1] == "virtual-shell"


def test_no_launcher_runs_passmenu():
    # Ubuntu's pass package ships passmenu only as an example under
    # /usr/share/doc, never on PATH, so the key would do nothing.
    import tomllib

    with (ROOT / "launchers.toml").open("rb") as handle:
        entries = tomllib.load(handle)["launcher"]
    assert [e["name"] for e in entries if "passmenu" in e["command"]] == []


def test_password_key_runs_the_profile_picker(init_keys):
    # passwords.sh asks for the rbw profile when there are several, then runs
    # rofi-rbw; launchers.toml cannot point at a script in the repo.
    (binding,) = [k for k in init_keys() if _combo(k) == ({"control", "mod1"}, "p")]
    (command,) = binding.commands
    assert command.name == "spawn"
    assert command.args[0] == [str(ROOT / "passwords.sh")]
    assert "rofi-rbw" not in (ROOT / "launchers.toml").read_text()


@pytest.mark.parametrize(("letter", "position"), [("w", 0), ("e", 1), ("r", 2)])
def test_monitor_keys_focus_monitors_from_left_to_right(init_keys, letter, position):
    # Qtile numbers screens in detection order, so `to_screen(n)` can land on
    # the right monitor; w, e and r follow the monitors as they sit instead.
    (binding,) = [k for k in init_keys() if _combo(k) == ({"mod4"}, letter)]
    (command,) = binding.commands
    assert command.name == "function"
    assert command.args[0].__name__ == "focus_screen_from_left"
    assert command.args[1:] == (position,)


def test_a_key_focuses_the_primary_monitor(init_keys):
    (binding,) = [k for k in init_keys() if _combo(k) == ({"mod4"}, "q")]
    (command,) = binding.commands
    assert command.name == "function"
    assert command.args[0].__name__ == "focus_primary_screen"


def _passthrough(keys):
    (chord,) = [k for k in keys if _combo(k) == ({"mod4"}, "F12")]
    return chord


def test_passthrough_mode_releases_every_binding_but_its_exit_key(init_keys):
    # Under Wayland Qtile grabs Super and Alt+Tab before VMware sees them
    # (no xwayland-keyboard-grab), so a mode hands the keyboard to the window.
    chord = _passthrough(init_keys())

    assert chord.mode is True
    assert chord.name == "passthrough"
    # KeyChord appends an Escape that leaves the mode and swallows the key;
    # the VM needs Escape, so the only key Qtile keeps is the exit combo.
    (exit_key,) = chord.submappings
    assert _combo(exit_key) == ({"mod4"}, "F12")
    (command,) = exit_key.commands
    assert command.name == "ungrab_chord"


def test_passthrough_mode_is_in_the_cheatsheet(keys_module):
    sections = dict(keys_module.cheatsheet_sections())
    assert any(
        getattr(binding, "name", "") == "passthrough" for binding in sections["Session"]
    )


def test_zoom_key_opens_wooz_on_the_monitor_under_the_pointer(init_keys):
    # boomer is X11 only; wooz zooms one output, so the key picks it first.
    (binding,) = [k for k in init_keys() if _combo(k) == ({"control"}, "1")]
    (command,) = binding.commands
    assert command.name == "function"
    assert command.args[0].__name__ == "zoom_under_pointer"


def test_the_x11_only_boomer_is_no_longer_a_launcher():
    assert "boomer" not in (ROOT / "launchers.toml").read_text()


def _calls(key):
    return [(command.selectors[0][0], command.name) for command in key.commands]


@pytest.mark.parametrize(
    ("modifiers", "keysym", "calls"),
    [
        ({"mod4"}, "Page_Down", [("group", "next_window"), ("window", "move_to_top")]),
        ({"mod4"}, "Page_Up", [("group", "prev_window"), ("window", "move_to_top")]),
        ({"mod4", "shift"}, "Page_Up", [("window", "move_to_top")]),
        ({"mod4", "shift"}, "Page_Down", [("window", "move_to_bottom")]),
    ],
)
def test_window_stacking_keys(init_keys, modifiers, keysym, calls):
    by_combo = {_combo(k): k for k in init_keys()}
    assert _calls(by_combo[(frozenset(modifiers), keysym)]) == calls


def _press_mod_d(init_keys, tmp_path, status):
    # Run the key's command against a fake busctl that answers GetStatus with
    # `status` and logs every method it is asked to call.
    (binding,) = [k for k in init_keys() if _combo(k) == ({"mod4"}, "d")]
    log = tmp_path / "calls"
    busctl = tmp_path / "busctl"
    busctl.write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> {log}\n'
        f'case "$*" in *GetStatus) echo \'s "{status}"\';; esac\n'
    )
    busctl.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    subprocess.run(list(_spawned(binding)), env=env, check=True, timeout=5)
    prefix = "--user call com.openwhispr.App /com/openwhispr/App com.openwhispr.App "
    return [line.removeprefix(prefix) for line in log.read_text().splitlines()]


@pytest.mark.parametrize(
    ("status", "calls"),
    [
        # OpenWhispr's D-Bus Toggle only works while its own hotkey is set, so
        # the key reads the state and calls Start or Stop, which always work.
        ("idle", ["GetStatus", "StartDictation"]),
        ("recording", ["GetStatus", "StopDictation"]),
        # OpenWhispr ignores its own hotkey while it transcribes.
        ("processing", ["GetStatus"]),
    ],
)
def test_mod_d_toggles_openwhispr_dictation_over_dbus(
    init_keys, tmp_path, status, calls
):
    assert _press_mod_d(init_keys, tmp_path, status) == calls
