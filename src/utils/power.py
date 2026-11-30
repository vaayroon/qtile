"""Laptop battery detection from sysfs. This module MUST NOT import ``libqtile``."""

from pathlib import Path

POWER_SUPPLY_DIR = Path("/sys/class/power_supply")


def _read_first_line(path: Path) -> str | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError, UnicodeDecodeError:
        return None
    return lines[0].strip() if lines else ""


def first_battery(root: Path = POWER_SUPPLY_DIR) -> str | None:
    """Name of the first power supply (in name order) of type ``Battery``.

    AC adapters (Mains), USB supplies and the batteries of peripherals such as
    wireless mice (scope ``Device``) are skipped. ``None`` without a battery.
    """
    try:
        supplies = sorted(root.iterdir())
    except OSError:
        return None

    for supply in supplies:
        if _read_first_line(supply / "type") != "Battery":
            continue
        if _read_first_line(supply / "scope") == "Device":
            continue
        return supply.name
    return None
