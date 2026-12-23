"""The icon of an app, in its own colours."""

import functools

from libqtile.images import Img
from libqtile.log_utils import logger
from xdg.IconTheme import getIconPath

# Icon themes look for the closest size; a large one scales down well.
_LOOKUP_SIZE = 48


@functools.lru_cache(maxsize=32)
def app_icon(app: str, theme: str | None, size: int) -> Img | None:
    """The icon of ``app``, ``size`` pixels high; None when there is none.

    ``app`` is the name it has on the bus, such as ``brave`` or ``ytm_rs``. A
    bus name cannot have a dash, so an underscore may stand for one.
    """
    names = dict.fromkeys(
        name for base in (app, app.lower()) for name in (base, base.replace("_", "-"))
    )
    for name in filter(None, names):
        try:
            path = getIconPath(name, _LOOKUP_SIZE, theme, ["svg", "png"])
            if not path:
                continue
            icon: Img = Img.from_path(path)
            icon.resize(height=size)
            # Decoded here, so a broken file fails now and not while drawing.
            _ = icon.pattern
        except Exception as error:
            logger.warning("app icon: cannot load %s: %s", name, error)
            continue
        return icon
    return None
