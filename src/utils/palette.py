"""The desktop's colours, by what they are used for.

Every colour the bar, the window borders and the screens use comes from one
``Palette``. ``CURRENT`` holds the colours this config has always had, so
naming them changes nothing on screen; themes will provide other palettes.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    # Bar, group box and fixed widgets.
    bg: str
    # The highlighted group block and the prompt.
    surface: str
    # Group names, separators and the current layout.
    text: str
    # The focused screen's group, the window name and the focused border.
    accent: str
    # Prompt text and the key chord block.
    accent_soft: str
    # Text on coloured blocks: the powerline segments and the key chord.
    on_segment: str
    # Powerline segment backgrounds, alternating from the first one. The
    # second also marks a group shown on another screen.
    segment_even: str
    segment_odd: str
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


CURRENT = Palette(
    bg="#000000",
    surface="#434758",
    text="#ffffff",
    accent="#117af0",
    accent_soft="#80b2ea",
    on_segment="#000000",
    segment_even="#11dff0",
    segment_odd="#11f08e",
    border_normal="#1D2330",
    screen_bg="#000000",
    tree_bg="141414",
    tree_active_bg="90C435",
    tree_active_fg="000000",
    tree_inactive_bg="384323",
    tree_inactive_fg="a0a0a0",
)
