import dataclasses
import re
from dataclasses import asdict

import pytest
from src.utils.palette import CLASSIC, Palette

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def test_classic_palette_keeps_its_black_bar_and_blue_accent() -> None:
    assert asdict(CLASSIC) == {
        "bg": "#000000",
        "surface": "#434758",
        "text": "#ffffff",
        "muted": "#a0a0a0",
        "line": "#434758",
        "title": "#117af0",
        "accent": "#117af0",
        "on_accent": "#ffffff",
        "floating": "#90C435",
        "alert": "#FF6B6B",
        "prompt_text": "#80b2ea",
        "border_normal": "#1D2330",
        "screen_bg": "#000000",
        "tree_bg": "#141414",
        "tree_active_bg": "#90C435",
        "tree_active_fg": "#000000",
        "tree_inactive_bg": "#384323",
        "tree_inactive_fg": "#a0a0a0",
    }


def test_every_colour_is_a_six_digit_hex_colour() -> None:
    assert all(HEX.match(value) for value in asdict(CLASSIC).values())


def test_a_palette_cannot_be_changed_in_place() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        CLASSIC.accent = "#ff0000"  # type: ignore[misc]
    assert isinstance(CLASSIC, Palette)
