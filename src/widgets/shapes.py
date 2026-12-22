"""Cairo paths the bar's own widgets share."""

import math
from typing import Any


def rounded_rect(ctx: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    """Add a rounded rectangle to the path; the caller fills or strokes it."""
    r = min(r, w / 2, h / 2)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()
