"""System keyboard layout, read from Debian's ``/etc/default/keyboard``.

Under X11 the server applied this file. Qtile's Wayland backend does not read
it and falls back to xkbcommon's ``us`` layout, so the config passes it on
through ``wl_input_rules``. This module MUST NOT import ``libqtile``.
"""

import shlex
from pathlib import Path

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
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return {}

    settings: dict[str, str] = {}
    for line in text.splitlines():
        name, sep, raw = line.strip().partition("=")
        option = _SETTINGS.get(name.strip())
        if not sep or option is None:
            continue
        value = _parse_value(raw)
        if value is None:
            continue
        if value:
            settings[option] = value
        else:
            settings.pop(option, None)
    return settings
