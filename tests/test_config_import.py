"""Headless smoke test: ``config.py`` must import in a fresh interpreter.

It runs in a subprocess for two reasons. Importing ``modules`` subscribes the
global ``startup_once`` hook and would pollute ``sys.modules`` for the other
tests (``test_screens``, ``test_hooks``). And a fresh interpreter mirrors how
Qtile itself loads the config: a new process with ``src`` on ``sys.path``.

The child gets no ``DISPLAY``/``WAYLAND_DISPLAY`` and none of the
``QTILE_*`` monitor variables, and ``dotenv.dotenv_values`` is stubbed so the
developer's own ``.env`` never leaks in (``settings.py`` calls it). Screens come
from ``generate_screens``, which Qtile calls with its outputs; with none it must
still build exactly one screen.

Under Wayland, Qtile loads the config inside its own event loop and points
``DISPLAY`` at a lazily started XWayland. Any display client run at import
(``xrandr``, ``xsetroot``, ``wlr-randr``) waits on that loop forever: a black
screen. So the import must start none of them.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("libqtile.config")

REPO_ROOT = Path(__file__).resolve().parent.parent

SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import sys
sys.path.insert(0, "src")

import config

print(len(config.generate_screens([])))
"""

DISPLAY_CLIENTS = ("xrandr", "xsetroot", "wlr-randr")

# libqtile prints this on stdout when the config imports InputConfig without
# the compiled Wayland backend (CI, or any X11 venv). It is not config output.
LIBQTILE_FFI_WARNING = "Warning: Wayland backend not built. Backend will not run."


def _output_lines(result) -> list[str]:
    return [line for line in result.stdout.splitlines() if line != LIBQTILE_FFI_WARNING]


def _headless_env(tmp_path):
    env = os.environ.copy()
    # Qtile writes to ~/.cache/qtile; keep that out of the developer's home.
    env["HOME"] = str(tmp_path)
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    for name in (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "QTILE_PRIMARY_MONITOR",
        "QTILE_INTERNAL_OUTPUTS",
        "QTILE_SCREEN_SERIAL_ORDER",
        "QTILE_SCREEN_PORT_ORDER",
    ):
        env.pop(name, None)
    env["USER"] = "tester"
    return env


def _run(script, tmp_path, env=None):
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        env=env or _headless_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_config_imports_headless_and_builds_one_screen(tmp_path):
    result = _run(SCRIPT, tmp_path)

    assert result.returncode == 0, result.stderr
    assert _output_lines(result) == ["1"]


INPUT_RULES_SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import json
import sys
sys.path.insert(0, "src")

from pathlib import Path

import modules.inputs

# init_input_rules looks read_keyboard_settings up at call time, so replacing
# the module global points the config's own call at the test file, whatever
# the function's defaults are.
keyboard = Path(sys.argv[1])
read = modules.inputs.read_keyboard_settings
modules.inputs.read_keyboard_settings = lambda *_args, **_kwargs: read(keyboard)

import config

rules = config.wl_input_rules
print(json.dumps(
    None
    if rules is None
    else {
        name: [rule.kb_layout, rule.kb_variant, rule.kb_options]
        for name, rule in rules.items()
    }
))
"""


def _input_rules(tmp_path, keyboard_text):
    keyboard = tmp_path / "keyboard"
    if keyboard_text is not None:
        keyboard.write_text(keyboard_text, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-c", INPUT_RULES_SCRIPT, str(keyboard)],
        cwd=REPO_ROOT,
        env=_headless_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(_output_lines(result)[-1])


def test_config_exposes_the_system_keyboard_layout(tmp_path):
    rules = _input_rules(tmp_path, 'XKBLAYOUT="es"\nXKBOPTIONS="ctrl:nocaps"\n')

    assert rules == {"type:keyboard": ["es", None, "ctrl:nocaps"]}


def test_config_has_no_input_rules_without_a_layout(tmp_path):
    assert _input_rules(tmp_path, None) is None


FLOAT_RULES_SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import sys
sys.path.insert(0, "src")

import config


class Window:
    name = ""
    wid = 0

    def __init__(self, wm_class):
        self.wm_class = wm_class

    def get_wm_class(self):
        return [self.wm_class]

    def get_wm_type(self):
        return "normal"

    def get_wm_role(self):
        return None

    def get_pid(self):
        return 0

    def is_transient_for(self):
        return None

    def has_fixed_size(self):
        return False

    def has_fixed_ratio(self):
        return False


rules = config.floating_layout.float_rules
for wm_class in sys.argv[1:]:
    print(wm_class, any(rule.compare(Window(wm_class)) for rule in rules))
"""


FLOAT_BORDER_SCRIPT = """
import sys
sys.path.insert(0, "src")
import config
import settings

floating = config.floating_layout
print({k: getattr(floating, k) for k in ("border_width", "border_focus")})
for key in ("border_width", "border_focus", "border_normal"):
    assert getattr(floating, key) == settings.floating_theme[key], key
assert settings.floating_theme["border_focus"] == settings.palette.floating
assert settings.palette.floating != settings.palette.accent
"""


def test_a_window_that_floats_has_the_floating_border(tmp_path):
    # Qtile draws dialogs, scratchpads and Rusty Teams with floating_layout, not
    # with the Floating layout of the list.
    result = subprocess.run(
        [sys.executable, "-c", FLOAT_BORDER_SCRIPT],
        cwd=REPO_ROOT,
        env=_headless_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr


def test_bar_popups_float_by_their_kitty_class(tmp_path):
    # qterminal cannot set a title or class on Wayland; kitty --class sets the
    # app_id, which Qtile matches as wm_class.
    result = subprocess.run(
        [sys.executable, "-c", FLOAT_RULES_SCRIPT, "virtual-shell", "kitty"],
        cwd=REPO_ROOT,
        env=_headless_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert _output_lines(result) == ["virtual-shell True", "kitty False"]


# Wayland app_ids measured live on Qtile 0.37 (Ubuntu 26.04). Native Wayland
# apps report their app_id, not the X11 WM_CLASS the old rules used.
MEASURED_FLOATING_APP_IDS = [
    "org.gnome.Calculator",
    "localsend_app",
    "com.gabm.satty",  # screenshot editor
    "blueman-manager",
    "nm-connection-editor",
    "xfce4-appfinder",
    "org.pulseaudio.pavucontrol",
    "org.gnome.Calendar",
    "org.gnome.Nautilus",
    "com.rustyfiles.directlook",  # the preview of Rusty Files
    "rusty-teams",  # every window, the mod+s t scratchpad included
    # Browser open/save dialogs: drawn by the portal in its own process, so
    # they have no parent window (Qtile has no xdg-foreign) and need a rule.
    "xdg-desktop-portal-gtk",
]


def test_apps_that_float_are_matched_by_their_wayland_app_id(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", FLOAT_RULES_SCRIPT, *MEASURED_FLOATING_APP_IDS],
        cwd=REPO_ROOT,
        env=_headless_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert _output_lines(result) == [
        f"{app_id} True" for app_id in MEASURED_FLOATING_APP_IDS
    ]


def test_config_import_starts_no_display_client(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "started"
    for name in DISPLAY_CLIENTS:
        client = bin_dir / name
        client.write_text(f'#!/bin/sh\necho {name} >> "{marker}"\nexit 1\n')
        client.chmod(0o755)
    env = _headless_env(tmp_path)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"

    result = _run(SCRIPT, tmp_path, env=env)

    assert result.returncode == 0, result.stderr
    assert not marker.exists(), marker.read_text()


MISSING_DESC_SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import sys
sys.path.insert(0, "src")

from libqtile.config import KeyChord

import config

def walk(bindings, prefix):
    for binding in bindings:
        combo = prefix + "+".join([*binding.modifiers, str(binding.key)])
        if isinstance(binding, KeyChord):
            if not binding.desc:
                print(combo)
            walk(binding.submappings, combo + " ")
        elif binding.commands and not binding.desc:
            # A command-less Key is the Escape that KeyChord appends itself.
            print(combo)

walk(config.keys, "")
"""


def test_every_binding_has_a_desc(tmp_path):
    # The keybinding cheat sheet is generated from Key.desc / KeyChord.desc.
    result = _run(MISSING_DESC_SCRIPT, tmp_path)

    assert result.returncode == 0, result.stderr
    assert _output_lines(result) == []


RELOAD_SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import collections
import json
import os

from libqtile.confreader import Config

# Absolute, as Qtile passes it: the reload only covers modules whose file is
# under this path's folder, and a relative path never matches.
CONFIG = os.path.abspath("src/config.py")

def combos(keys):
    return ["+".join(sorted(k.modifiers)) + ":" + str(k.key) for k in keys]

first = Config(CONFIG)
first.load()
# A second load of an imported config takes Qtile's reload path: every
# module of the config folder is importlib.reload()-ed, as on mod+shift+r.
second = Config(CONFIG)
second.load()

before, after = combos(first.keys), combos(second.keys)
print(json.dumps({
    "same": sorted(before) == sorted(after),
    "groups": [c for c in after if c in ("mod4:1", "mod4+shift:7")],
    "reloaded": first.keys[0] is not second.keys[0],
    "dupes": sorted(c for c, n in collections.Counter(after).items() if n > 1),
}))
"""


def test_reload_keeps_every_binding_including_group_keys(tmp_path):
    # modules.groups fills modules.keys.key_sections on import; a reload
    # must re-run it against the reloaded keys module, not the stale one.
    result = _run(RELOAD_SCRIPT, tmp_path)

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {
        "same": True,
        "groups": ["mod4:1", "mod4+shift:7"],
        "reloaded": True,
        "dupes": [],
    }


PATH_SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import os
import sys
sys.path.insert(0, "src")

import config

print(os.environ["PATH"].split(os.pathsep)[0])
"""


def test_config_puts_the_user_bin_first_on_path(tmp_path):
    # GDM starts Qtile without ~/.local/bin on PATH, where `uv tool install`
    # puts rofi-rbw; the keys spawn their commands with Qtile's PATH.
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    env = _headless_env(tmp_path)
    entries = env["PATH"].split(os.pathsep)
    env["PATH"] = os.pathsep.join(e for e in entries if not e.endswith("/.local/bin"))

    result = _run(PATH_SCRIPT, tmp_path, env)

    assert result.returncode == 0, result.stderr
    assert _output_lines(result) == [str(tmp_path / ".local" / "bin")]


CURSOR_SCRIPT = """
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}

import sys
sys.path.insert(0, "src")

import config

print(config.wl_xcursor_theme)
"""


@pytest.mark.parametrize(
    ("installed", "expected"), [(True, "MacTahoe-cursors"), (False, "None")]
)
def test_qtile_draws_the_theme_cursor_when_installed(tmp_path, installed, expected):
    env = _headless_env(tmp_path)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_DATA_DIRS"] = str(tmp_path / "system")
    if installed:
        (tmp_path / "data" / "icons" / "MacTahoe-cursors" / "cursors").mkdir(
            parents=True
        )

    result = subprocess.run(
        [sys.executable, "-c", CURSOR_SCRIPT],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert _output_lines(result)[-1] == expected
