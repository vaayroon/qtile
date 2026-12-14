"""The REAL ``src/modules/mouse.py``, loaded with only ``settings`` stubbed."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("libqtile.config")

SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.fixture
def mouse(monkeypatch):
    stub = types.ModuleType("settings")
    stub.mod = "mod4"
    monkeypatch.setitem(sys.modules, "settings", stub)
    spec = importlib.util.spec_from_file_location(
        "_mouse_under_test", SRC / "modules" / "mouse.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.init_mouse()


def test_mod_middle_click_raises_without_pinning_above_other_floats(mouse):
    (click,) = [m for m in mouse if m.button == "Button2"]
    # mod is required: a bare middle click must still paste and open links.
    assert click.modifiers == ["mod4"]
    assert [(c.selectors[0][0], c.name) for c in click.commands] == [
        ("window", "move_to_top")
    ]
