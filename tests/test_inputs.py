"""Wayland input rules over the REAL ``src/modules/inputs.py``.

Under X11 the server applied the system keyboard layout; Qtile's Wayland
backend ignores it and falls back to ``us``, which broke ``ñ`` and the
``mod + masculine`` scratchpad key. ``init_input_rules`` carries the layout
from ``/etc/default/keyboard`` into ``wl_input_rules``.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("libqtile.backend.wayland")

SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.fixture
def inputs_module(monkeypatch):
    monkeypatch.syspath_prepend(str(SRC))
    spec = importlib.util.spec_from_file_location(
        "_inputs_under_test", SRC / "modules" / "inputs.py"
    )
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        for name in set(sys.modules) - before:
            if name == "utils" or name.startswith("utils."):
                del sys.modules[name]


def test_keyboard_rule_carries_the_system_layout(inputs_module, tmp_path):
    path = tmp_path / "keyboard"
    path.write_text(
        'XKBLAYOUT="es"\nXKBVARIANT="cat"\nXKBOPTIONS="compose:ralt"\n',
        encoding="utf-8",
    )

    rules = inputs_module.init_input_rules(path)

    assert list(rules) == ["type:keyboard"]
    keyboard = rules["type:keyboard"]
    assert (keyboard.kb_layout, keyboard.kb_variant, keyboard.kb_options) == (
        "es",
        "cat",
        "compose:ralt",
    )


def test_unset_fields_keep_the_backend_defaults(inputs_module, tmp_path):
    path = tmp_path / "keyboard"
    path.write_text('XKBLAYOUT="es"\nXKBVARIANT=""\n', encoding="utf-8")

    keyboard = inputs_module.init_input_rules(path)["type:keyboard"]

    assert keyboard.kb_variant is None
    assert keyboard.kb_options is None


def test_without_a_layout_there_are_no_rules(inputs_module, tmp_path):
    assert inputs_module.init_input_rules(tmp_path / "missing") is None


def test_an_explicitly_cleared_layout_means_no_rules(inputs_module, tmp_path):
    path = tmp_path / "keyboard"
    path.write_text('XKBLAYOUT="es"\nXKBLAYOUT=""\n', encoding="utf-8")

    assert inputs_module.init_input_rules(path) is None
