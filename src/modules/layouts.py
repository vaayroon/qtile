from typing import Any

from libqtile import layout

from settings import floating_theme, layout_theme, palette

layouts: list[Any] = [
    layout.MonadWide(**layout_theme),
    layout.RatioTile(**layout_theme),
    layout.VerticalTile(**layout_theme),
    layout.Matrix(**layout_theme),
    layout.Zoomy(**layout_theme),
    layout.MonadTall(**layout_theme),
    layout.Max(**layout_theme),
    layout.Tile(shift_windows=True, **layout_theme),
    layout.Stack(num_stacks=2, **layout_theme),
    layout.TreeTab(
        font="CaskaydiaCove Nerd Font",
        fontsize=10,
        sections=["FIRST", "SECOND"],
        section_fontsize=11,
        bg_color=palette.tree_bg,
        active_bg=palette.tree_active_bg,
        active_fg=palette.tree_active_fg,
        inactive_bg=palette.tree_inactive_bg,
        inactive_fg=palette.tree_inactive_fg,
        section_fg=palette.tree_inactive_fg,
        urgent_bg=palette.alert,
        urgent_fg=palette.bg,
        padding_y=5,
        section_top=10,
        panel_width=320,
    ),
    layout.Floating(**floating_theme),
]


def init_layouts() -> list[Any]:
    return layouts
