"""The workspace groups: name, starting layout and bar icon.

A leaf module (no libqtile import) so both ``modules.groups`` and the bar's
workspaces widget read the same table. The names are the Nerd Font glyphs the
keys and window rules refer to; the bar draws the icon instead.
"""

from typing import NamedTuple


class GroupSpec(NamedTuple):
    name: str
    layout: str
    # A symbolic icon in src/assets/icons, without -symbolic.svg.
    icon: str


GROUP_SPECS = (
    GroupSpec("\uf21b ", "ratiotile", "user-not-tracked"),  # incognito
    GroupSpec("\uebca ", "ratiotile", "utilities-terminal"),  # terminal
    GroupSpec("\U000f0a1e ", "max", "vscode"),  # code editor
    GroupSpec("\ueea7 ", "max", "computer-laptop"),  # laptop code
    GroupSpec("\uf4b7 ", "max", "package-x-generic"),  # container
    GroupSpec("\uf007 ", "max", "avatar-default"),  # user
    GroupSpec("\uebc1 ", "max", "security-high"),  # shield
)

GROUP_ICONS = {spec.name: spec.icon for spec in GROUP_SPECS}
