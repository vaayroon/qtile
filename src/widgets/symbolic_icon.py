"""A symbolic icon from ``src/assets/icons``, drawn in one colour.

Symbolic icons are single-colour SVGs: their shape is all that matters. The
bar paints the theme's colour through the icon's alpha, so one file serves
every theme and mode.
"""

import functools
from pathlib import Path
from typing import Any

from libqtile import bar
from libqtile.images import Img
from libqtile.log_utils import logger
from libqtile.utils import rgb
from libqtile.widget import base

ICON_DIR = Path(__file__).resolve().parents[1] / "assets" / "icons"
_SVG_NS = b'xmlns="http://www.w3.org/2000/svg"'


def load_svg(name: str) -> bytes:
    """The SVG of ``<name>-symbolic.svg``, with its namespace declared.

    Some MacTahoe icons omit ``xmlns``, which librsvg refuses.
    """
    path = ICON_DIR / f"{name}-symbolic.svg"
    if not path.is_file():
        raise FileNotFoundError(f"no icon {name!r} in {ICON_DIR}")
    svg = path.read_bytes()
    if _SVG_NS not in svg:
        svg = svg.replace(b"<svg", b"<svg " + _SVG_NS, 1)
    return svg


@functools.lru_cache(maxsize=256)
def _scaled(svg: bytes, size: int) -> Img:
    # The bar redraws on every group, window and value change; decode each
    # icon once.
    img = Img(svg)
    img.resize(height=size)
    return img


def paint_icon(
    ctx: Any, svg: bytes, colour: str, x: float, y: float, size: int
) -> None:
    """Paint the icon ``size`` pixels high at (x, y) in ``colour``."""
    img = _scaled(svg, size)
    ctx.save()
    ctx.translate(x, y)
    ctx.set_source_rgba(*rgb(colour))
    ctx.mask(img.pattern)
    ctx.restore()


class SymbolicIcon(base._Widget):
    """One icon, as a widget: a label for the value next to it."""

    defaults = [
        ("icon", "", "Icon name, without -symbolic.svg."),
        ("colour", "#ffffff", "Colour to draw the icon in."),
        ("size", 16, "Icon height in pixels."),
        ("padding", 4, "Space on each side of the icon."),
        ("space_before", 0, "Extra space before the left padding."),
    ]

    def __init__(self, **config: Any) -> None:
        base._Widget.__init__(self, bar.CALCULATED, **config)
        self.add_defaults(SymbolicIcon.defaults)
        self.svg: bytes | None = None

    def _configure(self, qtile: Any, bar: Any) -> None:
        base._Widget._configure(self, qtile, bar)
        try:
            self.svg = load_svg(self.icon)
        except OSError as error:
            # A missing icon must not stop the bar: the widget stays empty.
            logger.warning("symbolic icon: %s", error)
            self.svg = None

    def calculate_length(self) -> int:
        return int(self.space_before + self.size + 2 * self.padding)

    def draw(self) -> None:
        self.drawer.clear(self.background or self.bar.background)
        if self.svg is not None:
            y = (self.bar.height - self.size) / 2
            paint_icon(
                self.drawer.ctx,
                self.svg,
                self.colour,
                self.space_before + self.padding,
                y,
                self.size,
            )
        self.drawer.draw(offsetx=self.offsetx, offsety=self.offsety, width=self.length)
