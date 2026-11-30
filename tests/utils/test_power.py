"""Unit tests for ``src/utils/power.py``.

Every test walks a fake ``/sys/class/power_supply`` under ``tmp_path``, so the
result never depends on the machine running the tests.
"""

import pytest
from src.utils.power import POWER_SUPPLY_DIR, first_battery


def _supply(root, name, supply_type, *, newline=True, scope=None):
    supply = root / name
    supply.mkdir()
    (supply / "type").write_text(supply_type + ("\n" if newline else ""))
    if scope is not None:
        (supply / "scope").write_text(scope + "\n")


def test_default_root_is_sysfs():
    assert str(POWER_SUPPLY_DIR) == "/sys/class/power_supply"


def test_first_supply_of_type_battery_in_name_order(tmp_path):
    # The laptop this config runs on exposes BAT1, not BAT0: Qtile's Battery
    # widget defaults to BAT0, so the name must be detected.
    _supply(tmp_path, "ACAD", "Mains")
    _supply(tmp_path, "BAT2", "Battery")
    _supply(tmp_path, "BAT1", "Battery")
    _supply(tmp_path, "ucsi-source-psy-USBC000:001", "USB")

    assert first_battery(tmp_path) == "BAT1"


@pytest.mark.parametrize("scope", ["System", "Unknown"])
def test_system_battery_scope_is_accepted(tmp_path, scope):
    _supply(tmp_path, "BAT0", "Battery", scope=scope)

    assert first_battery(tmp_path) == "BAT0"


def test_peripheral_battery_is_skipped(tmp_path):
    # A wireless mouse sorts before BAT0 but must not be picked.
    _supply(tmp_path, "hidpp_battery_0", "Battery", scope="Device")
    _supply(tmp_path, "BAT0", "Battery")

    assert first_battery(tmp_path) == "BAT0"


def test_only_a_peripheral_battery_is_no_battery(tmp_path):
    _supply(tmp_path, "hidpp_battery_0", "Battery", scope="Device")

    assert first_battery(tmp_path) is None


def test_type_without_a_trailing_newline_is_still_read(tmp_path):
    _supply(tmp_path, "BAT0", "Battery", newline=False)

    assert first_battery(tmp_path) == "BAT0"


@pytest.mark.parametrize(
    "supplies",
    [[], [("AC", "Mains")], [("AC", "Mains"), ("usb", "USB")]],
    ids=["no-supplies", "mains-only", "mains-and-usb"],
)
def test_no_battery_is_none(tmp_path, supplies):
    for name, supply_type in supplies:
        _supply(tmp_path, name, supply_type)

    assert first_battery(tmp_path) is None


def test_missing_root_is_none(tmp_path):
    assert first_battery(tmp_path / "missing") is None


def test_supply_without_a_readable_type_is_skipped(tmp_path):
    (tmp_path / "AAA").mkdir()
    (tmp_path / "BBB").mkdir()
    (tmp_path / "BBB" / "type").mkdir()  # a directory: reading it fails
    _supply(tmp_path, "BAT0", "Battery")

    assert first_battery(tmp_path) == "BAT0"
