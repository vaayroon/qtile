"""The bar's workspaces, one bar per screen.

Each bar draws only the group its own screen shows, as that group's icon:
inside an accent pill when the screen has the focus, plain otherwise. Every
other group is a small chip, in the accent colour when one of its windows
asks for attention. A click on a cell shows that group on this screen.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

from libqtile import bar, hook
from libqtile.log_utils import logger
from libqtile.utils import rgb
from libqtile.widget import base

from .symbolic_icon import load_svg, paint_icon

FOCUS = "focus"
OWN = "own"
CHIP = "chip"
ALERT = "alert"
_ICON_KINDS = (FOCUS, OWN)
FALLBACK_ICON = "view-grid"


class Geometry(NamedTuple):
    icon_cell: int
    chip_cell: int
    cell_height: int
    icon_size: int
    pill_radius: float = 7
    chip_width: int = 12
    chip_height: int = 5


class Colours(NamedTuple):
    accent: str
    on_accent: str
    text: str
    muted: str


class Cell(NamedTuple):
    kind: str
    x: int
    width: int


def cell_kinds(groups: Sequence[Any], bar_screen: Any, current_screen: Any) -> list:
    """(group, kind) for every labelled group, in order."""
    kinds = []
    for group in groups:
        if not group.label:
            continue
        if group.screen is bar_screen:
            kind = FOCUS if current_screen is bar_screen else OWN
        elif any(window.urgent for window in group.windows):
            kind = ALERT
        else:
            kind = CHIP
        kinds.append((group, kind))
    return kinds


def layout_cells(
    kinds: Sequence[str], geometry: Geometry, start: int = 0
) -> list[Cell]:
    cells = []
    x = start
    for kind in kinds:
        width = geometry.icon_cell if kind in _ICON_KINDS else geometry.chip_cell
        cells.append(Cell(kind, x, width))
        x += width
    return cells


def group_at(cells: Sequence[Cell], x: float) -> int | None:
    """Index of the cell under ``x``, or None."""
    for index, cell in enumerate(cells):
        if cell.x <= x < cell.x + cell.width:
            return index
    return None


def _rounded_rect(ctx: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2, h / 2)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def paint_cells(
    ctx: Any,
    cells: Sequence[Cell],
    svgs: Sequence[bytes | None],
    height: int,
    geometry: Geometry,
    colours: Colours,
) -> None:
    """Draw the cells; ``svgs`` holds each cell's group icon (None: no icon)."""
    for cell, svg in zip(cells, svgs, strict=True):
        if cell.kind in _ICON_KINDS:
            colour = colours.text
            if cell.kind == FOCUS:
                top = (height - geometry.cell_height) / 2
                ctx.set_source_rgba(*rgb(colours.accent))
                _rounded_rect(
                    ctx,
                    cell.x,
                    top,
                    cell.width,
                    geometry.cell_height,
                    geometry.pill_radius,
                )
                ctx.fill()
                colour = colours.on_accent
            size = geometry.icon_size
            if svg is not None:
                paint_icon(
                    ctx,
                    svg,
                    colour,
                    cell.x + (cell.width - size) / 2,
                    (height - size) / 2,
                    size,
                )
        else:
            colour = colours.accent if cell.kind == ALERT else colours.muted
            ctx.set_source_rgba(*rgb(colour))
            _rounded_rect(
                ctx,
                cell.x + (cell.width - geometry.chip_width) / 2,
                (height - geometry.chip_height) / 2,
                geometry.chip_width,
                geometry.chip_height,
                geometry.chip_height / 2,
            )
            ctx.fill()


def resolve_icons(
    icons: Mapping[str, str], load: Callable[[str], bytes] = load_svg
) -> dict[str, bytes | None]:
    """The SVG of each group's icon, read once.

    A missing icon gets the fallback, with one warning; without the fallback
    either, the group gets None and the cell draws no icon.
    """
    svgs: dict[str, bytes | None] = {}
    for group, icon in icons.items():
        try:
            svgs[group] = load(icon)
        except OSError as error:
            logger.warning("workspaces: %s, drawing %s instead", error, FALLBACK_ICON)
            svgs[group] = _fallback(load)
    return svgs


def _fallback(load: Callable[[str], bytes]) -> bytes | None:
    try:
        return load(FALLBACK_ICON)
    except OSError as error:
        logger.warning("workspaces: %s, drawing no icon", error)
        return None


def neighbour(groups: Sequence[Any], current: Any, step: int) -> Any:
    """The labelled group ``step`` places from ``current``, wrapping around.

    From a group without a label, a step forward gives the first labelled
    group and a step back the last; with none labelled, ``current`` stays.
    """
    labelled = [group for group in groups if group.label]
    if not labelled:
        return current
    if current in labelled:
        index = labelled.index(current)
    else:
        index = -1 if step > 0 else 0
    return labelled[(index + step) % len(labelled)]


class Workspaces(base._Widget):
    """This screen's group as an icon, every other group as a chip."""

    HOOKS = (
        "client_managed",
        "client_killed",
        "client_urgent_hint_changed",
        "setgroup",
        "changegroup",
        "group_window_add",
        "current_screen_change",
    )

    defaults = [
        ("icons", {}, "Icon name of each group, by group name."),
        ("accent", "#4c7bd9", "Pill and alert chip colour."),
        ("on_accent", "#ffffff", "Icon colour on the pill."),
        ("text", "#ffffff", "Icon colour without the pill."),
        ("muted", "#a0a0a0", "Chip colour."),
        ("icon_cell", 30, "Width of a cell with an icon."),
        ("chip_cell", 20, "Width of a cell with a chip."),
        ("cell_height", 24, "Height of the pill."),
        ("icon_size", 16, "Icon height."),
        ("margin", 0, "Space before the first cell and after the last."),
    ]

    def __init__(self, **config: Any) -> None:
        base._Widget.__init__(self, bar.CALCULATED, **config)
        self.add_defaults(Workspaces.defaults)
        self.svgs: dict[str, bytes | None] = {}
        self.fallback_svg: bytes | None = None

    @property
    def geometry(self) -> Geometry:
        return Geometry(
            self.icon_cell, self.chip_cell, self.cell_height, self.icon_size
        )

    def _configure(self, qtile: Any, bar: Any) -> None:
        base._Widget._configure(self, qtile, bar)
        self.svgs = resolve_icons(self.icons)
        self.fallback_svg = _fallback(load_svg)
        for name in self.HOOKS:
            getattr(hook.subscribe, name)(self._redraw)

    def finalize(self) -> None:
        for name in self.HOOKS:
            getattr(hook.unsubscribe, name)(self._redraw)
        base._Widget.finalize(self)

    def _redraw(self, *_args: Any, **_kwargs: Any) -> None:
        self.bar.draw()

    def _kinds(self) -> list:
        return cell_kinds(self.qtile.groups, self.bar.screen, self.qtile.current_screen)

    def calculate_length(self) -> int:
        if self.qtile is None:
            return 0
        cells = layout_cells([kind for _, kind in self._kinds()], self.geometry)
        return int(sum(cell.width for cell in cells) + 2 * self.margin)

    def draw(self) -> None:
        kinds = self._kinds()
        cells = layout_cells([kind for _, kind in kinds], self.geometry, self.margin)
        svgs = [self.svgs.get(group.name, self.fallback_svg) for group, _ in kinds]
        self.drawer.clear(self.background or self.bar.background)
        paint_cells(
            self.drawer.ctx,
            cells,
            svgs,
            self.bar.height,
            self.geometry,
            Colours(self.accent, self.on_accent, self.text, self.muted),
        )
        self.drawer.draw(offsetx=self.offsetx, offsety=self.offsety, width=self.length)

    def button_press(self, x: int, _y: int, button: int) -> None:
        # The wheel steps through the groups, as Qtile's GroupBox does.
        if button in (4, 5):
            step = -1 if button == 4 else 1
            target = neighbour(self.qtile.groups, self.bar.screen.group, step)
            self.bar.screen.set_group(target, warp=False)
            return
        if button != 1:
            return
        kinds = self._kinds()
        cells = layout_cells([kind for _, kind in kinds], self.geometry, self.margin)
        index = group_at(cells, x)
        if index is not None:
            self.bar.screen.set_group(kinds[index][0], warp=False)
