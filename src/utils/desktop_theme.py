"""Carry a theme beyond the bar: kitty, mako, rofi, GTK and Qt.

Each app keeps its own config; this module only writes files of its own that
those configs include (``qtile-theme.conf`` for kitty, ``qtile-theme`` for
mako, the ``qtile`` rofi theme), changes only the theme line of Kvantum's
config, and plans the ``gsettings`` calls for GTK. A GTK, icon, cursor or
Kvantum theme that is not installed is skipped, since naming a missing theme
breaks the apps' look.

Like ``utils.themes``, it does not import libqtile, so a command can use it
outside Qtile.
"""

import logging
import os
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .palette import Palette
from .themes import Desktop

logger = logging.getLogger("libqtile")

# Terminal colours 1-6 (red, green, yellow, blue, magenta, cyan), repeated for
# the bright ones: bright on a dark background, deep on a light one, each at
# least 4.5:1 against the shipped themes' backgrounds.
_ANSI = {
    "dark": ("#FF6B6B", "#5FD38D", "#F2C94C", "#6CB4FF", "#D08CF5", "#5ED4E6"),
    "light": ("#C4271F", "#1E7A3D", "#8A5A00", "#1F5FC4", "#8A3BBF", "#0B6E7A"),
}
# "White" text on a light background. White would vanish on it, and programs
# that keep to the terminal's colours write secondary text in it.
_WHITE_ON_LIGHT = "#606775"

_INTERFACE = ("gsettings", "set", "org.gnome.desktop.interface")


@dataclass(frozen=True, slots=True)
class GeneratedFile:
    path: Path
    text: str


@dataclass(frozen=True, slots=True)
class Plan:
    files: tuple[GeneratedFile, ...]
    commands: tuple[tuple[str, ...], ...]
    # What was left out because it is not installed, for the user to read.
    skipped: tuple[str, ...]


def kitty_colours(palette: Palette, mode: str) -> str:
    """kitty colour options, for ``include qtile-theme.conf`` in kitty.conf."""
    dark = mode == "dark"
    ansi = _ANSI["dark" if dark else "light"]
    black, white = (
        (palette.line, palette.text) if dark else (palette.text, _WHITE_ON_LIGHT)
    )
    colours = {
        "background": palette.bg,
        "foreground": palette.text,
        "cursor": palette.accent,
        "cursor_text_color": palette.on_accent,
        "selection_background": palette.accent,
        "selection_foreground": palette.on_accent,
        "url_color": palette.accent,
        "active_border_color": palette.accent,
        "inactive_border_color": palette.line,
        "tab_bar_background": palette.bg,
        "active_tab_background": palette.accent,
        "active_tab_foreground": palette.on_accent,
        "inactive_tab_background": palette.surface,
        "inactive_tab_foreground": palette.muted,
        "color0": black,
        "color8": palette.muted,
        "color7": white,
        "color15": white,
    }
    for index, colour in enumerate(ansi, start=1):
        colours[f"color{index}"] = colour
        colours[f"color{index + 8}"] = colour
    lines = [f"{name} {value}" for name, value in colours.items()]
    return "# Written by tools/theme.py; changes are lost.\n" + "\n".join(lines) + "\n"


def mako_colours(palette: Palette) -> str:
    """Global mako options, for ``include=~/.config/mako/qtile-theme``.

    Written to ``mako_theme_path()``.

    No ``[criteria]`` section: the include sits at the top of the user's
    config, and a section here would capture the global options after it.
    """
    options = {
        "font": "Inter 11",
        "background-color": palette.surface,
        "text-color": palette.text,
        "border-color": palette.line,
        "border-size": "1",
        "border-radius": "12",
        "progress-color": f"over {palette.accent}",
    }
    lines = [f"{name}={value}" for name, value in options.items()]
    return "# Written by tools/theme.py; changes are lost.\n" + "\n".join(lines) + "\n"


def rofi_theme(palette: Palette) -> str:
    """A rofi theme, used with ``@theme "qtile"`` in config.rasi."""
    return f"""/* Written by tools/theme.py; changes are lost. */
* {{
    bg: {palette.bg};
    surface: {palette.surface};
    fg: {palette.text};
    muted: {palette.muted};
    line: {palette.line};
    accent: {palette.accent};
    on-accent: {palette.on_accent};
    font: "Inter 12";
    background-color: transparent;
    text-color: @fg;
}}
window {{
    width: 640px;
    padding: 12px;
    border: 1px;
    border-color: @line;
    border-radius: 12px;
    background-color: @bg;
}}
inputbar {{
    children: [prompt, entry];
    spacing: 8px;
    padding: 8px 10px;
    border-radius: 8px;
    background-color: @surface;
}}
prompt {{
    text-color: @muted;
}}
listview {{
    lines: 8;
    spacing: 2px;
    margin: 8px 0 0 0;
}}
element {{
    padding: 6px 10px;
    spacing: 8px;
    border-radius: 8px;
}}
element selected {{
    background-color: @accent;
    text-color: @on-accent;
}}
element-text, element-icon {{
    background-color: inherit;
    text-color: inherit;
}}
"""


def kvantum_config(theme: str, existing: str = "") -> str:
    """Kvantum's config with ``theme`` chosen; the rest of ``existing`` stays.

    kvantummanager keeps per-application themes in the same file, so only the
    ``theme=`` line of ``[General]`` changes.
    """
    lines = existing.splitlines()
    try:
        start = lines.index("[General]")
    except ValueError:
        rest = f"\n{existing}" if existing else ""
        return f"[General]\ntheme={theme}\n{rest}"
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("[")),
        len(lines),
    )
    for i in range(start + 1, end):
        if lines[i].startswith("theme="):
            lines[i] = f"theme={theme}"
            break
    else:
        lines.insert(start + 1, f"theme={theme}")
    return "\n".join(lines) + "\n"


def _home() -> Path:
    return Path.home()


def _xdg(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value and Path(value).is_absolute() else default


def _data_dirs() -> list[Path]:
    home = _xdg("XDG_DATA_HOME", _home() / ".local" / "share")
    system = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [home, *(Path(d) for d in system.split(":") if d)]


def mako_theme_path() -> Path:
    """Where mako's colours go: the path the shipped mako config includes.

    mako's include takes only ``~/`` or absolute paths, so this file stays in
    ``~/.config`` even when ``XDG_CONFIG_HOME`` moves the other configs.
    """
    return _home() / ".config" / "mako" / "qtile-theme"


def config_home() -> Path:
    """``$XDG_CONFIG_HOME``, or ``~/.config`` when it is unset or relative."""
    return _xdg("XDG_CONFIG_HOME", _home() / ".config")


def installed(kind: str, name: str) -> bool:
    """Whether a GTK, icon, cursor or Kvantum theme called ``name`` exists."""
    if kind == "gtk":
        roots = [_home() / ".themes", *(d / "themes" for d in _data_dirs())]
        return any((root / name / "gtk-3.0").is_dir() for root in roots)
    if kind == "kvantum":
        roots = [config_home() / "Kvantum", *(d / "Kvantum" for d in _data_dirs())]
        # A dark variant may sit in its base theme's directory, as MacTahoe's
        # MacTahoeDark.kvconfig does in MacTahoe/.
        folders = [name]
        if name.endswith("Dark"):
            folders.append(name.removesuffix("Dark"))
        return any(
            (root / folder / f"{name}.kvconfig").is_file()
            for root in roots
            for folder in folders
        )
    roots = [_home() / ".icons", *(d / "icons" for d in _data_dirs())]
    if kind == "cursor":
        return any((root / name / "cursors").is_dir() for root in roots)
    return any((root / name / "index.theme").is_file() for root in roots)


def plan(
    palette: Palette,
    desktop: Desktop | None,
    mode: str,
    config_home: Path,
    is_installed: Callable[[str, str], bool] = installed,
) -> Plan:
    """The files to write and the commands to run for a theme and mode."""
    files = [
        GeneratedFile(
            config_home / "kitty" / "qtile-theme.conf", kitty_colours(palette, mode)
        ),
        GeneratedFile(mako_theme_path(), mako_colours(palette)),
        GeneratedFile(
            config_home / "rofi" / "themes" / "qtile.rasi", rofi_theme(palette)
        ),
    ]
    commands: list[tuple[str, ...]] = []
    skipped: list[str] = []
    if desktop is None:
        # A theme without desktop themes (classic) leaves GTK and Qt alone.
        return Plan(tuple(files), (), ())

    scheme = "prefer-dark" if mode == "dark" else "prefer-light"
    commands.append((*_INTERFACE, "color-scheme", scheme))
    for kind, key, label, name in (
        ("gtk", "gtk-theme", "GTK theme", desktop.gtk_theme),
        ("icons", "icon-theme", "icon theme", desktop.icon_theme),
        ("cursor", "cursor-theme", "cursor theme", desktop.cursor_theme),
    ):
        if is_installed(kind, name):
            commands.append((*_INTERFACE, key, name))
        else:
            skipped.append(f"{label} {name}")
    if is_installed("kvantum", desktop.kvantum_theme):
        kvantum = config_home / "Kvantum" / "kvantum.kvconfig"
        try:
            existing = kvantum.read_text()
        except OSError:
            existing = ""
        files.append(
            GeneratedFile(kvantum, kvantum_config(desktop.kvantum_theme, existing))
        )
    else:
        skipped.append(f"Kvantum theme {desktop.kvantum_theme}")
    return Plan(tuple(files), tuple(commands), tuple(skipped))


def _write(path: Path, text: str) -> None:
    """Replace ``path`` in one step, so an app never reads half a file.

    A symlink (a config kept in a dotfiles repo) stays: its target is replaced.
    """
    if path.is_symlink():
        path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def run_command(argv: Sequence[str]) -> bool:
    """Run a command quietly; True when it exits 0."""
    try:
        result = subprocess.run(
            list(argv), capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning("theme: %s failed: %s", argv[0], error)
        return False
    if result.returncode != 0:
        logger.warning(
            "theme: %s exited %s: %s",
            " ".join(argv),
            result.returncode,
            result.stderr.strip(),
        )
    return result.returncode == 0


def apply(
    plan: Plan, run: Callable[[tuple[str, ...]], bool] = run_command
) -> list[str]:
    """Write the plan's files and run its commands; what failed, as messages.

    One failure does not stop the rest.
    """
    failures = []
    for generated in plan.files:
        try:
            _write(generated.path, generated.text)
        except OSError as error:
            failures.append(f"cannot write {generated.path}: {error}")
    for argv in plan.commands:
        if not run(argv):
            failures.append(f"{' '.join(argv)} failed")
    return failures
