import logging
import os
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from utils.desktop_theme import installed
from utils.themes import Wallpaper, active_theme, style_of

# Same logger object qtile configures, without importing libqtile.
logger = logging.getLogger("libqtile")

# Mod key settings
mod = "mod4"  # Sets mod key to SUPER/WINDOWS

# Scratchpad (floating dropdown) apps are declared in `scratchpads.toml` /
# `scratchpads.local.toml` and loaded via `utils.scratchpads.load_scratchpads()`
# — see `modules/groups.py`. Nothing scratchpad-specific lives here anymore.

# Environment variables from .env file.
# Resolve the path relative to this file (repo root) so the config loads
# regardless of the working directory Qtile is launched from.
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
config = dotenv_values(ENV_FILE)
for key, value in config.items():
    # A bare `KEY` line has no value (None); exporting it would set the string "None".
    if value is not None:
        os.environ[key] = value

# Bar widgets open their tools in kitty: under Wayland `--class` sets the app_id
# that the floating rule in config.py matches. qterminal cannot set a title or
# class there (its -name/-title are xcb options), so the terminal is fixed.
POPUP_WM_CLASS = "virtual-shell"

if os.environ.get("QTILE_TERMINAL", "").strip():
    logger.warning(
        "settings: QTILE_TERMINAL is ignored; bar popups always open in kitty "
        "(remove it from .env)"
    )


def popup_terminal(command: str) -> str:
    """Command line that runs ``command`` in a floating kitty popup."""
    return f"kitty --class {POPUP_WM_CLASS} -e {command}"


# The desktop's colours, by role, from the saved theme (see utils/themes), the
# GTK, icon and cursor themes that match them and its wallpaper (both None for
# classic). One read of the theme files, so a broken one is logged once.
theme = active_theme()
palette, desktop, wallpaper = style_of(theme)

# The user's own picture replaces the wallpaper of every theme and mode.
_own_wallpaper = os.environ.get("QTILE_WALLPAPER", "").strip()
if _own_wallpaper:
    wallpaper = Wallpaper(image=_own_wallpaper)

# Qtile's own pointer follows the theme's cursor when it is installed; None
# keeps Qtile's default. Qtile applies it on every start and config reload.
cursor_theme = (
    desktop.cursor_theme
    if desktop is not None and installed("cursor", desktop.cursor_theme)
    else None
)

# Layout theme settings
layout_theme: dict[str, Any] = {
    "border_width": 2,
    "margin": 6,
    "border_focus": palette.accent,
    "border_normal": palette.border_normal,
}
# The windows that float take the same border in a colour of their own.
floating_theme: dict[str, Any] = {**layout_theme, "border_focus": palette.floating}

# Widget defaults
# No background: widgets show the bar, which is slightly see-through.
widget_defaults = {
    "font": "Inter Medium",
    "fontsize": 13,
    "padding": 0,
}

extension_defaults = widget_defaults.copy()
