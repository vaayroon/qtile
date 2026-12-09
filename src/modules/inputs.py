from pathlib import Path

from libqtile.backend.wayland import InputConfig

from utils.keyboard import KEYBOARD_DEFAULTS, read_keyboard_settings


def init_input_rules(
    keyboard_file: Path = KEYBOARD_DEFAULTS,
) -> dict[str, InputConfig] | None:
    """``wl_input_rules`` with the system keyboard layout for every keyboard.

    ``None`` when the file names no layout, so Qtile keeps its own defaults.
    """
    settings = read_keyboard_settings(keyboard_file)
    if "kb_layout" not in settings:
        return None
    return {"type:keyboard": InputConfig(**settings)}
