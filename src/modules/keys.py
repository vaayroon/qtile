import functools
from pathlib import Path
from typing import Any

# Plain name table, no X connection: the Wayland backend resolves the same
# keysym names through xkbcommon, so it validates launcher keys there too.
from libqtile.backend.x11.xkeysyms import keysyms
from libqtile.config import Key, KeyChord
from libqtile.lazy import lazy
from libqtile.log_utils import logger

from modules.layouts import init_layouts
from settings import mod, palette
from utils.cheatsheet import build_sections, popup_input_path, rofi_command, to_lines
from utils.launchers import bindable_launchers, load_launchers
from utils.scratchpad_size import cycle_focused_dropdown
from utils.scratchpads import build_scratchpad_chord, has_entry, load_scratchpads
from utils.screen_focus import (
    focus_primary_screen,
    focus_screen_from_left,
    zoom_under_pointer,
)
from widgets.island import toggle_island
from widgets.phone_mirror_controller import phone_pair_toggle, phone_toggle


def _layout_cmd(name: str) -> Any:
    """`lazy.layout.<name>()`, sent only to the configured layouts that have
    the command.

    Qtile logs "KB command error <name>: No such command" when a key sends a
    command the current layout lacks (shrink in RatioTile, rotate outside
    Stack). Restricting it with `.when(layout=...)` keeps the log clean. In the
    other layouts the key still does nothing in Qtile, but it is no longer
    swallowed: the focused window receives it.
    """
    layouts = init_layouts()
    supported = [
        layout.name for layout in layouts if callable(getattr(layout, name, None))
    ]
    call = getattr(lazy.layout, name)()
    if len(supported) == len(layouts):
        return call
    return call.when(layout=supported)


# grim + slurp, with the optional satty editor: see the script.
SCREENSHOT_SCRIPT = Path(__file__).resolve().parents[2] / "screenshot.sh"
# slurp + wf-recorder, starts and stops a recording: see the script.
RECORD_SCRIPT = Path(__file__).resolve().parents[2] / "record.sh"
# rofi-rbw on the Bitwarden vault, after picking the rbw profile: see the script.
PASSWORDS_SCRIPT = Path(__file__).resolve().parents[2] / "passwords.sh"


def _dropdown_key(modifiers: list[str], key: str, name: str, desc: str) -> list[Key]:
    """A top-level key that toggles the scratchpad entry `name`, or no key
    (and a warning) when a local override disabled or renamed that entry."""
    if not has_entry(load_scratchpads(), name, "+".join([*modifiers, key])):
        return []
    toggle = lazy.group["scratchpad"].dropdown_toggle(name)
    return [Key(modifiers, key, toggle, desc=desc)]


def show_cheatsheet(qtile: Any) -> None:
    """`mod + F1`: list every binding in a rofi popup. Built from the live
    sections, so local scratchpad overrides show up (the README cannot)."""
    try:
        path = popup_input_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = to_lines(build_sections(cheatsheet_sections()))
        # Write then rename, so a rofi still reading the previous file
        # never sees a half-written one.
        partial = path.with_name(path.name + ".part")
        partial.write_text("\n".join(lines) + "\n", encoding="utf-8")
        partial.replace(path)
    except OSError:
        logger.exception("cheat sheet: could not write the rofi input file")
        return
    qtile.spawn(rofi_command(path))


# A second OpenWhispr instance hands --toggle-dictation to the running one,
# which then takes the same path as its own hotkey: it remembers the focused
# window and pastes the text there. The `open-whispr` wrapper and D-Bus are no
# use here: the wrapper sends D-Bus `Toggle`, which only works on GNOME, KDE,
# Hyprland and COSMIC, and D-Bus StartDictation/StopDictation never paste.
OPENWHISPR_TOGGLE = [
    "/opt/OpenWhispr/open-whispr-app",
    "--ozone-platform=x11",
    "--toggle-dictation",
]

GROUPS_SECTION = "Groups (workspaces)"
LAUNCHERS_SECTION = "Launchers"
SCRATCHPADS_SECTION = "Scratchpad keys"
PHONE_SECTION = "Phone"
# The `mod + s` scratchpad chord leader. Reserved, so a launcher combo can
# never take it.
SCRATCHPAD_LEADER = "s"

# Top-level bindings, by cheat sheet section. The section titles are the
# headings of the generated README "Keybindings" tables, and the order here
# is the order there. `modules.groups` fills GROUPS_SECTION on import.
key_sections: dict[str, list[Key]] = {
    "Windows & layouts": [
        Key([mod], "Tab", lazy.next_layout(), desc="Toggle through layouts"),
        Key([mod, "shift"], "c", lazy.window.kill(), desc="Kill active window"),
        Key(
            [mod],
            "k",
            _layout_cmd("down"),
            desc="Move focus down in current stack pane",
        ),
        Key([mod], "j", _layout_cmd("up"), desc="Move focus up in current stack pane"),
        Key(
            [mod, "shift"],
            "k",
            _layout_cmd("shuffle_down"),
            desc="Move windows down in current stack",
        ),
        Key(
            [mod, "shift"],
            "j",
            _layout_cmd("shuffle_up"),
            desc="Move windows up in current stack",
        ),
        Key(
            [mod],
            "h",
            _layout_cmd("grow"),
            _layout_cmd("increase_nmaster"),
            desc="Expand window (MonadTall), increase number in master pane (Tile)",
        ),
        Key(
            [mod],
            "l",
            _layout_cmd("shrink"),
            _layout_cmd("decrease_nmaster"),
            desc="Shrink window (MonadTall), decrease number in master pane (Tile)",
        ),
        Key([mod], "n", _layout_cmd("normalize"), desc="Normalize window size ratios"),
        Key(
            [mod],
            "m",
            _layout_cmd("maximize"),
            desc="Toggle window between minimum and maximum sizes",
        ),
        Key([mod, "shift"], "f", lazy.window.toggle_floating(), desc="Toggle floating"),
        # Unlike mod+j/k, these cycle the floating windows too, and raise the
        # one they focus so it is not left behind another float.
        Key(
            [mod],
            "Page_Down",
            lazy.group.next_window(),
            lazy.window.move_to_top(),
            desc="Focus and raise the next window, floating ones included",
        ),
        Key(
            [mod],
            "Page_Up",
            lazy.group.prev_window(),
            lazy.window.move_to_top(),
            desc="Focus and raise the previous window, floating ones included",
        ),
        Key(
            [mod, "shift"],
            "Page_Up",
            lazy.window.move_to_top(),
            desc="Bring window to the front",
        ),
        Key(
            [mod, "shift"],
            "Page_Down",
            lazy.window.move_to_bottom(),
            desc="Send window to the back",
        ),
        Key(
            [mod, "shift"],
            "m",
            lazy.window.toggle_fullscreen(),
            desc="Toggle fullscreen",
        ),
        Key(
            [mod, "shift"],
            "space",
            _layout_cmd("rotate"),
            _layout_cmd("flip"),
            desc="Switch which side main pane occupies (XmonadTall)",
        ),
        Key(
            [mod],
            "space",
            _layout_cmd("next"),
            desc="Switch window focus to other pane(s) of stack",
        ),
        Key(
            [mod, "control"],
            "Return",
            _layout_cmd("toggle_split"),
            desc="Toggle between split and unsplit sides of stack",
        ),
        Key(
            [mod, "control"],
            "j",
            _layout_cmd("section_up"),
            desc="Move up a section in treetab",
        ),
        Key(
            [mod, "control"],
            "k",
            _layout_cmd("section_down"),
            desc="Move down a section in treetab",
        ),
    ],
    GROUPS_SECTION: [],
    "Monitors": [
        # Qtile numbers screens in detection order, not by position.
        Key(
            [mod],
            "q",
            lazy.function(focus_primary_screen),
            desc="Keyboard focus to primary monitor",
        ),
        Key(
            [mod],
            "w",
            lazy.function(focus_screen_from_left, 0),
            desc="Keyboard focus to left monitor",
        ),
        Key(
            [mod],
            "e",
            lazy.function(focus_screen_from_left, 1),
            desc="Keyboard focus to second monitor from the left",
        ),
        Key(
            [mod],
            "r",
            lazy.function(focus_screen_from_left, 2),
            desc="Keyboard focus to third monitor from the left",
        ),
        Key([mod], "period", lazy.next_screen(), desc="Move focus to next monitor"),
        Key([mod], "comma", lazy.prev_screen(), desc="Move focus to previous monitor"),
    ],
    # Core launchers only: a broken launchers.toml must never take the
    # terminal or the app menus away. Every other app launcher lives in the
    # registry (see `_registry_launcher_keys`).
    LAUNCHERS_SECTION: [
        Key([mod], "Return", lazy.spawn("kitty"), desc="Launches My Terminal"),
        Key(
            [mod, "shift"],
            "Return",
            # rofi is a native Wayland client; dmenu only runs through XWayland.
            lazy.spawn("rofi -show run"),
            desc="Rofi Run Launcher",
        ),
        Key([], "Menu", lazy.spawn("rofi -show drun"), desc="Rofi App Launcher"),
        Key(
            [], "XF86Favorites", lazy.spawn("rofi -show drun"), desc="Rofi App Launcher"
        ),
        Key(
            [], "XF86HomePage", lazy.spawn("rofi -show drun"), desc="Rofi App Launcher"
        ),
        # Copilot key: the firmware sends Super+Shift+F23 (X keycode 201).
        # Qtile has no `XF86Assistant` keysym, so bind the raw keycode.
        Key(
            [mod, "shift"],
            201,
            lazy.spawn("rofi -show drun"),
            desc="Rofi App Launcher (Copilot key)",
        ),
        Key(
            ["control", "mod1"],
            "p",
            lazy.spawn([str(PASSWORDS_SCRIPT)]),
            desc="Bitwarden Passwords",
        ),
    ],
    SCRATCHPADS_SECTION: [
        *_dropdown_key(
            [mod],
            "masculine",
            "term",
            "Toggle floating dropdown terminal (key below Esc, es layout)",
        ),
        *_dropdown_key([], "XF86Calculator", "calc", "Toggle calculator scratchpad"),
        Key(
            [mod, "control"],
            "l",
            lazy.function(cycle_focused_dropdown, "grow", load_scratchpads),
            desc="Grow focused scratchpad (cycle size presets)",
        ),
        Key(
            [mod, "control"],
            "h",
            lazy.function(cycle_focused_dropdown, "shrink", load_scratchpads),
            desc="Shrink focused scratchpad (cycle size presets)",
        ),
    ],
    "Media, audio & brightness": [
        # OpenWhispr's own hotkey reads /dev/input without grabbing it, so the
        # key also reaches Qtile and the focused app (its Ctrl+Super default
        # collides with every mod+ctrl key). Qtile owns this key instead and
        # tells the running app to toggle. Qtile keys fire on press only, so
        # this is tap-to-toggle; hold-to-talk is not available.
        Key(
            [mod],
            "d",
            lazy.spawn(OPENWHISPR_TOGGLE),
            desc="Toggle OpenWhispr dictation",
        ),
        Key(
            [],
            "XF86AudioMute",
            lazy.spawn("pamixer --toggle-mute"),
            desc="Toggle Mute",
        ),
        Key(
            [],
            "XF86AudioLowerVolume",
            lazy.spawn("pamixer --decrease 2"),
            desc="Lower Volume",
        ),
        Key(
            [],
            "XF86AudioRaiseVolume",
            lazy.spawn("pamixer --increase 2"),
            desc="Raise Volume",
        ),
        Key([], "XF86AudioPlay", lazy.spawn("playerctl play-pause"), desc="Play/Pause"),
        Key([], "XF86AudioNext", lazy.spawn("playerctl next"), desc="Next Track"),
        Key(
            [], "XF86AudioPrev", lazy.spawn("playerctl previous"), desc="Previous Track"
        ),
        Key([], "XF86AudioStop", lazy.spawn("playerctl stop"), desc="Stop Playback"),
        Key(
            [],
            "XF86MonBrightnessUp",
            lazy.spawn("brightnessctl set +10%"),
            desc="Increase Brightness",
        ),
        Key(
            [],
            "XF86MonBrightnessDown",
            lazy.spawn("brightnessctl set 10%-"),
            desc="Decrease Brightness",
        ),
    ],
    PHONE_SECTION: [
        Key(
            [mod],
            "p",
            lazy.function(phone_toggle),
            desc="Toggle phone mirroring",
        ),
        Key(
            [mod, "shift"],
            "p",
            lazy.function(phone_pair_toggle),
            desc="Pair phone over Wi-Fi",
        ),
    ],
    "Screenshots": [
        Key(
            [mod, "shift"],
            "s",
            lazy.spawn([str(SCREENSHOT_SCRIPT), "region", palette.accent]),
            desc="Screenshot of a selected region",
        ),
        Key(
            [mod, "mod1"],
            "f",
            lazy.spawn([str(SCREENSHOT_SCRIPT), "full"]),
            desc="Screenshot of every monitor",
        ),
        Key(
            [mod, "mod1"],
            "s",
            lazy.spawn([str(RECORD_SCRIPT), palette.accent]),
            desc="Record a selected region, or stop the recording",
        ),
        Key(
            ["control"],
            "1",
            lazy.function(zoom_under_pointer),
            desc="Toggle a zoom of the monitor under the mouse (wooz)",
        ),
    ],
    "Session": [
        Key(
            [mod],
            "i",
            lazy.function(toggle_island),
            desc="Open or close the island's card (music, theme, notifications)",
        ),
        Key([mod, "shift"], "r", lazy.reload_config(), desc="Reload Qtile"),
        Key([mod, "shift"], "q", lazy.shutdown(), desc="Shutdown Qtile"),
        Key(
            ["control", "mod1"],
            "l",
            lazy.spawn("swaylock -f -u -c 000000"),
            desc="Lock screen",
        ),
        Key(
            [mod],
            "F1",
            lazy.function(show_cheatsheet),
            desc="Show this keybinding cheat sheet",
        ),
    ],
}


def _hard_coded_keys() -> list[Key]:
    """Every `Key` in `key_sections`, flattened in order."""
    return [key for section in key_sections.values() for key in section]


def _combo(key: Key) -> tuple[frozenset[str], str]:
    # Lowercased, as Qtile looks keysyms up: `S` and `s` are the same grab.
    return (frozenset(key.modifiers), str(key.key).lower())


@functools.cache
def _registry_launcher_keys() -> list[Key]:
    """One `Key` per free combo of each `launchers.toml` entry. Built once,
    after `modules.groups` filled its section, so the hard-coded keys (which
    always win) and the scratchpad chord leader are all known as taken."""
    try:
        taken = {_combo(key) for key in _hard_coded_keys()}
        taken.add((frozenset([mod]), SCRATCHPAD_LEADER))
        return [
            Key(
                list(combo.modifiers), combo.key, lazy.spawn(app.command), desc=app.desc
            )
            for app in bindable_launchers(load_launchers(mod), taken, keysyms)
            for combo in app.combos
        ]
    except Exception:
        # Never let a bad registry entry take down the whole config.
        logger.exception("launcher registry: failed to build the launcher keys")
        return []


def top_level_keys() -> list[Key]:
    """Every top-level `Key`: the hard-coded ones, then the registry's."""
    return [*_hard_coded_keys(), *_registry_launcher_keys()]


def _scratchpad_chord() -> KeyChord | None:
    """`Super+s` chord generated from the scratchpad registry. Built after
    every top-level key exists so the leader collision check sees them all."""
    taken = {_combo(k) for k in top_level_keys()}
    return build_scratchpad_chord(
        load_scratchpads(),
        taken,
        [mod],
        SCRATCHPAD_LEADER,
        make_key=Key,
        make_chord=KeyChord,
        make_action=lambda name: lazy.group["scratchpad"].dropdown_toggle(name),
    )


@functools.cache
def _safe_scratchpad_chord() -> KeyChord | None:
    """The chord, built once so `init_keys` and `cheatsheet_sections` share
    it (and a taken leader is logged once)."""
    try:
        return _scratchpad_chord()
    except Exception:
        # Never let a bad registry entry take down the whole config.
        logger.exception("scratchpad chord: failed to build, skipping Super+s chord")
        return None


PASSTHROUGH_SECTION = "Session"


@functools.cache
def _passthrough_chord() -> KeyChord:
    """`Super+F12` hands the keyboard to the focused window until pressed again.

    Under Wayland Qtile grabs Super and Alt+Tab before an Xwayland app such as
    VMware sees them (Qtile has no xwayland-keyboard-grab). In a KeyChord mode
    Qtile only grabs the chord's own keys, so everything else reaches the
    window. KeyChord appends an Escape that leaves the mode and swallows the
    key; it is dropped so the VM gets Escape too. Built once so `init_keys`
    and `cheatsheet_sections` share it.
    """
    chord = KeyChord(
        [mod],
        "F12",
        [Key([mod], "F12", lazy.ungrab_chord(), desc="Leave passthrough mode")],
        mode=True,
        name="passthrough",
        desc="Passthrough mode: every key goes to the window (VMware)",
    )
    chord.submappings = [key for key in chord.submappings if key.key != "Escape"]
    return chord


def init_keys() -> list[Key | KeyChord]:
    all_keys: list[Key | KeyChord] = [*top_level_keys(), _passthrough_chord()]
    chord = _safe_scratchpad_chord()
    if chord is not None:
        all_keys.append(chord)
    return all_keys


def cheatsheet_sections() -> list[tuple[str, list[Key | KeyChord]]]:
    """`key_sections` with the registry launchers and the scratchpad chord
    appended to their sections: the input of `utils.cheatsheet`."""
    chord = _safe_scratchpad_chord()
    sections: list[tuple[str, list[Key | KeyChord]]] = []
    for title, bindings in key_sections.items():
        merged: list[Key | KeyChord] = [*bindings]
        if title == LAUNCHERS_SECTION:
            merged.extend(_registry_launcher_keys())
        if title == SCRATCHPADS_SECTION and chord is not None:
            merged.append(chord)
        if title == PASSTHROUGH_SECTION:
            merged.append(_passthrough_chord())
        sections.append((title, merged))
    return sections
