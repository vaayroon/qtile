"""Bar composition over the REAL ``src/modules/widgets.py``.

The module is loaded from disk under a throwaway name with ``src`` on
``sys.path`` and ``dotenv.dotenv_values`` stubbed, so the developer's own
``.env`` never leaks into the toggles. ``get_my_net_ip`` is patched so no
network probing runs. Every ``QTILE_WIDGET_*`` toggle is cleared first: the
tests must not depend on the developer's shell.
"""

import importlib.util
import itertools
import logging
import sys
from pathlib import Path

import pytest

pytest.importorskip("libqtile.widget")

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src"
TOGGLES = {
    "updates": "QTILE_WIDGET_UPDATES",
    "crypto": "QTILE_WIDGET_CRYPTO",
    "thermal": "QTILE_WIDGET_THERMAL",
    "nvidia": "QTILE_WIDGET_NVIDIA",
    "phone_mirror": "QTILE_WIDGET_PHONE_MIRROR",
    "island": "QTILE_WIDGET_ISLAND",
}
# Toggles of a value on the bar; the island is not one of those.
STAT_TOGGLES = {name: var for name, var in TOGGLES.items() if name != "island"}
# Widget classes each toggle owns (labels are TextBoxes, checked separately).
OWNED = {
    "updates": "CheckUpdates",
    "crypto": "CryptoTicker",
    "thermal": "ThermalSensor",
    "nvidia": "GpuTemperature",
    "phone_mirror": "PhoneMirrorWidget",
}
_OWN_PREFIXES = ("settings", "utils", "widgets")


@pytest.fixture
def widgets_module(monkeypatch, tmp_path):
    for var in TOGGLES.values():
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("USER", "tester")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    # No icon theme installed, whatever the machine running the tests has.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "no-data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "no-system-data"))
    monkeypatch.setattr("dotenv.dotenv_values", lambda *_a, **_k: {})
    monkeypatch.syspath_prepend(str(SRC))

    def _owned(name: str) -> bool:
        return any(name == p or name.startswith(p + ".") for p in _OWN_PREFIXES)

    # Drop cached copies so `settings` runs again under the stubbed dotenv.
    for name in [n for n in sys.modules if _owned(n)]:
        monkeypatch.delitem(sys.modules, name)

    import utils.network

    monkeypatch.setattr(utils.network, "get_my_net_ip", lambda: ("eth0", "E"))

    spec = importlib.util.spec_from_file_location(
        "_widgets_under_test", SRC / "modules" / "widgets.py"
    )
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        for name in set(sys.modules) - before:
            if _owned(name):
                del sys.modules[name]


def _names(widgets) -> list[str]:
    return [type(w).__name__ for w in widgets]


def _bar(module, *, include_tray: bool = True):
    return module.init_widgets_list(include_tray=include_tray)


def _icon_names(widgets) -> list[str]:
    return [w.icon for w in widgets if type(w).__name__ == "SymbolicIcon"]


ALL_ON = [
    "Workspaces",
    "Chord",
    "WindowName",
    "Island",
    "Spacer",
    "SymbolicIcon",
    "CheckUpdates",
    "SymbolicIcon",
    "CryptoTicker",
    "SymbolicIcon",
    "ThermalSensor",
    "SymbolicIcon",
    "GpuTemperature",
    "SymbolicIcon",
    "Memory",
    "SymbolicIcon",
    "Net",
    "SymbolicIcon",
    "PhoneMirrorWidget",
    "Clock",
    "SymbolicIcon",
    "CurrentLayout",
    "Sep",
    "StatusNotifier",
]
# The MacTahoe icon drawn before each value.
ICON_OF = {
    "CheckUpdates": "system-update",
    "CryptoTicker": "money",
    "ThermalSensor": "am-temperature",
    "GpuTemperature": "video-display",
    "Memory": "am-memory",
    "Net": "network-transmit-receive",
    "PhoneMirrorWidget": "smartphone",
    "CurrentLayout": "view-grid",
}


def test_default_bar_keeps_every_widget(widgets_module):
    assert _names(_bar(widgets_module)) == ALL_ON


def test_each_value_has_its_icon_before_it(widgets_module):
    bar = _bar(widgets_module)

    for before, value in itertools.pairwise(bar):
        if type(value).__name__ in ICON_OF:
            assert type(before).__name__ == "SymbolicIcon", type(value).__name__
            assert before.icon == ICON_OF[type(value).__name__]


def test_the_bar_icons_are_in_the_assets():
    icons = SRC / "assets" / "icons"
    for name in ICON_OF.values():
        assert (icons / f"{name}-symbolic.svg").is_file(), name


def test_the_workspaces_widget_knows_every_group_icon(widgets_module):
    from utils.group_specs import GROUP_ICONS

    workspaces = _bar(widgets_module)[0]

    assert workspaces.icons == GROUP_ICONS


# Colour attributes the bar may pass to a widget.
COLOUR_ATTRS = (
    "foreground",
    "background",
    "colour",
    "accent",
    "on_accent",
    "text",
    "muted",
    "colour_have_updates",
    "colour_no_updates",
    "surface",
    "line",
    "detail",
    "foreground_alert",
    "menu_background",
    "menu_foreground",
    "menu_foreground_disabled",
    "menu_foreground_highlighted",
    "highlight_colour",
    "separator_colour",
)


def _colours(widget) -> dict[str, str]:
    """The colours given to a widget. A gradient of one colour reads as it."""
    given = {
        a: widget._user_config[a] for a in COLOUR_ATTRS if a in widget._user_config
    }
    return {
        a: v[0] if isinstance(v, list | tuple) and len(set(v)) == 1 else v
        for a, v in given.items()
    }


@pytest.fixture
def light_widgets(request):
    # The choice first: settings.py reads it when it loads.
    from src.utils import themes

    themes.save_choice(themes.Choice("nord", "light"), themes.state_path())
    return request.getfixturevalue("widgets_module")


@pytest.fixture
def themed_widgets(request):
    # The theme first: settings.py reads it when it loads.
    request.getfixturevalue("distinct_palette")
    return request.getfixturevalue("widgets_module")


_VALUE = {"foreground": "text"}
_TEMPERATURE = {**_VALUE, "foreground_alert": "alert"}
ROLE_OF = {
    "Workspaces": {
        "accent": "accent",
        # The pill's icon sits on the accent.
        "on_accent": "on_accent",
        "text": "text",
        "muted": "muted",
    },
    # Text, so it needs 4.5:1, not the pill's 3:1.
    "Chord": {"foreground": "prompt_text", "background": "surface"},
    "WindowName": {"foreground": "title"},
    "Island": {
        "surface": "surface",
        "line": "line",
        "text": "text",
        # This palette's muted is too dim on its surface (see detail_colour).
        "detail": "text",
        "accent": "accent",
    },
    "Spacer": {},
    "SymbolicIcon": {"colour": "muted"},
    "CheckUpdates": {
        **_VALUE,
        "colour_have_updates": "text",
        "colour_no_updates": "muted",
    },
    "CryptoTicker": _VALUE,
    "ThermalSensor": _TEMPERATURE,
    "GpuTemperature": _TEMPERATURE,
    "Memory": _VALUE,
    "Net": _VALUE,
    "PhoneMirrorWidget": _VALUE,
    "Clock": _VALUE,
    "CurrentLayout": {"foreground": "muted"},
    "Sep": {"foreground": "line"},
    # The menu an applet opens on right click.
    "StatusNotifier": {
        "menu_background": "surface",
        "menu_foreground": "text",
        "menu_foreground_disabled": "muted",
        "menu_foreground_highlighted": "on_accent",
        "highlight_colour": "accent",
        "separator_colour": "line",
    },
}


def test_every_widget_takes_the_colour_of_its_role(themed_widgets, distinct_palette):
    bar = _bar(themed_widgets)
    assert set(_names(bar)) == set(ROLE_OF)

    for widget_ in bar:
        roles = ROLE_OF[type(widget_).__name__]
        expected = {attr: distinct_palette[role] for attr, role in roles.items()}
        assert _colours(widget_) == expected, type(widget_).__name__


def test_only_the_chord_paints_a_background(widgets_module):
    # Every other widget shows the bar, which is slightly see-through.
    painted = [w for w in _bar(widgets_module) if "background" in w._user_config]

    assert _names(painted) == ["Chord"]


@pytest.mark.usefixtures("themed_widgets")
def test_borders_and_widget_defaults_take_their_roles(distinct_palette):
    settings = sys.modules["settings"]

    assert settings.layout_theme["border_focus"] == distinct_palette["accent"]
    assert settings.layout_theme["border_normal"] == distinct_palette["border_normal"]
    assert "background" not in settings.widget_defaults


@pytest.mark.usefixtures("widgets_module")
def test_the_bar_writes_in_inter():
    settings = sys.modules["settings"]

    assert settings.widget_defaults["font"] == "Inter Medium"
    assert settings.widget_defaults["fontsize"] == 13


def test_the_clock_is_short_and_semibold(widgets_module):
    clock = next(w for w in _bar(widgets_module) if type(w).__name__ == "Clock")

    assert clock.format == "%a %d %b  %H:%M"
    assert clock.font == "Inter Semibold"


@pytest.mark.parametrize(
    ("widget_name", "attr", "value"),
    [
        ("CheckUpdates", "display_format", "{updates}"),
        ("CheckUpdates", "no_update_string", "0"),
        ("CryptoTicker", "format", "{amount:,.0f} €"),
        ("ThermalSensor", "format", "{temp:.0f}°"),
        ("GpuTemperature", "format", "{temp}°"),
        ("Memory", "format", "{MemUsed:.1f}{mm}"),
        ("Memory", "measure_mem", "G"),
        ("Net", "format", "{total:.1f}{total_suffix}"),
    ],
)
def test_values_are_compact(widgets_module, widget_name, attr, value):
    (target,) = [w for w in _bar(widgets_module) if type(w).__name__ == widget_name]

    assert getattr(target, attr) == value


def test_the_phone_state_is_one_short_word(widgets_module):
    (phone,) = [
        w for w in _bar(widgets_module) if type(w).__name__ == "PhoneMirrorWidget"
    ]

    states = [
        phone.format_ready,
        phone.format_disconnected,
        phone.format_mirroring,
        phone.format_connecting,
        phone.format_error,
    ]
    assert states == ["ready", "off", "live", "…", "error"]
    assert phone.format_pairing == "pair {countdown}"


def test_the_tray_sits_after_a_line(widgets_module):
    names = _names(_bar(widgets_module))

    assert names[-2:] == ["Sep", "StatusNotifier"]


def test_tray_only_when_requested(widgets_module):
    names = _names(_bar(widgets_module, include_tray=False))

    assert "StatusNotifier" not in names
    # Without the tray, the line before it goes too.
    assert names[-1] == "CurrentLayout"


def _tray(module):
    return next(w for w in _bar(module) if type(w).__name__ == "StatusNotifier")


def test_tray_finds_icons_that_applets_send_by_name(widgets_module):
    # pasystray, nm-applet and others send an icon name, not a picture. Qtile
    # looks the name up with pyxdg in icon_theme; without both it draws "?".
    from libqtile.widget.helpers.status_notifier import has_xdg

    assert has_xdg, "pyxdg is missing: the tray cannot look icons up by name"
    assert _tray(widgets_module).icon_theme


def test_tray_uses_the_themes_icons_when_they_are_installed(
    widgets_module, monkeypatch, tmp_path
):
    theme = tmp_path / "data" / "icons" / "MacTahoe-nord-dark"
    theme.mkdir(parents=True)
    (theme / "index.theme").write_text("[Icon Theme]\nName=MacTahoe-nord-dark\n")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))

    assert _tray(widgets_module).icon_theme == "MacTahoe-nord-dark"


def test_without_the_themes_icons_the_tray_uses_tela_dark(widgets_module):
    # Tela-dark has light panel icons for a dark bar and names gnome lacks
    # (udiskie's drive-removable-media-usb-panel); Yaru and Adwaita only ship
    # status icons as symbolic.
    assert _tray(widgets_module).icon_theme == "Tela-dark"
    guide = (SRC.parent / "docs" / "setup" / "ubuntu.md").read_text()
    assert "Tela-icon-theme/install.sh" in guide


@pytest.mark.parametrize(
    ("installed", "bar", "expected"),
    [
        (True, "#1D2025", "MacTahoe-nord-dark"),
        (True, "#F3F4F6", "MacTahoe-nord-dark"),
        (False, "#1D2025", "Tela-dark"),
        (False, "#F3F4F6", "Tela-light"),
    ],
)
def test_tray_icon_theme_choice(widgets_module, installed, bar, expected):
    from utils.themes import Desktop

    desktop = Desktop("gtk", "MacTahoe-nord-dark", "cursor", "kvantum")

    chosen = widgets_module.tray_icon_theme(desktop, bar, lambda _name: installed)

    assert chosen == expected


def test_a_theme_without_desktop_themes_gets_tela_by_bar(widgets_module):
    pick = widgets_module.tray_icon_theme

    assert pick(None, "#000000", lambda _name: True) == "Tela-dark"
    assert pick(None, "#FFFFFF", lambda _name: True) == "Tela-light"


def test_an_icon_theme_is_installed_when_its_index_exists(
    widgets_module, monkeypatch, tmp_path
):
    (tmp_path / "share" / "icons" / "Mine").mkdir(parents=True)
    (tmp_path / "share" / "icons" / "Mine" / "index.theme").write_text("")
    (tmp_path / "share" / "icons" / "Empty").mkdir()
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "share"))

    installed = widgets_module.icon_theme_installed

    assert installed("Mine")
    assert not installed("Empty")
    assert not installed("Missing")


def test_a_dark_bar_lightens_black_tray_icons(widgets_module):
    from libqtile.widget.helpers.status_notifier.statusnotifier import (
        StatusNotifierItem,
    )

    _bar(widgets_module)

    assert StatusNotifierItem.lighten_black_icons is True


def test_a_light_bar_keeps_black_tray_icons(light_widgets):
    from libqtile.widget.helpers.status_notifier.statusnotifier import (
        StatusNotifierItem,
    )

    tray = _tray(light_widgets)

    assert StatusNotifierItem.lighten_black_icons is False
    assert tray.icon_theme == "Tela-light"


def test_the_window_name_is_only_the_title(widgets_module):
    # Qtile puts a "V " before the title of a floating window.
    (name,) = [w for w in _bar(widgets_module) if type(w).__name__ == "WindowName"]

    assert name.format == "{name}"


def test_the_island_uses_the_icon_theme_of_the_tray(light_widgets):
    (island,) = [w for w in _bar(light_widgets) if type(w).__name__ == "Island"]

    assert island.icon_theme == _tray(light_widgets).icon_theme


def test_symbolic_tray_icons_take_the_text_colour_of_the_bar(light_widgets):
    from libqtile.widget.helpers.status_notifier.statusnotifier import (
        StatusNotifierItem,
    )

    _tray(light_widgets)

    assert StatusNotifierItem.symbolic_colour == light_widgets.palette.text


def test_tray_opens_the_applet_menus_on_right_click(widgets_module):
    # Qtile's own StatusNotifier has no menus, and most applets (nm-applet,
    # pasystray, udiskie) only offer one. qtile-extras draws them.
    tray = next(w for w in _bar(widgets_module) if type(w).__name__ == "StatusNotifier")
    assert type(tray).__module__.startswith("qtile_extras.")
    assert tray.mouse_callbacks["Button3"] == tray.show_menu


def test_no_x11_systray_on_any_screen(widgets_module):
    # Systray is X11-only; Qtile drops it under Wayland with a warning.
    for include_tray in (True, False):
        assert "Systray" not in _names(_bar(widgets_module, include_tray=include_tray))


def _without(names: list[str], *dropped: str) -> list[str]:
    """ALL_ON without the dropped values and the icon before each one."""
    kept = list(names)
    for name in dropped:
        index = kept.index(name)
        del kept[index - 1 : index + 1]
    return kept


@pytest.mark.parametrize("toggle", sorted(STAT_TOGGLES))
def test_disabled_toggle_removes_only_its_widget_and_icon(
    widgets_module, monkeypatch, toggle
):
    monkeypatch.setenv(TOGGLES[toggle], "false")

    bar = _bar(widgets_module)

    assert _names(bar) == _without(ALL_ON, OWNED[toggle])
    assert ICON_OF[OWNED[toggle]] not in _icon_names(bar)


@pytest.mark.parametrize(
    "states",
    list(itertools.product([True, False], repeat=len(STAT_TOGGLES))),
    ids=lambda s: "".join("1" if on else "0" for on in s),
)
def test_every_combination_keeps_each_icon_with_its_value(
    widgets_module, monkeypatch, states
):
    for var, on in zip(STAT_TOGGLES.values(), states, strict=True):
        monkeypatch.setenv(var, "true" if on else "false")
    off = [OWNED[t] for t, on in zip(STAT_TOGGLES, states, strict=True) if not on]

    bar = _bar(widgets_module)

    assert _names(bar) == _without(ALL_ON, *off)
    values = [type(w).__name__ for w in bar if type(w).__name__ in ICON_OF]
    assert _icon_names(bar) == [ICON_OF[v] for v in values]


def test_bad_value_keeps_the_widget_and_warns(widgets_module, monkeypatch, caplog):
    monkeypatch.setenv(TOGGLES["crypto"], "nope")

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        names = _names(_bar(widgets_module))

    assert "CryptoTicker" in names
    assert any(TOGGLES["crypto"] in r.getMessage() for r in caplog.records)


def test_toggle_table_matches_the_module(widgets_module):
    assert widgets_module.WIDGET_TOGGLES == TOGGLES


# --- island ------------------------------------------------------------------


def test_the_island_is_only_on_the_primary_bar(widgets_module):
    assert "Island" in _names(widgets_module.init_widgets_screen1())
    for other in (
        widgets_module.init_widgets_screen2(),
        widgets_module.init_widgets_screen3(),
    ):
        # Without it, the window name takes the free space on its own again.
        assert "Island" not in _names(other)
        assert "Spacer" not in _names(other)


def test_the_island_sits_between_two_stretches(widgets_module):
    # Qtile centres on the bar what is between two widgets that stretch.
    from libqtile.bar import STRETCH

    bar = _bar(widgets_module)
    stretches = [i for i, w in enumerate(bar) if w.length_type is STRETCH]

    assert [type(w).__name__ for w in bar[stretches[0] : stretches[-1] + 1]] == [
        "WindowName",
        "Island",
        "Spacer",
    ]


def test_the_island_knows_the_theme_and_how_to_change_it(widgets_module):
    (island,) = [w for w in _bar(widgets_module) if type(w).__name__ == "Island"]
    assert island.theme == "Nord"
    assert island.mode in island.modes == ("light", "dark")
    # The interpreter Qtile runs on has what the tool needs.
    tool = str(REPO / "tools" / "theme.py")
    assert island.set_theme == [sys.executable, tool, "set"]
    assert island.toggle_mode == [sys.executable, tool, "mode", "toggle"]
    assert Path(tool).is_file()


def test_the_island_offers_your_themes_too(widgets_module, monkeypatch, tmp_path):
    own = (REPO / "themes" / "tahoe.toml").read_text()
    (tmp_path / "mine.toml").write_text(own.replace('"Tahoe"', '"Mine"'))
    monkeypatch.setenv("QTILE_THEMES_LOCAL_DIR", str(tmp_path))
    (island,) = [w for w in _bar(widgets_module) if type(w).__name__ == "Island"]

    choices = {choice.key: choice for choice in island.themes()}

    # The order `theme.py list` prints.
    assert list(choices) == sorted(choices)
    assert {"classic", "mine", "nord", "tahoe"} <= set(choices)
    assert choices["mine"].name == "Mine"
    assert choices["mine"].accent.lower() == "#0088ff"
    assert [key for key, choice in choices.items() if choice.current] == ["nord"]


def test_a_theme_without_the_current_mode_shows_its_other_accent(light_widgets):
    (island,) = [w for w in _bar(light_widgets) if type(w).__name__ == "Island"]

    accents = {choice.key: choice.accent for choice in island.themes()}

    # Classic is only dark.
    assert accents["classic"] == "#117af0"


def test_the_island_can_be_turned_off(widgets_module, monkeypatch):
    monkeypatch.setenv("QTILE_WIDGET_ISLAND", "false")

    assert _names(_bar(widgets_module)) == [
        name for name in ALL_ON if name not in ("Island", "Spacer")
    ]


# --- click actions -----------------------------------------------------------

POPUP = "kitty --class virtual-shell -e "


@pytest.mark.parametrize(
    ("widget_name", "command"),
    [
        ("CheckUpdates", POPUP + "sudo apt dist-upgrade"),
        ("CryptoTicker", POPUP + "cointop"),
        ("ThermalSensor", "psensor"),
        ("GpuTemperature", "psensor"),
        ("Memory", POPUP + "htop"),
        ("Net", POPUP + "glances"),
        ("Clock", POPUP + "khal interactive"),
    ],
)
def test_click_spawns_the_widget_tool(
    widgets_module, monkeypatch, widget_name, command
):
    # Terminal tools open in kitty with the popup class: qterminal's -name and
    # -title are xcb options that made it exit without a window on Wayland.
    spawned: list[str] = []
    monkeypatch.setattr(
        widgets_module, "qtile", type("Q", (), {"spawn": staticmethod(spawned.append)})
    )
    (target,) = [w for w in _bar(widgets_module) if type(w).__name__ == widget_name]

    target.mouse_callbacks["Button1"]()

    assert spawned == [command]


# --- battery -----------------------------------------------------------------


@pytest.mark.parametrize("include_tray", [True, False])
def test_no_battery_widget_even_on_a_laptop(widgets_module, include_tray):
    # upowertray, a tray applet started by autostart.sh, shows the battery.
    assert "Battery" not in _names(_bar(widgets_module, include_tray=include_tray))
