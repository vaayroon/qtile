"""The cover of a song, from a file on this computer.

Players name it with a URL. Only local files are used: the bar never
downloads anything.
"""

import stat
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import cairocffi
from cairocffi import pixbuf
from libqtile.log_utils import logger

# Bytes. Covers take far less; this keeps a wrong file out of memory.
_LARGEST = 20_000_000


def local_path(url: Any) -> str:
    """The path of a ``file:`` URL of this computer, else an empty string."""
    try:
        parts = urlsplit(url if isinstance(url, str) else "")
    except ValueError:
        return ""
    path = unquote(parts.path)
    if parts.scheme != "file" or parts.netloc not in ("", "localhost"):
        return ""
    return "" if "\0" in path else path


def load_cover(path: str, size: int) -> cairocffi.ImageSurface | None:
    """The middle square of the picture, ``size`` pixels wide.

    None when it cannot be used. It reads and decodes a file, so call it from
    a thread; it never raises.
    """
    try:
        info = Path(path).stat()
        # Reading a pipe would wait for somebody to write.
        if not stat.S_ISREG(info.st_mode) or info.st_size > _LARGEST:
            logger.info("island: %s is no cover", path)
            return None
        picture, _format = pixbuf.decode_to_image_surface(Path(path).read_bytes())
        return _square(picture, size)
    except Exception as error:
        logger.info("island: cannot read the cover %s: %s", path, error)
        return None


def _square(picture: Any, size: int) -> cairocffi.ImageSurface:
    width, height = picture.get_width(), picture.get_height()
    square = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, size, size)
    ctx = cairocffi.Context(square)
    scale = size / min(width, height)
    ctx.scale(scale, scale)
    side = size / scale
    ctx.set_source_surface(picture, (side - width) / 2, (side - height) / 2)
    source = ctx.get_source()
    source.set_filter(cairocffi.FILTER_BEST)
    # Without it the edges blend with what is outside the picture.
    source.set_extend(cairocffi.EXTEND_PAD)
    ctx.paint()
    return square
