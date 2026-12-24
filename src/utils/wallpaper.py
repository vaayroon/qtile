"""Generated wallpapers: a PNG per theme colours and monitor size.

The picture is the wallpaper of mockup v4, drawn on a 1920x1080 canvas and
scaled to cover the monitor (cropped at the long side, like CSS ``cover``):
a gradient from the ``top`` to the ``bottom`` colour, three soft glows in
the ``glow`` colours and two faint waves. The mockup blurs its glows with a
Gaussian filter, which cairo does not have; each glow is a radial gradient
whose fall-off follows that blur instead.

Files are cached in ``$XDG_CACHE_HOME/qtile/wallpapers/`` under a name made
from the colours, the size and ``RENDERER_VERSION``, so a theme or monitor
already seen costs nothing. Bump the version when the drawing changes.

A wallpaper with an ``image`` is that file, used as it is once it proves to
be readable. Like the other config-time helpers, ``wallpaper_path`` never
raises: without a file the screen keeps its solid ``screen_bg`` colour.
"""

import contextlib
import functools
import hashlib
import logging
import math
import os
import tempfile
from pathlib import Path

import cairocffi
from cairocffi.pixbuf import decode_to_image_surface

from .themes import GLOW_COUNT, Wallpaper, is_dark

# The "libqtile" logger by name, so messages reach qtile.log.
logger = logging.getLogger("libqtile")

RENDERER_VERSION = 1

# The mockup's canvas and its shapes, in that canvas's pixels.
_CANVAS = (1920, 1080)
# Centre x, centre y, radius x, radius y of each glow; a theme gives
# themes.GLOW_COUNT glow colours, one per shape.
_GLOWS = ((420, 860, 620, 300), (1300, 980, 700, 260), (1650, 300, 420, 260))
# The glow opacities: the third glow is stronger on a light wallpaper.
_GLOW_ALPHA_DARK = (0.55, 0.45, 0.35)
_GLOW_ALPHA_LIGHT = (0.5, 0.45, 0.55)
# The mockup's feGaussianBlur stdDeviation.
_BLUR = 150.0
# The waves: start, then cubic curves (x1 y1 x2 y2 x y), filled to the
# bottom; the first in the second glow colour, the second in the first.
_WAVES = (
    ((0, 760), ((420, 640, 760, 900, 1180, 780), (1600, 660, 1760, 640, 1920, 700))),
    ((0, 880), ((380, 780, 820, 1000, 1240, 900), (1660, 800, 1760, 800, 1920, 860))),
)
_WAVE_ALPHA = 0.2
# Gradient stops per glow: enough for a fall-off without visible bands.
_GLOW_STOPS = 24


def cache_dir() -> Path:
    """Where generated wallpapers are kept."""
    base = os.environ.get("XDG_CACHE_HOME", "").strip()
    root = Path(base) if base else Path.home() / ".cache"
    return root / "qtile" / "wallpapers"


def wallpaper_path(
    wallpaper: Wallpaper, width: int, height: int, *, directory: Path | None = None
) -> Path | None:
    """The file to show on a monitor of this size, or None. Never raises."""
    try:
        if wallpaper.image is not None:
            return _image(wallpaper.image)
        if directory is None:
            directory = cache_dir()
        return _cached(wallpaper, width, height, directory)
    except Exception as error:
        logger.warning(
            "wallpaper: cannot draw the %dx%d wallpaper: %s", width, height, error
        )
        return None


def _cached(wallpaper: Wallpaper, width: int, height: int, directory: Path) -> Path:
    """The cached PNG, drawn first when missing; raises when it cannot be."""
    path = directory / f"{_name(wallpaper, width, height)}.png"
    # An empty file is what a power cut can leave: draw it again.
    if path.is_file() and path.stat().st_size > 0:
        return path
    directory.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=directory, prefix=".wallpaper-", suffix=".png"
    )
    os.close(handle)
    try:
        render(wallpaper, width, height, Path(temporary))
        # On disk before the rename, so the name never points at a partial file.
        with open(temporary, "rb") as written:
            os.fsync(written.fileno())
        os.replace(temporary, path)
    except BaseException:
        # A failed cleanup must not hide why the drawing failed.
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise
    return path


def _image(image: str) -> Path | None:
    try:
        path = Path(image).expanduser()
    except RuntimeError:
        # "~someone" for a user this system does not know.
        path = Path(image)
    if not path.is_file():
        logger.warning("wallpaper: image %s not found, using the screen colour", path)
        return None
    try:
        status = path.stat()
        _check_image(path, status.st_mtime_ns, status.st_size)
    except Exception as error:
        logger.warning(
            "wallpaper: cannot read image %s, using the screen colour: %s", path, error
        )
        return None
    return path


@functools.lru_cache(maxsize=8)
def _check_image(path: Path, _modified: int, _size: int) -> None:
    """Raise when Qtile could not decode the file: it would fail to load.

    Once per version of the file: decoding a 4K picture takes about 0.4 s.
    """
    decode_to_image_surface(path.read_bytes())[0].finish()


def _name(wallpaper: Wallpaper, width: int, height: int) -> str:
    key = "|".join(
        [
            str(RENDERER_VERSION),
            wallpaper.top,
            wallpaper.bottom,
            *wallpaper.glow,
            f"{width}x{height}",
        ]
    )
    digest = hashlib.sha256(key.encode()).hexdigest()[:16]
    return f"{width}x{height}-{digest}"


def render(wallpaper: Wallpaper, width: int, height: int, path: Path) -> None:
    """Draw the wallpaper at this size into a PNG file."""
    surface = cairocffi.ImageSurface(cairocffi.FORMAT_RGB24, width, height)
    context = cairocffi.Context(surface)
    # Cover the monitor with the mockup's canvas, centred.
    scale = max(width / _CANVAS[0], height / _CANVAS[1])
    context.translate(
        (width - _CANVAS[0] * scale) / 2, (height - _CANVAS[1] * scale) / 2
    )
    context.scale(scale, scale)

    base = cairocffi.LinearGradient(0, 0, 0, _CANVAS[1])
    base.add_color_stop_rgb(0, *_rgb(wallpaper.top))
    base.add_color_stop_rgb(1, *_rgb(wallpaper.bottom))
    context.set_source(base)
    context.paint()

    alphas = _GLOW_ALPHA_DARK if is_dark(wallpaper.top) else _GLOW_ALPHA_LIGHT
    for (cx, cy, rx, ry), colour, alpha in zip(
        _GLOWS, wallpaper.glow, alphas, strict=True
    ):
        _glow(context, cx, cy, rx, ry, _rgb(colour), alpha)

    for (start, curves), colour in zip(
        _WAVES, (wallpaper.glow[1], wallpaper.glow[0]), strict=True
    ):
        context.move_to(*start)
        for curve in curves:
            context.curve_to(*curve)
        context.line_to(*_CANVAS)
        context.line_to(0, _CANVAS[1])
        context.close_path()
        context.set_source_rgba(*_rgb(colour), _WAVE_ALPHA)
        context.fill()

    surface.flush()
    surface.write_to_png(str(path))
    surface.finish()


def _glow(
    context: cairocffi.Context,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rgb: tuple[float, float, float],
    alpha: float,
) -> None:
    """An ellipse blurred like the mockup's Gaussian blur, as a radial gradient.

    The gradient is drawn on a circle of the ellipse's mean radius and
    stretched into the ellipse. Across the edge, a blurred disc's opacity
    follows the Gaussian's cumulative distribution. Stretching also scales
    the blur, so it is widened until the shorter axis gets the full blur;
    the longer axis then fades a little softer than the mockup.
    """
    radius = (rx + ry) / 2
    blur = _BLUR * radius / min(rx, ry)
    outer = radius + 3 * blur
    gradient = cairocffi.RadialGradient(0, 0, 0, 0, 0, outer)
    for step in range(_GLOW_STOPS + 1):
        distance = outer * step / _GLOW_STOPS
        cover = 0.5 * (1 + math.erf((radius - distance) / (blur * math.sqrt(2))))
        gradient.add_color_stop_rgba(step / _GLOW_STOPS, *rgb, alpha * cover)
    context.save()
    context.translate(cx, cy)
    context.scale(rx / radius, ry / radius)
    context.set_source(gradient)
    context.paint()
    context.restore()


def _rgb(colour: str) -> tuple[float, float, float]:
    return (
        int(colour[1:3], 16) / 255,
        int(colour[3:5], 16) / 255,
        int(colour[5:7], 16) / 255,
    )


assert len(_GLOWS) == len(_GLOW_ALPHA_DARK) == len(_GLOW_ALPHA_LIGHT) == GLOW_COUNT
