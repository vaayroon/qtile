"""Applying a theme to the rest of the desktop: kitty, mako, rofi, GTK, Qt."""

import re
from pathlib import Path

import pytest
from src.utils import desktop_theme as dt
from src.utils import themes

REPO = Path(__file__).resolve().parents[2]
HEX = r"#[0-9A-Fa-f]{6}"


@pytest.fixture(scope="module")
def shipped() -> dict[str, themes.Theme]:
    return themes.load_themes(REPO / "themes")


def _look(shipped, key, mode):
    theme = shipped[key]
    return theme.palettes[mode], theme.desktops.get(mode)


def _values(text: str, sep: str = " ") -> dict[str, str]:
    pairs = (
        line.split(sep, 1)
        for line in text.splitlines()
        if line and not line.startswith("#") and sep in line
    )
    return {k.strip(): v.strip() for k, v in pairs}


# --- kitty -------------------------------------------------------------------


def test_kitty_takes_the_palette(shipped):
    palette, _ = _look(shipped, "nord", "dark")

    colours = _values(dt.kitty_colours(palette, "dark"))

    assert colours["background"] == palette.bg
    assert colours["foreground"] == palette.text
    assert colours["cursor"] == palette.accent
    assert colours["selection_background"] == palette.accent
    assert colours["selection_foreground"] == palette.on_accent
    assert colours["active_tab_background"] == palette.accent
    assert all(f"color{i}" in colours for i in range(16))
    assert all(re.fullmatch(HEX, value) for value in colours.values())


@pytest.mark.parametrize(
    ("key", "mode"),
    [(k, m) for k in ("nord", "tahoe", "tahoe-purple") for m in ("light", "dark")],
)
def test_terminal_colours_read_on_the_background(shipped, key, mode):
    palette, _ = _look(shipped, key, mode)
    colours = _values(dt.kitty_colours(palette, mode))

    # red, green, yellow, blue, magenta, cyan and their bright versions.
    for index in (*range(1, 7), *range(9, 15)):
        ratio = themes.contrast(colours[f"color{index}"], palette.bg)
        assert ratio >= 4.5, (key, mode, index, ratio)


# --- mako --------------------------------------------------------------------


def test_mako_takes_the_palette_without_sections(shipped):
    palette, _ = _look(shipped, "nord", "light")

    text = dt.mako_colours(palette)
    options = _values(text, "=")

    assert options["background-color"] == palette.surface
    assert options["text-color"] == palette.text
    assert options["border-color"] == palette.line
    assert options["progress-color"] == f"over {palette.accent}"
    # Included at the top of the user's config: a section here would capture
    # the global options that follow the include.
    assert "[" not in text


# --- rofi --------------------------------------------------------------------


def test_rofi_theme_names_the_palette_colours(shipped):
    palette, _ = _look(shipped, "tahoe", "dark")

    text = dt.rofi_theme(palette)

    for role in ("bg", "surface", "text", "muted", "line", "accent", "on_accent"):
        assert f"{getattr(palette, role)};" in text, role
    assert text.count("{") == text.count("}")


# --- Kvantum -----------------------------------------------------------------


def test_kvantum_config_names_the_theme():
    assert dt.kvantum_config("MacTahoeDark") == "[General]\ntheme=MacTahoeDark\n"


# --- the plan ----------------------------------------------------------------


def _everything_installed(_kind: str, _name: str) -> bool:
    return True


def _nothing_installed(_kind: str, _name: str) -> bool:
    return False


def test_the_plan_writes_its_own_files_only(shipped, tmp_path):
    palette, desktop = _look(shipped, "nord", "dark")

    plan = dt.plan(palette, desktop, "dark", tmp_path, _everything_installed)

    assert {f.path.relative_to(tmp_path).as_posix() for f in plan.files} == {
        "kitty/qtile-theme.conf",
        "mako/qtile-theme",
        "rofi/themes/qtile.rasi",
        "Kvantum/kvantum.kvconfig",
    }


def test_the_plan_sets_the_gtk_icon_and_cursor_themes(shipped, tmp_path):
    palette, desktop = _look(shipped, "nord", "dark")

    plan = dt.plan(palette, desktop, "dark", tmp_path, _everything_installed)

    interface = ("gsettings", "set", "org.gnome.desktop.interface")
    assert plan.commands == (
        (*interface, "color-scheme", "prefer-dark"),
        (*interface, "gtk-theme", "MacTahoe-Dark-blue-nord"),
        (*interface, "icon-theme", "MacTahoe-nord-dark"),
        (*interface, "cursor-theme", "MacTahoe-cursors"),
    )
    assert plan.skipped == ()


def test_a_light_mode_prefers_light(shipped, tmp_path):
    palette, desktop = _look(shipped, "tahoe", "light")

    plan = dt.plan(palette, desktop, "light", tmp_path, _everything_installed)

    assert plan.commands[0][-2:] == ("color-scheme", "prefer-light")


def test_themes_that_are_not_installed_are_skipped_and_named(shipped, tmp_path):
    palette, desktop = _look(shipped, "nord", "dark")

    plan = dt.plan(palette, desktop, "dark", tmp_path, _nothing_installed)

    # The colour scheme needs no theme; the rest would break GTK and Qt apps.
    assert [c[-2] for c in plan.commands] == ["color-scheme"]
    assert "Kvantum/kvantum.kvconfig" not in {
        f.path.relative_to(tmp_path).as_posix() for f in plan.files
    }
    assert plan.skipped == (
        "GTK theme MacTahoe-Dark-blue-nord",
        "icon theme MacTahoe-nord-dark",
        "cursor theme MacTahoe-cursors",
        "Kvantum theme MacTahoeDark",
    )


def test_a_theme_without_desktop_themes_leaves_gtk_and_qt_alone(shipped, tmp_path):
    palette, desktop = _look(shipped, "classic", "dark")

    plan = dt.plan(palette, desktop, "dark", tmp_path, _everything_installed)

    assert desktop is None
    assert plan.commands == ()
    assert len(plan.files) == 3


# --- installed themes ------------------------------------------------------------


@pytest.fixture
def data_dirs(monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")


def test_installed_finds_each_kind_where_it_lives(data_dirs):
    _touch(data_dirs / "data" / "themes" / "Gtk1" / "gtk-3.0" / "gtk.css")
    _touch(data_dirs / "home" / ".themes" / "Gtk2" / "gtk-3.0" / "gtk.css")
    _touch(data_dirs / "system" / "icons" / "Icons1" / "index.theme")
    (data_dirs / "data" / "icons" / "Cursor1" / "cursors").mkdir(parents=True)
    _touch(data_dirs / "config" / "Kvantum" / "Kv1" / "Kv1.kvconfig")
    _touch(data_dirs / "system" / "Kvantum" / "Kv2" / "Kv2.kvconfig")

    found = dt.installed

    assert found("gtk", "Gtk1") and found("gtk", "Gtk2")
    assert found("icons", "Icons1")
    assert found("cursor", "Cursor1")
    assert found("kvantum", "Kv1") and found("kvantum", "Kv2")
    assert not found("gtk", "Icons1")
    assert not found("cursor", "Icons1")
    assert not found("icons", "Missing")


# --- applying the plan ---------------------------------------------------------


def test_apply_writes_the_files_and_runs_the_commands(tmp_path):
    target = tmp_path / "kitty" / "qtile-theme.conf"
    plan = dt.Plan(
        files=(dt.GeneratedFile(target, "background #000000\n"),),
        commands=(("gsettings", "set", "a", "b", "c"),),
        skipped=(),
    )
    ran = []

    failures = dt.apply(plan, lambda argv: ran.append(argv) or True)

    assert target.read_text() == "background #000000\n"
    assert ran == [("gsettings", "set", "a", "b", "c")]
    assert failures == []
    assert [p.name for p in target.parent.iterdir()] == ["qtile-theme.conf"]


def test_apply_reports_failures_and_keeps_going(tmp_path):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where a directory should be")
    plan = dt.Plan(
        files=(
            dt.GeneratedFile(blocked / "theme", "x"),
            dt.GeneratedFile(tmp_path / "ok" / "theme", "y"),
        ),
        commands=(("false",), ("true",)),
        skipped=(),
    )

    failures = dt.apply(plan, lambda argv: argv != ("false",))

    assert (tmp_path / "ok" / "theme").read_text() == "y"
    assert len(failures) == 2
    assert str(blocked / "theme") in failures[0]
    assert "false" in failures[1]


def test_run_command_reports_a_missing_program():
    assert dt.run_command(("no-such-program-for-qtile-tests",)) is False
    assert dt.run_command(("true",)) is True
