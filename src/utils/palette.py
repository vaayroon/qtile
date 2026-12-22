"""The desktop's colours, by what they are used for.

Every colour the bar, the window borders and the screens use comes from one
``Palette``. A theme file (``themes/*.toml``) gives one palette per mode;
``CLASSIC`` is the look this config has always had, and the palette Qtile
falls back to when no theme can be loaded.

Every value is a ``#RRGGBB`` colour.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    # Bar background behind the groups, the window name and the layout.
    bg: str
    # Background of the prompt.
    surface: str
    # Group icons, separators and the current layout name.
    text: str
    # Name of the focused window.
    title: str
    # The focused screen's group block and the focused window's border.
    accent: str
    # Icons of the groups shown on a screen: on the accent block, on the
    # other_screen block and on the bar (GroupBox block_highlight_text_color).
    on_accent: str
    # Background of the key chord block (its text is on_segment).
    accent_soft: str
    # Text typed in the prompt.
    prompt_text: str
    # Text on coloured blocks: the powerline segments and the key chord.
    on_segment: str
    # Powerline segment backgrounds, alternating from the first one.
    segment_even: str
    segment_odd: str
    # Block behind a group shown on another screen.
    other_screen: str
    # Background of a widget that sets none.
    widget_bg: str
    # Border of the windows without focus.
    border_normal: str
    # What each screen paints under its windows.
    screen_bg: str
    # The TreeTab layout's tab panel.
    tree_bg: str
    tree_active_bg: str
    tree_active_fg: str
    tree_inactive_bg: str
    tree_inactive_fg: str


CLASSIC = Palette(
    bg="#000000",
    surface="#434758",
    text="#ffffff",
    title="#117af0",
    accent="#117af0",
    on_accent="#ffffff",
    accent_soft="#80b2ea",
    prompt_text="#80b2ea",
    on_segment="#000000",
    segment_even="#11dff0",
    segment_odd="#11f08e",
    other_screen="#11f08e",
    widget_bg="#ffffff",
    border_normal="#1D2330",
    screen_bg="#000000",
    tree_bg="#141414",
    tree_active_bg="#90C435",
    tree_active_fg="#000000",
    tree_inactive_bg="#384323",
    tree_inactive_fg="#a0a0a0",
)
