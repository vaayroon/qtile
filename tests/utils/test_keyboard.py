"""Unit tests for ``src/utils/keyboard.py``.

Every test reads a file under ``tmp_path``; the real ``/etc/default/keyboard``
is never touched, so the results do not depend on the machine's layout.
"""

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


def test_missing_file_is_empty(tmp_path):
    assert read_keyboard_settings(tmp_path / "missing") == {}


def test_unreadable_path_is_empty(tmp_path):
    # A directory raises IsADirectoryError, like any other read failure.
    assert read_keyboard_settings(tmp_path) == {}


def test_non_utf8_file_is_empty(tmp_path):
    path = tmp_path / "keyboard"
    path.write_bytes(b'XKBLAYOUT="\xff"\n')

    assert read_keyboard_settings(path) == {}
