"""Theme files, the saved choice, and the palette Qtile ends up with."""

import json
import logging
from dataclasses import asdict, fields
from pathlib import Path

import pytest
from src.utils import themes
from src.utils.palette import CLASSIC, Palette

REPO = Path(__file__).resolve().parents[2]
ROLES = [f.name for f in fields(Palette)]


def _palette_toml(**overrides: str) -> str:
    values = {**asdict(CLASSIC), **overrides}
    return "\n".join(f'{role} = "{value}"' for role, value in values.items())


def _write_theme(directory: Path, key: str, body: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{key}.toml"
    path.write_text(body)
    return path


def _dark_only(name: str = "One Dark Pro Darker", **overrides: str) -> str:
    header = f'name = "{name}"\ndefault_mode = "dark"\n\n'
    return f"{header}[dark]\n{_palette_toml(**overrides)}\n"


@pytest.fixture
def caplog_qtile(caplog):
    caplog.set_level(logging.WARNING, logger="libqtile")
    return caplog


# --- the shipped themes -------------------------------------------------------


@pytest.fixture(scope="module")
def shipped() -> dict[str, themes.Theme]:
    return themes.load_themes(REPO / "themes")


def test_the_repo_ships_classic_tahoe_tahoe_purple_and_nord(shipped):
    assert sorted(shipped) == ["classic", "nord", "tahoe", "tahoe-purple"]


def test_the_repo_themes_load_without_warnings(caplog_qtile):
    # Their contrast is checked here, so a config load does not log it.
    themes.load_themes(REPO / "themes")

    assert caplog_qtile.records == []


def test_nord_is_the_default(shipped):
    assert themes.DEFAULT_THEME == "nord"
    assert themes.DEFAULT_THEME in shipped


def test_classic_keeps_the_built_in_palette(shipped):
    classic = shipped["classic"]

    assert classic.modes == ("dark",)
    assert classic.palettes["dark"] == CLASSIC


@pytest.mark.parametrize(
    ("key", "name", "accent"),
    [
        ("tahoe", "Tahoe", "#0088FF"),
        ("tahoe-purple", "Tahoe Purple", "#9A57A3"),
        ("nord", "Nord", "#4C7BD9"),
    ],
)
def test_mactahoe_themes_offer_light_and_dark_with_their_accent(
    shipped, key, name, accent
):
    theme = shipped[key]

    assert theme.name == name
    assert set(theme.modes) == {"light", "dark"}
    assert theme.default_mode == "dark"
    assert {theme.palettes[m].accent for m in theme.modes} == {accent}


@pytest.mark.parametrize(
    ("key", "mode", "gtk", "icons", "kvantum"),
    [
        ("tahoe", "dark", "MacTahoe-Dark", "MacTahoe-dark", "MacTahoeDark"),
        ("tahoe", "light", "MacTahoe-Light", "MacTahoe-light", "MacTahoe"),
        (
            "tahoe-purple",
            "dark",
            "MacTahoe-Dark-purple",
            "MacTahoe-purple-dark",
            "MacTahoeDark",
        ),
        (
            "tahoe-purple",
            "light",
            "MacTahoe-Light-purple",
            "MacTahoe-purple-light",
            "MacTahoe",
        ),
        (
            "nord",
            "dark",
            "MacTahoe-Dark-blue-nord",
            "MacTahoe-nord-dark",
            "MacTahoeDark",
        ),
        (
            "nord",
            "light",
            "MacTahoe-Light-blue-nord",
            "MacTahoe-nord-light",
            "MacTahoe",
        ),
    ],
)
def test_mactahoe_themes_name_their_desktop_themes(
    shipped, key, mode, gtk, icons, kvantum
):
    desktop = shipped[key].desktops[mode]

    assert desktop == themes.Desktop(
        gtk_theme=gtk,
        icon_theme=icons,
        cursor_theme="MacTahoe-cursors",
        kvantum_theme=kvantum,
    )


def test_classic_leaves_the_desktop_themes_alone(shipped):
    assert shipped["classic"].desktops == {}


# The wallpapers of mockup v4: a base gradient and three glows per theme.
_TAHOE_GLOW = ("#0088FF", "#6FC3FF", "#B7A6FF")
_PURPLE_GLOW = ("#9A57A3", "#D59BD8", "#F2B6A0")
_NORD_GLOW = ("#4C7BD9", "#8FB3E8", "#82AC5D")


@pytest.mark.parametrize(
    ("key", "mode", "top", "bottom", "glow"),
    [
        ("tahoe", "dark", "#282828", "#282828", _TAHOE_GLOW),
        ("tahoe", "light", "#FFFFFF", "#F5F5F5", _TAHOE_GLOW),
        ("tahoe-purple", "dark", "#282828", "#282828", _PURPLE_GLOW),
        ("tahoe-purple", "light", "#FFFFFF", "#F5F5F5", _PURPLE_GLOW),
        ("nord", "dark", "#23272F", "#23272F", _NORD_GLOW),
        ("nord", "light", "#FFFFFF", "#F3F4F6", _NORD_GLOW),
    ],
)
def test_mactahoe_themes_have_the_mockup_wallpapers(
    shipped, key, mode, top, bottom, glow
):
    assert shipped[key].wallpapers[mode] == themes.Wallpaper(
        top=top, bottom=bottom, glow=glow
    )


def test_classic_has_no_wallpaper(shipped):
    assert shipped["classic"].wallpapers == {}


def test_a_theme_can_use_an_image_of_your_own(tmp_path):
    body = _dark_only() + '\n[dark.wallpaper]\nimage = "~/Pictures/beach.png"\n'
    _write_theme(tmp_path, "mine", body)

    theme = themes.load_themes(tmp_path)["mine"]

    assert theme.wallpapers["dark"] == themes.Wallpaper(image="~/Pictures/beach.png")


@pytest.mark.parametrize(
    ("key", "mode"),
    [
        (key, mode)
        for key in ("tahoe", "tahoe-purple", "nord")
        for mode in ("light", "dark")
    ],
)
def test_mactahoe_themes_meet_wcag_contrast(shipped, key, mode):
    assert themes.contrast_problems(shipped[key].palettes[mode]) == []


def test_classic_has_only_its_known_low_contrast_pairs(shipped):
    # Kept from the old look: the prompt text and TreeTab's inactive tabs.
    problems = themes.contrast_problems(shipped["classic"].palettes["dark"])

    assert [(p.foreground, p.background) for p in problems] == [
        ("prompt_text", "surface"),
        ("tree_inactive_fg", "tree_inactive_bg"),
    ]


# --- contrast ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "ratio"),
    [
        ("#000000", "#ffffff", 21.0),
        ("#ffffff", "#ffffff", 1.0),
        ("#777777", "#ffffff", 4.48),
    ],
)
def test_contrast_follows_wcag(a, b, ratio):
    assert themes.contrast(a, b) == pytest.approx(ratio, abs=0.01)
    assert themes.contrast(b, a) == pytest.approx(ratio, abs=0.01)


@pytest.mark.parametrize(
    ("colour", "dark"),
    [("#000000", True), ("#1D2025", True), ("#F3F4F6", False), ("#FFFFFF", False)],
)
def test_a_colour_is_dark_when_white_reads_better_on_it(colour, dark):
    assert themes.is_dark(colour) is dark


def test_every_role_a_rule_names_exists():
    named = {r.foreground for r in themes.CONTRAST_RULES} | {
        r.background for r in themes.CONTRAST_RULES
    }
    assert named <= set(ROLES)


def test_the_bar_colours_are_checked():
    pairs = {(r.foreground, r.background) for r in themes.CONTRAST_RULES}

    # Values, their icons, the focused workspace's pill and its icon, borders.
    assert {
        ("text", "bg"),
        ("muted", "bg"),
        ("accent", "bg"),
        ("on_accent", "accent"),
        ("alert", "bg"),
        ("floating", "screen_bg"),
        # TreeTab writes its section titles on the panel.
        ("tree_inactive_fg", "tree_bg"),
    } <= pairs


@pytest.mark.parametrize(
    ("bg", "alert"),
    [("#1D2025", "#FF6B6B"), ("#F3F4F6", "#C4271F")],
)
def test_a_theme_without_an_alert_colour_gets_one_it_can_show(tmp_path, bg, alert):
    # Personal themes written before the role existed must keep loading.
    body = "\n".join(
        line for line in _dark_only(bg=bg).splitlines() if not line.startswith("alert")
    )
    _write_theme(tmp_path, "mine", body)

    palette = themes.load_themes(tmp_path)["mine"].palettes["dark"]

    assert palette.alert == alert
    assert themes.contrast(alert, bg) >= 4.5


def test_a_theme_without_a_floating_colour_uses_its_accent(tmp_path, caplog_qtile):
    # As before the role existed: every focused window has the same border.
    body = _dark_only(accent="#4C7BD9")
    body = "\n".join(x for x in body.splitlines() if not x.startswith("floating"))
    _write_theme(tmp_path, "mine", body)

    palette = themes.load_themes(tmp_path)["mine"].palettes["dark"]

    assert palette.floating == "#4C7BD9"
    assert "floating" not in caplog_qtile.text


def test_the_shipped_themes_tell_floating_windows_apart(shipped):
    for theme in shipped.values():
        for palette in theme.palettes.values():
            assert palette.floating != palette.accent, theme.key
            assert themes.contrast(palette.floating, palette.screen_bg) >= 3


def test_a_wrong_alert_colour_is_refused(tmp_path, caplog_qtile):
    _write_theme(tmp_path, "mine", _dark_only(alert="red"))

    assert themes.load_themes(tmp_path) == {}
    assert "'alert' is not a #RRGGBB colour" in caplog_qtile.text


# --- loading theme files -----------------------------------------------------


def test_a_theme_may_offer_one_mode_only(tmp_path):
    _write_theme(tmp_path, "one-dark-pro-darker", _dark_only())

    theme = themes.load_themes(tmp_path)["one-dark-pro-darker"]

    assert theme.modes == ("dark",)
    assert theme.desktops == {}


def test_a_local_theme_replaces_a_shipped_one_with_the_same_file_name(tmp_path):
    _write_theme(tmp_path / "base", "nord", _dark_only("Nord", accent="#123456"))
    _write_theme(tmp_path / "local", "nord", _dark_only("My Nord", accent="#654321"))
    _write_theme(tmp_path / "local", "mine", _dark_only("Mine"))

    loaded = themes.load_themes(tmp_path / "base", tmp_path / "local")

    assert loaded["nord"].name == "My Nord"
    assert loaded["nord"].palettes["dark"].accent == "#654321"
    assert loaded["mine"].name == "Mine"


def test_a_missing_directory_adds_no_theme(tmp_path):
    assert themes.load_themes(tmp_path / "nope") == {}


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("name = ", "invalid TOML"),
        (_dark_only().replace('accent = "#117af0"\n', ""), "missing colour 'accent'"),
        (_dark_only(accent="#12345"), "'accent' is not a #RRGGBB colour"),
        (_dark_only(accent="117af0"), "'accent' is not a #RRGGBB colour"),
        (_dark_only(accent="#117af0\\n"), "'accent' is not a #RRGGBB colour"),
        (_dark_only() + 'acent = "#117af0"\n', "unknown key 'acent'"),
        (
            _dark_only().replace('default_mode = "dark"', 'default_mode = "light"'),
            "default_mode",
        ),
        (_dark_only().replace('name = "One Dark Pro Darker"\n', ""), "'name'"),
        ('name = "Empty"\ndefault_mode = "dark"\n', "no light or dark mode"),
        (
            _dark_only() + '\n[dark.desktop]\ngtk_theme = "X"\n',
            "missing 'icon_theme'",
        ),
        (
            _dark_only()
            + '\n[dark.wallpaper]\ntop = "#000000"\nbottom = "#000000"\n'
            + 'glow = ["#111111", "#222222"]\n',
            "'glow' must be 3 #RRGGBB colours",
        ),
        (
            _dark_only()
            + '\n[dark.wallpaper]\ntop = "#000000"\nbottom = "#000000"\n'
            + 'glow = ["#111111", "#222222", "333333"]\n',
            "'glow' must be 3 #RRGGBB colours",
        ),
        (
            _dark_only() + '\n[dark.wallpaper]\ntop = "#000000"\n'
            'glow = ["#111111", "#222222", "#333333"]\n',
            "[dark.wallpaper] is missing 'bottom'",
        ),
        (
            _dark_only() + '\n[dark.wallpaper]\ntop = "black"\nbottom = "#000000"\n'
            'glow = ["#111111", "#222222", "#333333"]\n',
            "[dark.wallpaper] 'top' is not a #RRGGBB colour",
        ),
        (
            _dark_only() + '\n[dark.wallpaper]\nimage = "/x.png"\ntop = "#000000"\n',
            "[dark.wallpaper] has either 'image' or 'top', 'bottom' and 'glow'",
        ),
        (
            _dark_only() + '\n[dark.wallpaper]\nimage = ""\n',
            "'image' must be a non-empty string",
        ),
        (
            _dark_only() + '\n[dark.wallpaper]\npicture = "/x.png"\n',
            "[dark.wallpaper] has unknown key 'picture'",
        ),
    ],
    ids=[
        "toml",
        "missing-role",
        "short-hex",
        "no-hash",
        "newline",
        "typo",
        "default-mode",
        "no-name",
        "no-mode",
        "desktop",
        "two-glows",
        "glow-no-hash",
        "no-bottom",
        "top-name",
        "image-and-colours",
        "empty-image",
        "wallpaper-typo",
    ],
)
def test_a_broken_theme_is_skipped_and_named_in_the_log(
    tmp_path, caplog_qtile, body, message
):
    path = _write_theme(tmp_path, "broken", body)
    _write_theme(tmp_path, "fine", _dark_only("Fine"))

    loaded = themes.load_themes(tmp_path)

    assert sorted(loaded) == ["fine"]
    logged = " ".join(r.getMessage() for r in caplog_qtile.records)
    assert str(path) in logged
    assert message in logged


def test_a_low_contrast_theme_still_loads_and_warns(tmp_path, caplog_qtile):
    _write_theme(tmp_path, "dim", _dark_only("Dim", text="#111111"))

    loaded = themes.load_themes(tmp_path)

    assert "dim" in loaded
    logged = " ".join(r.getMessage() for r in caplog_qtile.records)
    assert "text on bg" in logged


# --- the saved choice --------------------------------------------------------


def test_the_choice_lives_in_the_xdg_state_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))

    assert themes.state_path() == tmp_path / "qtile" / "theme.json"


def test_without_xdg_state_home_the_choice_lives_in_local_state(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_STATE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert themes.state_path() == tmp_path / ".local" / "state" / "qtile" / "theme.json"


def test_a_saved_choice_is_read_back(tmp_path):
    path = tmp_path / "qtile" / "theme.json"

    themes.save_choice(themes.Choice("nord", "light"), path)

    assert themes.read_choice(path) == themes.Choice("nord", "light")
    assert json.loads(path.read_text()) == {"theme": "nord", "mode": "light"}
    assert [p.name for p in path.parent.iterdir()] == ["theme.json"]


def test_no_saved_choice_means_the_default_theme(tmp_path):
    assert themes.read_choice(tmp_path / "theme.json") == themes.Choice("nord", None)


@pytest.mark.parametrize(
    "content", ["{", "[]", '{"theme": 3}', '{"theme": "nord", "mode": "dim"}']
)
def test_an_unreadable_choice_means_the_default_theme_and_a_warning(
    tmp_path, caplog_qtile, content
):
    path = tmp_path / "theme.json"
    path.write_text(content)

    assert themes.read_choice(path) == themes.Choice("nord", None)
    assert any(str(path) in r.getMessage() for r in caplog_qtile.records)


# --- choosing the palette ----------------------------------------------------


@pytest.fixture
def two_themes(tmp_path) -> dict[str, themes.Theme]:
    _write_theme(tmp_path, "nord", _dark_only("Fallback"))
    _write_theme(
        tmp_path,
        "duo",
        'name = "Duo"\ndefault_mode = "light"\n\n'
        f"[light]\n{_palette_toml(accent='#0000aa')}\n\n"
        f"[dark]\n{_palette_toml(accent='#aaaaff')}\n",
    )
    return themes.load_themes(tmp_path)


def test_the_saved_mode_picks_the_palette(two_themes):
    chosen = themes.resolve(two_themes, themes.Choice("duo", "dark"))

    assert (chosen.theme.name, chosen.mode, chosen.palette.accent) == (
        "Duo",
        "dark",
        "#aaaaff",
    )


def test_no_saved_mode_means_the_themes_default_mode(two_themes):
    chosen = themes.resolve(two_themes, themes.Choice("duo", None))

    assert (chosen.mode, chosen.palette.accent) == ("light", "#0000aa")


def test_a_mode_the_theme_lacks_falls_back_to_its_default(two_themes, caplog_qtile):
    chosen = themes.resolve(two_themes, themes.Choice("nord", "light"))

    assert chosen.mode == "dark"
    assert any("light" in r.getMessage() for r in caplog_qtile.records)


def test_an_unknown_theme_falls_back_to_the_default_theme(two_themes, caplog_qtile):
    chosen = themes.resolve(two_themes, themes.Choice("gone", "dark"))

    assert chosen.theme.name == "Fallback"
    assert any("gone" in r.getMessage() for r in caplog_qtile.records)


def test_qtile_starts_with_nord_dark_when_nothing_was_chosen():
    nord = themes.load_themes(REPO / "themes")["nord"]

    assert themes.active_palette() == nord.palettes["dark"]
    assert themes.active_look() == (nord.palettes["dark"], nord.desktops["dark"])


def test_the_classic_theme_has_no_desktop_themes_to_apply():
    themes.save_choice(themes.Choice("classic", None), themes.state_path())

    assert themes.active_look() == (CLASSIC, None)


def test_qtile_starts_with_the_saved_theme_and_mode():
    themes.save_choice(themes.Choice("nord", "light"), themes.state_path())

    palette = themes.active_palette()

    assert palette == themes.load_themes(REPO / "themes")["nord"].palettes["light"]


def test_qtile_gets_the_wallpaper_of_the_saved_theme_and_mode():
    themes.save_choice(themes.Choice("tahoe", "light"), themes.state_path())

    wallpaper = themes.active_wallpaper()

    assert wallpaper == themes.load_themes(REPO / "themes")["tahoe"].wallpapers["light"]


def test_qtile_reads_the_theme_files_once_for_colours_and_wallpaper(monkeypatch):
    themes.save_choice(themes.Choice("nord", "light"), themes.state_path())
    loads = []
    real = themes.load_themes

    def counting(*dirs):
        loads.append(dirs)
        return real(*dirs)

    monkeypatch.setattr(themes, "load_themes", counting)

    palette, desktop, wallpaper = themes.active_style()

    nord = real(REPO / "themes")["nord"]
    assert (palette, desktop, wallpaper) == (
        nord.palettes["light"],
        nord.desktops["light"],
        nord.wallpapers["light"],
    )
    assert len(loads) == 1


def test_the_active_theme_tells_its_name_and_mode():
    themes.save_choice(themes.Choice("nord", "light"), themes.state_path())
    chosen = themes.active_theme()
    assert (chosen.theme.name, chosen.mode) == ("Nord", "light")
    assert themes.style_of(chosen) == themes.active_style()


def test_a_theme_without_a_wallpaper_gives_none():
    themes.save_choice(themes.Choice("classic", None), themes.state_path())

    assert themes.active_wallpaper() is None


def test_a_crash_while_loading_themes_gives_no_wallpaper(monkeypatch, caplog_qtile):
    def boom(*_dirs):
        raise RuntimeError("boom")

    monkeypatch.setattr(themes, "load_themes", boom)

    assert themes.active_wallpaper() is None
    assert "cannot pick a theme" in caplog_qtile.text


def test_without_any_theme_file_qtile_still_gets_the_classic_palette(
    monkeypatch, tmp_path, caplog_qtile
):
    monkeypatch.setattr(themes, "theme_dirs", lambda: (tmp_path / "none",))
    themes.save_choice(themes.Choice("nord", "dark"), themes.state_path())

    assert themes.active_look() == (CLASSIC, None)
    assert any("nord" in r.getMessage() for r in caplog_qtile.records)


def test_a_crash_while_loading_themes_still_gives_the_classic_palette(
    monkeypatch, caplog_qtile
):
    def boom(*_dirs):
        raise RuntimeError("boom")

    monkeypatch.setattr(themes, "load_themes", boom)

    assert themes.active_palette() == CLASSIC
    assert caplog_qtile.records


def test_local_themes_are_kept_out_of_git(monkeypatch):
    monkeypatch.delenv(themes.LOCAL_DIR_ENV)

    assert "themes.local/" in (REPO / ".gitignore").read_text().splitlines()
    assert themes.theme_dirs() == (REPO / "themes", REPO / "themes.local")


def test_the_local_themes_directory_can_be_moved(monkeypatch, tmp_path):
    monkeypatch.setenv(themes.LOCAL_DIR_ENV, str(tmp_path))
    _write_theme(tmp_path, "nord", _dark_only("Mine", accent="#123456"))

    assert themes.theme_dirs() == (REPO / "themes", tmp_path)
    assert themes.active_palette().accent == "#123456"


class _FullOnClose:
    """A file whose close fails like a full disk, after closing for real."""

    def __init__(self, handle):
        self.handle = handle

    def write(self, text):
        return self.handle.write(text)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.handle.close()
        raise OSError(28, "No space left on device")


def _fail_on_write(monkeypatch):
    def dump(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(themes.json, "dump", dump)


def _fail_on_close(monkeypatch):
    real_fdopen = themes.os.fdopen
    monkeypatch.setattr(
        themes.os, "fdopen", lambda fd, mode: _FullOnClose(real_fdopen(fd, mode))
    )


def _fail_on_rename(monkeypatch):
    def replace(*_args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(themes.os, "replace", replace)


@pytest.mark.parametrize(
    "fail",
    [_fail_on_write, _fail_on_close, _fail_on_rename],
    ids=["write", "close", "rename"],
)
def test_a_failed_save_keeps_the_previous_choice_and_leaves_no_temp_file(
    monkeypatch, tmp_path, fail
):
    path = tmp_path / "theme.json"
    themes.save_choice(themes.Choice("nord", "dark"), path)
    fail(monkeypatch)

    with pytest.raises(OSError):
        themes.save_choice(themes.Choice("tahoe", "light"), path)

    monkeypatch.undo()
    assert themes.read_choice(path) == themes.Choice("nord", "dark")
    assert [p.name for p in tmp_path.iterdir()] == ["theme.json"]


def test_a_home_relative_local_directory_is_expanded(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv(themes.LOCAL_DIR_ENV, "~/my-themes")

    assert themes.theme_dirs()[1] == tmp_path / "my-themes"


def test_an_unknown_user_in_the_local_directory_keeps_the_saved_theme(
    monkeypatch, caplog_qtile
):
    monkeypatch.setenv(themes.LOCAL_DIR_ENV, "~nobody-by-this-name/themes")
    themes.save_choice(themes.Choice("nord", "light"), themes.state_path())

    palette = themes.active_palette()

    assert palette == themes.load_themes(REPO / "themes")["nord"].palettes["light"]
    assert any("~nobody-by-this-name" in r.getMessage() for r in caplog_qtile.records)


def test_a_local_directory_set_but_missing_is_logged(
    monkeypatch, tmp_path, caplog_qtile
):
    missing = tmp_path / "typo"
    monkeypatch.setenv(themes.LOCAL_DIR_ENV, str(missing))

    themes.active_palette()

    assert any(str(missing) in r.getMessage() for r in caplog_qtile.records)
