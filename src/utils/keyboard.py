"""System keyboard layout, read from Debian's ``/etc/default/keyboard``.

Under X11 the server applied this file. Qtile's Wayland backend does not read
it and falls back to xkbcommon's ``us`` layout, so the config passes it on
through ``wl_input_rules``. This module MUST NOT import ``libqtile``.
"""

import logging
import shlex
from pathlib import Path

# Same logger object qtile configures, without importing libqtile.
logger = logging.getLogger("libqtile")

KEYBOARD_DEFAULTS = Path("/etc/default/keyboard")

# keyboard(5) variable -> Qtile InputConfig option. XKBMODEL has no InputConfig
# counterpart, so it is not read.
_SETTINGS = {
    "XKBLAYOUT": "kb_layout",
    "XKBVARIANT": "kb_variant",
    "XKBOPTIONS": "kb_options",
}


def _parse_value(raw: str) -> str | None:
    """Shell-style value (``"es"``, ``'es'`` or ``es``); ``None`` if malformed."""
    try:
        words = shlex.split(raw, comments=True)
    except ValueError:
        return None
    return " ".join(words)


def read_keyboard_settings(path: Path = KEYBOARD_DEFAULTS) -> dict[str, str]:
    """``InputConfig`` keyword arguments for the non-empty XKB settings.

    A missing or unreadable file yields ``{}``: Qtile then keeps its defaults.
    Read failures and malformed values are logged, since they silently leave
    the keyboard on ``us``; a missing file is a normal setup and is not.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("keyboard: cannot read %s, keeping the default: %s", path, exc)
        return {}

    settings: dict[str, str] = {}
    for line in text.splitlines():
        name, sep, raw = line.strip().partition("=")
        option = _SETTINGS.get(name.strip())
        if not sep or option is None:
            continue
        value = _parse_value(raw)
        if value is None:
            logger.warning("keyboard: ignoring malformed %s in %s", line.strip(), path)
            continue
        if value:
            settings[option] = value
        else:
            settings.pop(option, None)
    return settings
