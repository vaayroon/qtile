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

    # All but black (0): programs write secondary text in white and grey too.
    for index in range(1, 16):
        ratio = themes.contrast(colours[f"color{index}"], palette.bg)
        assert ratio >= 4.5, (key, mode, index, ratio)


@pytest.mark.parametrize("key", ["nord", "tahoe", "tahoe-purple"])
def test_light_modes_use_the_icons_for_a_light_bar(shipped, key):
    # MacTahoe without -light draws the tray icons in white, for a dark bar.
    _, desktop = _look(shipped, key, "light")

    assert desktop.icon_theme.endswith("-light")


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


def test_kvantum_config_changes_only_the_theme_line():
    # kvantummanager keeps per-app themes in the same file.
    existing = "[General]\ntheme=KvGnome\nother=1\n\n[Applications]\nKvFlat=vlc\n"

    assert dt.kvantum_config("MacTahoe", existing) == (
        "[General]\ntheme=MacTahoe\nother=1\n\n[Applications]\nKvFlat=vlc\n"
    )


def test_kvantum_config_adds_the_theme_to_a_file_without_it():
    assert dt.kvantum_config("MacTahoe", "[Applications]\nKvFlat=vlc\n") == (
        "[General]\ntheme=MacTahoe\n\n[Applications]\nKvFlat=vlc\n"
    )
    assert dt.kvantum_config("MacTahoe", "[General]\nother=1\n") == (
        "[General]\ntheme=MacTahoe\nother=1\n"
    )


def test_the_plan_keeps_the_rest_of_the_kvantum_config(shipped, tmp_path):
    palette, desktop = _look(shipped, "nord", "dark")
    config = tmp_path / "Kvantum" / "kvantum.kvconfig"
    config.parent.mkdir()
    config.write_text("[General]\ntheme=KvGnome\n\n[Applications]\nKvFlat=vlc\n")

    plan = dt.plan(palette, desktop, "dark", tmp_path, _everything_installed)

    (kvantum,) = [f for f in plan.files if f.path == config]
    assert kvantum.text == (
        "[General]\ntheme=MacTahoeDark\n\n[Applications]\nKvFlat=vlc\n"
    )


# --- the plan ----------------------------------------------------------------


def _everything_installed(_kind: str, _name: str) -> bool:
    return True


def _nothing_installed(_kind: str, _name: str) -> bool:
    return False


def test_the_plan_writes_its_own_files_only(shipped, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    palette, desktop = _look(shipped, "nord", "dark")
    config = tmp_path / "config"

    plan = dt.plan(palette, desktop, "dark", config, _everything_installed)

    assert {f.path for f in plan.files} == {
        config / "kitty" / "qtile-theme.conf",
        config / "rofi" / "themes" / "qtile.rasi",
        config / "Kvantum" / "kvantum.kvconfig",
        # mako's include takes only ~/ or absolute paths, so its file stays at
        # the path the shipped config names, whatever XDG_CONFIG_HOME says.
        tmp_path / "home" / ".config" / "mako" / "qtile-theme",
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
    assert "kvantum.kvconfig" not in {f.path.name for f in plan.files}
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
    # MacTahoe ships its dark variant inside the base theme's directory.
    _touch(data_dirs / "config" / "Kvantum" / "MacTahoe" / "MacTahoeDark.kvconfig")
    (data_dirs / "config" / "Kvantum" / "Empty").mkdir()

    found = dt.installed

    assert found("gtk", "Gtk1") and found("gtk", "Gtk2")
    assert found("icons", "Icons1")
    assert found("cursor", "Cursor1")
    assert found("kvantum", "Kv1") and found("kvantum", "Kv2")
    assert found("kvantum", "MacTahoeDark")
    assert not found("kvantum", "MacTahoe")
    assert not found("kvantum", "Empty")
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


def test_run_command_reports_a_missing_program_and_a_failing_one():
    assert dt.run_command(("no-such-program-for-qtile-tests",)) is False
    assert dt.run_command(("false",)) is False
    assert dt.run_command(("true",)) is True


def test_apply_writes_through_a_symlinked_file(tmp_path):
    # A config kept in a dotfiles repo and linked into ~/.config stays linked.
    dotfiles = tmp_path / "dotfiles" / "kvantum.kvconfig"
    dotfiles.parent.mkdir()
    dotfiles.write_text("old")
    link = tmp_path / "config" / "kvantum.kvconfig"
    link.parent.mkdir()
    link.symlink_to(dotfiles)
    plan = dt.Plan(files=(dt.GeneratedFile(link, "new"),), commands=(), skipped=())

    assert dt.apply(plan, lambda _argv: True) == []

    assert link.is_symlink()
    assert dotfiles.read_text() == "new"


# --- what includes the generated files -----------------------------------------


def _settings(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_the_scratchpad_terminal_keeps_its_own_colours():
    # The theme is opt-in in every terminal: the line is there to uncomment.
    path = REPO / "src" / "assets" / "scratchpad" / "kitty.conf"
    lines = _settings(path)

    assert "background #1a1b26" in lines
    assert not any(line.startswith("include") for line in lines)
    assert "# include ~/.config/kitty/qtile-theme.conf" in path.read_text()
