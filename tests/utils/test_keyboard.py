"""Unit tests for ``src/utils/keyboard.py``.

Every test reads a file under ``tmp_path``; the real ``/etc/default/keyboard``
is never touched, so the results do not depend on the machine's layout.
"""

import logging

import pytest
from src.utils.keyboard import KEYBOARD_DEFAULTS, read_keyboard_settings

UBUNTU_FILE = """\
# KEYBOARD CONFIGURATION FILE

# Consult the keyboard(5) manual page.

XKBMODEL="pc105"
XKBLAYOUT="es"
XKBVARIANT=""
XKBOPTIONS=""

BACKSPACE="guess"
"""


def _write(tmp_path, text: str):
    path = tmp_path / "keyboard"
    path.write_text(text, encoding="utf-8")
    return path


def test_default_path_is_the_debian_keyboard_file():
    assert str(KEYBOARD_DEFAULTS) == "/etc/default/keyboard"


def test_ubuntu_file_yields_only_the_layout(tmp_path):
    # Empty variant/options stay unset so xkbcommon keeps its own defaults.
    assert read_keyboard_settings(_write(tmp_path, UBUNTU_FILE)) == {"kb_layout": "es"}


def test_variant_and_options_are_mapped(tmp_path):
    text = 'XKBLAYOUT="us,es"\nXKBVARIANT="intl,"\nXKBOPTIONS="ctrl:nocaps"\n'

    assert read_keyboard_settings(_write(tmp_path, text)) == {
        "kb_layout": "us,es",
        "kb_variant": "intl,",
        "kb_options": "ctrl:nocaps",
    }


@pytest.mark.parametrize(
    "line", ["XKBLAYOUT=es", "XKBLAYOUT='es'", '  XKBLAYOUT = "es"  ']
)
def test_unquoted_single_quoted_and_spaced_values(tmp_path, line):
    assert read_keyboard_settings(_write(tmp_path, line + "\n")) == {"kb_layout": "es"}


def test_model_and_unknown_keys_are_ignored(tmp_path):
    text = 'XKBMODEL="pc105"\nBACKSPACE="guess"\nFOO=bar\n'

    assert read_keyboard_settings(_write(tmp_path, text)) == {}


def test_comments_and_malformed_lines_are_skipped(tmp_path):
    text = '# XKBLAYOUT="fr"\nnot a setting\nXKBOPTIONS="unterminated\nXKBLAYOUT="de"\n'

    assert read_keyboard_settings(_write(tmp_path, text)) == {"kb_layout": "de"}


def test_last_assignment_wins(tmp_path):
    text = 'XKBLAYOUT="fr"\nXKBLAYOUT="es"\n'

    assert read_keyboard_settings(_write(tmp_path, text)) == {"kb_layout": "es"}


def test_a_later_empty_value_clears_an_earlier_one(tmp_path):
    text = 'XKBLAYOUT="es"\nXKBOPTIONS="ctrl:nocaps"\nXKBLAYOUT=""\n'

    assert read_keyboard_settings(_write(tmp_path, text)) == {
        "kb_options": "ctrl:nocaps"
    }


def _warnings(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.levelno == logging.WARNING]


def test_missing_file_is_empty_and_silent(tmp_path, caplog):
    # No file is a normal setup (non-Debian systems), not a problem to report.
    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        assert read_keyboard_settings(tmp_path / "missing") == {}

    assert _warnings(caplog) == []


def test_unreadable_path_is_empty_and_logged(tmp_path, caplog):
    # A directory raises IsADirectoryError, like any other read failure.
    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        assert read_keyboard_settings(tmp_path) == {}

    (record,) = _warnings(caplog)
    assert record.name == "libqtile"
    assert str(tmp_path) in record.getMessage()


def test_non_utf8_file_is_empty_and_logged(tmp_path, caplog):
    path = tmp_path / "keyboard"
    path.write_bytes(b'XKBLAYOUT="\xff"\n')

    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        assert read_keyboard_settings(path) == {}

    (record,) = _warnings(caplog)
    assert str(path) in record.getMessage()


def test_malformed_value_is_logged(tmp_path, caplog):
    text = 'XKBOPTIONS="unterminated\nXKBLAYOUT="es"\n'

    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        assert read_keyboard_settings(_write(tmp_path, text)) == {"kb_layout": "es"}

    (record,) = _warnings(caplog)
    assert "XKBOPTIONS" in record.getMessage()
