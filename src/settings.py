import logging
import os
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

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


# Layout theme settings
layout_theme: dict[str, Any] = {
    "border_width": 2,
    "margin": 6,
    "border_focus": "#117af0",
    "border_normal": "#1D2330",
}

# Color schemes
colors = [
    ["#000000", "#000000"],  # panel background
    ["#434758", "#434758"],  # background for current screen tab
    ["#ffffff", "#ffffff"],  # font color for group names
    ["#80b2ea", "#80b2ea"],  # border line color for current tab
    ["#6441a5", "#6441a5"],  # border line color for other tab and odd widgets
    ["#668bd7", "#668bd7"],  # color for the even widgets
    ["#117af0", "#117af0"],  # window name
]

colors2 = [
    ["#114ef0", "#114ef0"],  # panel background
    ["#d8f011", "#d8f011"],  # background for current screen tab
    ["#11f018", "#11f018"],  # font color for group names
    ["#11f08e", "#11f08e"],  # border line color for current tab
    ["#11dff0", "#11dff0"],  # border line color for other tab and odd widgets
    ["#11c1f0", "#11c1f0"],  # color for the even widgets
    ["#117af0", "#117af0"],  # window name
]

# Widget defaults
widget_defaults = {
    "font": "CaskaydiaCove Nerd Font",
    "fontsize": 12,
    "padding": 0,
    "background": colors[2],
}

extension_defaults = widget_defaults.copy()
