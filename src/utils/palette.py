"""The desktop's colours, by what they are used for.

Every colour the bar, the window borders and the screens use comes from one
``Palette``. A theme file (``themes/*.toml``) gives one palette per mode;
``CLASSIC`` keeps this config's black bar and blue accent, and is the palette
Qtile falls back to when no theme can be loaded.

Every value is a ``#RRGGBB`` colour.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    # The bar, drawn slightly see-through.
    bg: str
    # Background of the key chord.
    surface: str
    # Values on the bar: the widgets' text and this screen's group icon.
    text: str
    # Secondary marks: the icon before each value, the other groups' chips
    # and the layout name.
    muted: str
    # The line under the bar and the one before the tray.
    line: str
    # Name of the focused window.
    title: str
    # The focused screen's group pill, an alerting group's chip and the
    # focused window's border while it is tiled, and the region selected for a
    # capture.
    accent: str
    # The icon on the accent pill.
    on_accent: str
    # The focused window's border while it floats: dialogs, scratchpads and any
    # window you float. A theme may leave it out and take its accent.
    floating: str
    # A temperature over its limit and a TreeTab tab that wants attention. A theme
    # may leave it out (see themes.ALERT_ON_DARK).
    alert: str
    # Text of the key chord.
    prompt_text: str
    # Border of the windows without focus.
    border_normal: str
    # What each screen paints under its windows.
    screen_bg: str
    # The TreeTab layout's tab panel; its section titles take tree_inactive_fg.
    tree_bg: str
    tree_active_bg: str
    tree_active_fg: str
    tree_inactive_bg: str
    tree_inactive_fg: str


CLASSIC = Palette(
    bg="#000000",
    surface="#434758",
    text="#ffffff",
    muted="#a0a0a0",
    line="#434758",
    title="#117af0",
    accent="#117af0",
    on_accent="#ffffff",
    floating="#90C435",
    alert="#FF6B6B",
    prompt_text="#80b2ea",
    border_normal="#1D2330",
    screen_bg="#000000",
    tree_bg="#141414",
    tree_active_bg="#90C435",
    tree_active_fg="#000000",
    tree_inactive_bg="#384323",
    tree_inactive_fg="#a0a0a0",
)
