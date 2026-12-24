"""Desktop themes: the theme files, the saved choice and the active palette.

A theme is one TOML file, ``themes/<key>.toml``, or ``themes.local/<key>.toml``
for a personal one (gitignored; it replaces a shipped theme with the same
file name; ``$QTILE_THEMES_LOCAL_DIR`` moves that directory). It has a
``name``, a ``default_mode`` and a table per mode it offers, ``[light]``
and/or ``[dark]``, holding every ``Palette`` role. A mode may add a
``[<mode>.desktop]`` table naming the GTK, icon, cursor and Kvantum themes
to switch to; a theme without one leaves the desktop themes alone. A
``[<mode>.wallpaper]`` table gives the wallpaper: ``top``, ``bottom`` and
three ``glow`` colours for a generated one (see ``utils.wallpaper``), or
``image`` for a picture of your own. Without one the screen is ``screen_bg``.

The choice of theme and mode is saved in ``$XDG_STATE_HOME/qtile/theme.json``.

Like the other registries, this module MUST NOT import ``libqtile`` and the
config-time entry point MUST NOT raise: a broken file is skipped with a
warning, and with no usable theme Qtile gets ``CLASSIC``.
"""

import json
import logging
import os
import re
import tempfile
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from .palette import CLASSIC, Palette

# The "libqtile" logger by name, so messages reach qtile.log without
# importing libqtile (see utils.toml_registry).
logger = logging.getLogger("libqtile")

_REPO = Path(__file__).resolve().parents[2]
SHIPPED_DIR = _REPO / "themes"
# Moves the personal themes directory (the tests point it at a scratch one).
LOCAL_DIR_ENV = "QTILE_THEMES_LOCAL_DIR"
DEFAULT_THEME = "nord"
MODES = ("light", "dark")

_ROLES = tuple(f.name for f in fields(Palette))
# The alert colour of a theme that gives none, by the shade of its bar.
ALERT_ON_DARK = "#FF6B6B"
ALERT_ON_LIGHT = "#C4271F"
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


@dataclass(frozen=True, slots=True)
class Desktop:
    gtk_theme: str
    icon_theme: str
    cursor_theme: str
    kvantum_theme: str


_DESKTOP_KEYS = tuple(f.name for f in fields(Desktop))
# The glow colours of a generated wallpaper: utils.wallpaper draws one glow
# shape per colour, so the two must change together.
GLOW_COUNT = 3


@dataclass(frozen=True, slots=True)
class Wallpaper:
    """A generated wallpaper (top, bottom, glow) or a picture (image)."""

    top: str = ""
    bottom: str = ""
    glow: tuple[str, ...] = ()
    # A path to an image file; "~" is expanded where it is used.
    image: str | None = None


@dataclass(frozen=True, slots=True)
class Theme:
    key: str
    name: str
    default_mode: str
    # The modes the theme offers, in MODES order.
    modes: tuple[str, ...]
    palettes: dict[str, Palette]
    desktops: dict[str, Desktop]
    wallpapers: dict[str, Wallpaper]


@dataclass(frozen=True, slots=True)
class Choice:
    theme: str
    # None: the theme's default mode.
    mode: str | None


@dataclass(frozen=True, slots=True)
class Resolved:
    theme: Theme
    mode: str
    palette: Palette


# --- contrast ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ContrastRule:
    foreground: str
    background: str
    minimum: float


@dataclass(frozen=True, slots=True)
class ContrastProblem:
    foreground: str
    background: str
    ratio: float
    minimum: float


# WCAG ratios: 7:1 for the bar's values, 4.5:1 for other text (the window
# title, the muted labels and the key chord, which is
# prompt_text on surface) and 3:1 for graphics: the workspace pill on the bar,
# the icon on it and the focused borders against the screen.
CONTRAST_RULES = (
    ContrastRule("text", "bg", 7.0),
    ContrastRule("title", "bg", 4.5),
    ContrastRule("muted", "bg", 4.5),
    ContrastRule("accent", "bg", 3.0),
    ContrastRule("on_accent", "accent", 3.0),
    ContrastRule("alert", "bg", 4.5),
    ContrastRule("prompt_text", "surface", 4.5),
    ContrastRule("accent", "screen_bg", 3.0),
    ContrastRule("floating", "screen_bg", 3.0),
    ContrastRule("tree_active_fg", "tree_active_bg", 4.5),
    ContrastRule("tree_inactive_fg", "tree_inactive_bg", 4.5),
    ContrastRule("tree_inactive_fg", "tree_bg", 4.5),
)


def _luminance(colour: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two ``#RRGGBB`` colours, from 1 to 21."""
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def detail_colour(palette: Palette) -> str:
    """Secondary text on ``surface``: muted, or text where muted is too dim."""
    readable = contrast(palette.muted, palette.surface) >= 4.5
    return palette.muted if readable else palette.text


def is_dark(colour: str) -> bool:
    """Whether white reads better than black on ``colour``."""
    return contrast(colour, "#FFFFFF") > contrast(colour, "#000000")


def contrast_problems(palette: Palette) -> list[ContrastProblem]:
    """The CONTRAST_RULES the palette breaks, in rule order."""
    problems = []
    for rule in CONTRAST_RULES:
        ratio = contrast(
            getattr(palette, rule.foreground), getattr(palette, rule.background)
        )
        if ratio < rule.minimum:
            problems.append(
                ContrastProblem(rule.foreground, rule.background, ratio, rule.minimum)
            )
    return problems


# --- theme files -------------------------------------------------------------


class ThemeError(ValueError):
    """A theme file that cannot be used, with the reason."""


def _string(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ThemeError(f"'{key}' must be a non-empty string")
    return value


def _palette(mode: str, table: Any) -> Palette:
    if not isinstance(table, dict):
        raise ThemeError(f"[{mode}] must be a table")
    unknown = sorted(set(table) - set(_ROLES) - {"desktop", "wallpaper"})
    if unknown:
        raise ThemeError(f"[{mode}] has unknown key '{unknown[0]}'")
    colours = dict(table)
    for role in _ROLES:
        if role == "alert" and role not in table:
            # The bar's colour was checked before it: bg is the first role.
            colours[role] = ALERT_ON_DARK if is_dark(table["bg"]) else ALERT_ON_LIGHT
            continue
        if role == "floating" and role not in table:
            # Checked before it too: accent is an earlier role.
            colours[role] = table["accent"]
            continue
        if role not in table:
            raise ThemeError(f"[{mode}] is missing colour '{role}'")
        value = table[role]
        if not isinstance(value, str) or not _HEX.fullmatch(value):
            raise ThemeError(f"[{mode}] '{role}' is not a #RRGGBB colour: {value!r}")
    return Palette(**{role: colours[role] for role in _ROLES})


def _desktop(mode: str, table: Any) -> Desktop:
    if not isinstance(table, dict):
        raise ThemeError(f"[{mode}.desktop] must be a table")
    unknown = sorted(set(table) - set(_DESKTOP_KEYS))
    if unknown:
        raise ThemeError(f"[{mode}.desktop] has unknown key '{unknown[0]}'")
    for key in _DESKTOP_KEYS:
        if key not in table:
            raise ThemeError(f"[{mode}.desktop] is missing '{key}'")
    return Desktop(**{key: _string(table, key) for key in _DESKTOP_KEYS})


def _wallpaper(mode: str, table: Any) -> Wallpaper:
    where = f"[{mode}.wallpaper]"
    if not isinstance(table, dict):
        raise ThemeError(f"{where} must be a table")
    unknown = sorted(set(table) - {"top", "bottom", "glow", "image"})
    if unknown:
        raise ThemeError(f"{where} has unknown key '{unknown[0]}'")
    if "image" in table:
        if len(table) > 1:
            raise ThemeError(
                f"{where} has either 'image' or 'top', 'bottom' and 'glow'"
            )
        return Wallpaper(image=_string(table, "image"))
    for key in ("top", "bottom", "glow"):
        if key not in table:
            raise ThemeError(f"{where} is missing '{key}'")
    for key in ("top", "bottom"):
        value = table[key]
        if not isinstance(value, str) or not _HEX.fullmatch(value):
            raise ThemeError(f"{where} '{key}' is not a #RRGGBB colour: {value!r}")
    glow = table["glow"]
    if (
        not isinstance(glow, list)
        or len(glow) != GLOW_COUNT
        or not all(isinstance(c, str) and _HEX.fullmatch(c) for c in glow)
    ):
        raise ThemeError(f"{where} 'glow' must be {GLOW_COUNT} #RRGGBB colours")
    return Wallpaper(top=table["top"], bottom=table["bottom"], glow=tuple(glow))


def parse_theme(key: str, data: dict[str, Any]) -> Theme:
    """Build a Theme from a parsed theme file; raises ThemeError."""
    unknown = sorted(set(data) - {"name", "default_mode", *MODES})
    if unknown:
        raise ThemeError(f"unknown key '{unknown[0]}'")
    name = _string(data, "name")
    modes = tuple(m for m in MODES if m in data)
    if not modes:
        raise ThemeError("no light or dark mode: add a [light] or [dark] table")
    default_mode = data.get("default_mode")
    if default_mode not in modes:
        raise ThemeError(
            f"default_mode must be one of the modes it offers {list(modes)}, "
            f"not {default_mode!r}"
        )
    palettes = {m: _palette(m, data[m]) for m in modes}
    desktops = {
        m: _desktop(m, data[m]["desktop"]) for m in modes if "desktop" in data[m]
    }
    wallpapers = {
        m: _wallpaper(m, data[m]["wallpaper"]) for m in modes if "wallpaper" in data[m]
    }
    return Theme(key, name, default_mode, modes, palettes, desktops, wallpapers)


def _load_file(path: Path, *, check_contrast: bool) -> Theme | None:
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
        theme = parse_theme(path.stem, data)
    except tomllib.TOMLDecodeError as error:
        logger.warning("theme: %s has invalid TOML, skipping: %s", path, error)
        return None
    except ThemeError as error:
        logger.warning("theme: %s skipped: %s", path, error)
        return None
    except Exception:
        logger.exception("theme: unexpected error reading %s, skipping", path)
        return None
    if not check_contrast:
        return theme
    for mode in theme.modes:
        for problem in contrast_problems(theme.palettes[mode]):
            logger.warning(
                "theme: %s [%s]: %s on %s is %.2f:1, below %.1f:1",
                path,
                mode,
                problem.foreground,
                problem.background,
                problem.ratio,
                problem.minimum,
            )
    return theme


def theme_dirs() -> tuple[Path, Path]:
    """The shipped themes, then the personal ones that can replace them."""
    local = os.environ.get(LOCAL_DIR_ENV, "").strip()
    if not local:
        return SHIPPED_DIR, _REPO / "themes.local"
    try:
        directory = Path(local).expanduser()
    except RuntimeError:
        # "~someone" for a user this system does not know.
        directory = Path(local)
    if not directory.is_dir():
        logger.warning("theme: %s=%s is not a directory", LOCAL_DIR_ENV, directory)
    return SHIPPED_DIR, directory


def load_themes(*dirs: Path) -> dict[str, Theme]:
    """Every usable theme in the directories, keyed by file name.

    A later directory replaces a theme of the same name from an earlier one.
    Never raises: a missing directory or a broken file adds nothing. Low
    contrast is logged for themes outside the repo's own directory, whose
    themes the test suite checks.
    """
    themes: dict[str, Theme] = {}
    for directory in dirs:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.toml")):
            theme = _load_file(path, check_contrast=directory != SHIPPED_DIR)
            if theme is not None:
                themes[theme.key] = theme
    return themes


# --- the saved choice --------------------------------------------------------


def state_path() -> Path:
    """``$XDG_STATE_HOME/qtile/theme.json``, defaulting to ``~/.local/state``."""
    state_home = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "qtile" / "theme.json"


def read_choice(path: Path | None = None) -> Choice:
    """The saved choice, or the default theme when there is none to use."""
    path = path or state_path()
    default = Choice(DEFAULT_THEME, None)
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except Exception as error:
        logger.warning(
            "theme: cannot read %s, using %s: %s", path, DEFAULT_THEME, error
        )
        return default
    theme = data.get("theme") if isinstance(data, dict) else None
    mode = data.get("mode") if isinstance(data, dict) else None
    if (
        not isinstance(theme, str)
        or not theme
        or (mode is not None and mode not in MODES)
    ):
        logger.warning("theme: %s holds no valid choice, using %s", path, DEFAULT_THEME)
        return default
    return Choice(theme, mode)


def save_choice(choice: Choice, path: Path | None = None) -> None:
    """Save the choice, replacing the file in one step."""
    path = path or state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".theme-", suffix=".tmp")
    temporary = Path(name)
    try:
        # A full disk usually fails on close, when the small buffer is flushed.
        with os.fdopen(fd, "w") as handle:
            json.dump({"theme": choice.theme, "mode": choice.mode}, handle)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# --- the active palette ------------------------------------------------------


def resolve(themes: dict[str, Theme], choice: Choice) -> Resolved:
    """The theme and mode to use for a choice, falling back with a warning.

    Raises KeyError when neither the chosen theme nor the default exists.
    """
    theme = themes.get(choice.theme)
    if theme is None:
        logger.warning("theme: no theme %r, using %s", choice.theme, DEFAULT_THEME)
        theme = themes[DEFAULT_THEME]
    mode = choice.mode or theme.default_mode
    if mode not in theme.modes:
        logger.warning(
            "theme: %s has no %s mode, using %s", theme.key, mode, theme.default_mode
        )
        mode = theme.default_mode
    return Resolved(theme, mode, theme.palettes[mode])


def active_palette() -> Palette:
    """The palette of the saved theme and mode. Never raises."""
    return active_look()[0]


def active_look() -> tuple[Palette, Desktop | None]:
    """Palette and desktop themes of the saved theme and mode. Never raises.

    The desktop is None for a theme that leaves the GTK, icon and cursor
    themes alone, and when no theme file can be used.
    """
    palette, desktop, _wallpaper = active_style()
    return palette, desktop


def active_wallpaper() -> Wallpaper | None:
    """The wallpaper of the saved theme and mode, if it has one. Never raises."""
    return active_style()[2]


def active_style() -> tuple[Palette, Desktop | None, Wallpaper | None]:
    """Palette, desktop themes and wallpaper, from one read of the theme files.

    Never raises; with no usable theme it is the classic palette and nothing
    else.
    """
    return style_of(active_theme())


def style_of(
    chosen: Resolved | None,
) -> tuple[Palette, Desktop | None, Wallpaper | None]:
    """What ``active_style`` gives, for an already read theme."""
    if chosen is None:
        return CLASSIC, None, None
    return (
        chosen.palette,
        chosen.theme.desktops.get(chosen.mode),
        chosen.theme.wallpapers.get(chosen.mode),
    )


def active_theme() -> Resolved | None:
    """The saved theme and mode, or None for the classic palette. Never raises."""
    try:
        dirs = theme_dirs()
        themes = load_themes(*dirs)
        choice = read_choice()
        if choice.theme not in themes and DEFAULT_THEME not in themes:
            logger.warning(
                "theme: neither %r nor %s is in %s, using the classic palette",
                choice.theme,
                DEFAULT_THEME,
                ", ".join(str(d) for d in dirs),
            )
            return None
        return resolve(themes, choice)
    except Exception:
        logger.exception("theme: cannot pick a theme, using the classic palette")
        return None
