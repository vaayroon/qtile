"""tools/theme.py: choose a theme and mode, and carry it to the whole desktop."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tools.theme import main

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "theme.py"
RELOAD_QTILE = ("cmd-obj", "-o", "root", "-f", "reload_config")


@pytest.fixture(autouse=True)
def desktop(monkeypatch, tmp_path):
    """Isolated config, data and state dirs; the conftest isolates the state."""
    for name, sub in (
        ("HOME", "home"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_DATA_DIRS", "system"),
    ):
        monkeypatch.setenv(name, str(tmp_path / sub))
    return tmp_path


class Runner:
    """Records commands instead of running them; fails the ones named."""

    def __init__(self, failing: tuple[str, ...] = ()):
        self.calls: list[tuple[str, ...]] = []
        self.failing = failing

    def __call__(self, argv: tuple[str, ...]) -> bool:
        self.calls.append(argv)
        return not any(word in argv for word in self.failing)

    def gsettings(self) -> list[tuple[str, ...]]:
        return [c[3:] for c in self.calls if c[0] == "gsettings"]


def _state() -> dict:
    path = Path(os.environ["XDG_STATE_HOME"]) / "qtile" / "theme.json"
    return json.loads(path.read_text())


def _state_exists() -> bool:
    return (Path(os.environ["XDG_STATE_HOME"]) / "qtile" / "theme.json").exists()


def test_list_shows_every_theme_and_marks_the_current_one(capsys):
    assert main(["list"], run=Runner()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "  classic       Classic (dark)",
        "* nord          Nord (light, dark)",
        "  tahoe         Tahoe (light, dark)",
        "  tahoe-purple  Tahoe Purple (light, dark)",
    ]


def test_show_prints_the_current_theme_and_mode(capsys):
    assert main(["show"], run=Runner()) == 0

    assert capsys.readouterr().out == "nord dark\n"


def test_set_saves_the_choice_writes_the_files_and_reloads(desktop, capsys):
    runner = Runner()

    assert main(["set", "tahoe", "light"], run=runner) == 0

    assert _state() == {"theme": "tahoe", "mode": "light"}
    config = desktop / "config"
    assert (config / "kitty" / "qtile-theme.conf").is_file()
    assert (desktop / "home" / ".config" / "mako" / "qtile-theme").is_file()
    assert (config / "rofi" / "themes" / "qtile.rasi").is_file()
    assert runner.gsettings() == [("color-scheme", "prefer-light")]
    reloads = runner.calls[-3:]
    assert reloads[0] == ("pkill", "-USR1", "-x", "kitty")
    assert reloads[1] == ("makoctl", "reload")
    assert reloads[2][1:] == RELOAD_QTILE
    out = capsys.readouterr().out
    assert "Tahoe, light" in out
    # Nothing is installed in the isolated dirs: each missing theme is named.
    assert "not installed, left as it was: GTK theme MacTahoe-Light," in out


def test_set_keeps_the_current_mode_when_the_theme_has_it():
    assert main(["set", "nord", "light"], run=Runner()) == 0

    assert main(["set", "tahoe"], run=Runner()) == 0
    assert _state() == {"theme": "tahoe", "mode": "light"}

    # Classic is dark only, so it takes its own mode.
    assert main(["set", "classic"], run=Runner()) == 0
    assert _state() == {"theme": "classic", "mode": "dark"}


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["set", "nope"], "unknown theme 'nope'; choose one of: classic, nord,"),
        (["set", "classic", "light"], "Classic has no light mode"),
    ],
)
def test_set_refuses_what_does_not_exist(capsys, argv, message):
    runner = Runner()

    assert main(argv, run=runner) == 2

    assert message in capsys.readouterr().err
    assert not _state_exists()
    assert runner.calls == []


def test_next_goes_through_the_themes_in_list_order_and_wraps_around(capsys):
    assert main(["mode", "light"], run=Runner()) == 0
    seen = []
    for _ in range(4):
        runner = Runner()
        assert main(["next"], run=runner) == 0
        assert runner.calls[-1][1:] == RELOAD_QTILE
        seen.append((_state()["theme"], _state()["mode"]))

    # Classic is dark only, and the theme after it keeps that mode.
    assert seen == [
        ("tahoe", "light"),
        ("tahoe-purple", "light"),
        ("classic", "dark"),
        ("nord", "dark"),
    ]
    assert "Tahoe Purple, light" in capsys.readouterr().out


def test_next_includes_the_personal_themes():
    local = Path(os.environ["QTILE_THEMES_LOCAL_DIR"])
    (local / "ocean.toml").write_text(
        (REPO / "themes" / "classic.toml").read_text().replace("Classic", "Ocean")
    )

    assert main(["next"], run=Runner()) == 0

    assert _state() == {"theme": "ocean", "mode": "dark"}


def test_next_dry_run_changes_nothing(capsys):
    runner = Runner()

    assert main(["--dry-run", "next"], run=runner) == 0

    assert "would choose Tahoe, dark" in capsys.readouterr().out
    assert runner.calls == []
    assert not _state_exists()


def test_mode_toggle_flips_the_current_mode():
    assert main(["mode", "toggle"], run=Runner()) == 0
    assert _state() == {"theme": "nord", "mode": "light"}

    assert main(["mode", "toggle"], run=Runner()) == 0
    assert _state() == {"theme": "nord", "mode": "dark"}


def test_mode_sets_a_mode_and_refuses_one_the_theme_lacks(capsys):
    assert main(["mode", "light"], run=Runner()) == 0
    assert _state() == {"theme": "nord", "mode": "light"}

    assert main(["set", "classic"], run=Runner()) == 0
    assert main(["mode", "toggle"], run=Runner()) == 2
    assert "Classic has no light mode" in capsys.readouterr().err
    assert _state() == {"theme": "classic", "mode": "dark"}


def test_dry_run_prints_the_plan_and_changes_nothing(desktop, capsys):
    runner = Runner()

    assert main(["--dry-run", "set", "tahoe", "light"], run=runner) == 0

    out = capsys.readouterr().out
    assert f"would write {desktop / 'config' / 'kitty' / 'qtile-theme.conf'}" in out
    assert "would run gsettings set org.gnome.desktop.interface color-scheme" in out
    assert "would reload kitty, mako, qtile" in out
    assert runner.calls == []
    assert not _state_exists()
    assert not (desktop / "config").exists()


def test_a_failed_command_is_reported_and_the_rest_still_applies(desktop, capsys):
    runner = Runner(failing=("gsettings",))

    assert main(["set", "tahoe", "dark"], run=runner) == 1

    err = capsys.readouterr().err
    assert "color-scheme prefer-dark failed" in err
    assert _state() == {"theme": "tahoe", "mode": "dark"}
    assert (desktop / "home" / ".config" / "mako" / "qtile-theme").is_file()
    assert runner.calls[-1][1:] == RELOAD_QTILE


def test_an_app_that_is_not_running_is_not_a_failure(capsys):
    runner = Runner(failing=("-USR1", "makoctl"))

    assert main(["set", "nord", "dark"], run=runner) == 0

    assert "not reloaded (not running?): kitty, mako" in capsys.readouterr().out


def test_the_command_runs_on_its_own(tmp_path):
    env = {
        "HOME": str(tmp_path),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "QTILE_THEMES_LOCAL_DIR": str(tmp_path / "local"),
        "PATH": str(tmp_path / "bin"),
    }

    result = subprocess.run(
        [sys.executable, str(TOOL), "show"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "nord dark\n"


def test_a_qtile_that_did_not_reload_is_a_failure(capsys):
    runner = Runner(failing=("reload_config",))

    assert main(["set", "nord", "light"], run=runner) == 1

    err = capsys.readouterr().err
    assert "Qtile did not reload; reload it with mod+shift+r" in err
    assert _state() == {"theme": "nord", "mode": "light"}


def test_a_choice_that_cannot_be_saved_is_reported_and_the_rest_applies(
    monkeypatch, capsys, desktop
):
    def unwritable(*_args):
        raise PermissionError("read-only state dir")

    monkeypatch.setattr("tools.theme.save_choice", unwritable)
    runner = Runner()

    assert main(["set", "tahoe", "dark"], run=runner) == 1

    assert "cannot save the choice: read-only state dir" in capsys.readouterr().err
    assert (desktop / "config" / "kitty" / "qtile-theme.conf").is_file()
    assert runner.gsettings() == [("color-scheme", "prefer-dark")]
