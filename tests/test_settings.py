"""``.env`` loading and the bar popup terminal over the REAL ``src/settings.py``.

The module is loaded from disk with ``dotenv_values`` patched, so the
developer's own ``.env`` never leaks into the result.
"""

import importlib.util
import logging
import os
from pathlib import Path

import pytest
from src.utils.themes import Choice, save_choice

pytest.importorskip("dotenv")

SETTINGS = Path(__file__).resolve().parent.parent / "src" / "settings.py"


@pytest.fixture
def load_settings(monkeypatch):
    def _load(dotenv: dict[str, str | None] | None = None):
        monkeypatch.setattr("dotenv.dotenv_values", lambda *_a, **_k: dotenv or {})
        # settings.py imports its siblings (utils.palette) the way Qtile runs it.
        monkeypatch.syspath_prepend(str(SETTINGS.parent))
        spec = importlib.util.spec_from_file_location("_settings_under_test", SETTINGS)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return _load


def test_dotenv_value_is_exported(load_settings, monkeypatch):
    # setenv first so monkeypatch restores whatever settings.py writes later.
    monkeypatch.setenv("QTILE_TEST_SETTING", "")

    load_settings({"QTILE_TEST_SETTING": "from-dotenv"})

    assert os.environ["QTILE_TEST_SETTING"] == "from-dotenv"


def test_bare_dotenv_key_is_not_exported(load_settings, monkeypatch):
    # A line without `=` parses to None and must not export the string "None".
    monkeypatch.delenv("QTILE_TEST_SETTING", raising=False)

    load_settings({"QTILE_TEST_SETTING": None})

    assert "QTILE_TEST_SETTING" not in os.environ


def test_popup_terminal_runs_the_command_in_kitty_with_its_class(load_settings):
    settings = load_settings()

    assert settings.popup_terminal("htop") == "kitty --class virtual-shell -e htop"
    assert settings.POPUP_WM_CLASS == "virtual-shell"


def test_qtile_terminal_is_gone(load_settings, monkeypatch):
    # The popups need kitty's --class for their float rule, so the terminal is
    # no longer configurable.
    monkeypatch.setenv("QTILE_TERMINAL", "/usr/bin/qterminal")

    settings = load_settings()

    assert not hasattr(settings, "myTerm")
    assert settings.popup_terminal("htop").startswith("kitty ")


@pytest.mark.parametrize("dotenv", [{}, {"QTILE_TERMINAL": "/usr/bin/qterminal"}])
def test_stale_qtile_terminal_is_reported(load_settings, monkeypatch, caplog, dotenv):
    # Set via the process environment or .env, it is ignored now: say so once.
    if dotenv:
        # settings.py copies .env values over os.environ before the check, so
        # the .env value wins over this empty one (which monkeypatch restores).
        monkeypatch.setenv("QTILE_TERMINAL", "")
    else:
        monkeypatch.setenv("QTILE_TERMINAL", "/usr/bin/alacritty")

    with caplog.at_level(logging.DEBUG, logger="libqtile"):
        load_settings(dotenv)

    (record,) = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert record.name == "libqtile"
    assert "QTILE_TERMINAL" in record.getMessage()
    assert "kitty" in record.getMessage()


def test_no_warning_without_qtile_terminal(load_settings, monkeypatch, caplog):
    # Unset, empty (as .env.example ships it) or blank: nothing to report.
    for value in (None, "", "   "):
        if value is None:
            monkeypatch.delenv("QTILE_TERMINAL", raising=False)
        else:
            monkeypatch.setenv("QTILE_TERMINAL", value)

        with caplog.at_level(logging.DEBUG, logger="libqtile"):
            load_settings()

    assert [r for r in caplog.records if r.levelno == logging.WARNING] == []


@pytest.fixture
def icon_dirs(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    return tmp_path / "data" / "icons"


def test_qtile_uses_the_theme_cursor_when_it_is_installed(load_settings, icon_dirs):
    (icon_dirs / "MacTahoe-cursors" / "cursors").mkdir(parents=True)

    assert load_settings().cursor_theme == "MacTahoe-cursors"


@pytest.mark.usefixtures("icon_dirs")
def test_qtile_keeps_its_cursor_when_the_theme_cursor_is_missing(load_settings):
    assert load_settings().cursor_theme is None


@pytest.mark.parametrize("theme", ["nord", "classic"])
def test_the_users_own_wallpaper_wins_over_the_theme(load_settings, monkeypatch, theme):
    # Classic has no wallpaper of its own.
    save_choice(Choice(theme, None))
    monkeypatch.setenv("QTILE_WALLPAPER", "")

    settings = load_settings({"QTILE_WALLPAPER": " ~/Pictures/beach.png "})

    assert settings.wallpaper.image == "~/Pictures/beach.png"


@pytest.mark.parametrize("value", [None, "", "  "])
def test_without_a_wallpaper_of_the_user_the_theme_keeps_its_own(
    load_settings, monkeypatch, value
):
    save_choice(Choice("nord", None))
    monkeypatch.delenv("QTILE_WALLPAPER", raising=False)
    if value is not None:
        monkeypatch.setenv("QTILE_WALLPAPER", value)

    settings = load_settings()

    assert settings.wallpaper is not None
    assert settings.wallpaper == settings.style_of(settings.theme)[2]
    assert settings.wallpaper.image is None
