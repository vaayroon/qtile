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

SRC = Path(__file__).resolve().parent.parent / "src"
TOGGLES = {
    "updates": "QTILE_WIDGET_UPDATES",
    "crypto": "QTILE_WIDGET_CRYPTO",
    "thermal": "QTILE_WIDGET_THERMAL",
    "nvidia": "QTILE_WIDGET_NVIDIA",
    "phone_mirror": "QTILE_WIDGET_PHONE_MIRROR",
}
# Widget classes each toggle owns (labels are TextBoxes, checked separately).
OWNED = {
    "updates": "CheckUpdates",
    "crypto": "CryptoTicker",
    "thermal": "ThermalSensor",
    "nvidia": "NvidiaSensors",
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


def _segments(module, widgets):
    """(arrow, segment widgets) pairs for the powerline part of the bar."""
    arrows = [
        i
        for i, w in enumerate(widgets)
        if type(w).__name__ == "TextBox" and w.text == module.ARROW
    ]
    ends = [*arrows[1:], _names(widgets).index("Sep", arrows[-1])]
    return [
        (widgets[a], widgets[a + 1 : end]) for a, end in zip(arrows, ends, strict=True)
    ]


def _bar(module, *, include_tray: bool = True):
    return module.init_widgets_list(include_tray=include_tray)


def test_default_bar_keeps_every_widget(widgets_module):
    m = widgets_module
    c0, c4, c3 = m.palette.bg, m.palette.segment_even, m.palette.segment_odd

    pairs = _segments(m, _bar(m))

    assert [_names(seg) for _, seg in pairs] == [
        ["CheckUpdates"],
        ["CryptoTicker"],
        ["TextBox", "ThermalSensor", "TextBox", "NvidiaSensors"],
        ["Memory"],
        ["Net"],
        ["PhoneMirrorWidget"],
        ["Clock"],
    ]
    backgrounds = [seg[0].background for _, seg in pairs]
    assert backgrounds == [c4, c3, c4, c3, c4, c3, c4]
    arrows = [(arrow.background, arrow.foreground) for arrow, _ in pairs]
    # Each arrow sits on the previous background and is drawn in the next one.
    assert arrows == list(zip([c0, *backgrounds[:-1]], backgrounds, strict=True))


# Every colour the bar passes to its widgets with every toggle on, widget by
# widget, as the bar looked before the palette got names. A theme change that
# is not meant to change the look must keep this list.
COLOUR_ATTRS = (
    "foreground",
    "background",
    "active",
    "inactive",
    "highlight_color",
    "block_highlight_text_color",
    "this_current_screen_border",
    "this_screen_border",
    "other_current_screen_border",
    "other_screen_border",
    "colour_have_updates",
    "colour_no_updates",
)
_SEGMENT = {"foreground": "#000000"}
_ARROW_A = {"foreground": "#11dff0", "background": "#11f08e"}
_ARROW_B = {"foreground": "#11f08e", "background": "#11dff0"}
TODAYS_COLOURS = [
    ("Sep", {"foreground": "#ffffff", "background": "#000000"}),
    (
        "GroupBox",
        {
            "foreground": "#ffffff",
            "background": "#000000",
            "active": "#ffffff",
            "inactive": "#ffffff",
            "highlight_color": "#434758",
            "block_highlight_text_color": "#ffffff",
            "this_current_screen_border": "#117af0",
            "this_screen_border": "#11f08e",
            "other_current_screen_border": "#000000",
            "other_screen_border": "#000000",
        },
    ),
    ("Prompt", {"foreground": "#80b2ea", "background": "#434758"}),
    ("Chord", {"foreground": "#000000", "background": "#80b2ea"}),
    ("Sep", {"foreground": "#ffffff", "background": "#000000"}),
    ("WindowName", {"foreground": "#117af0", "background": "#000000"}),
    ("TextBox", {"foreground": "#11dff0", "background": "#000000"}),
    (
        "CheckUpdates",
        {
            **_SEGMENT,
            "background": "#11dff0",
            "colour_have_updates": "#000000",
            "colour_no_updates": "#000000",
        },
    ),
    ("TextBox", _ARROW_B),
    ("CryptoTicker", {**_SEGMENT, "background": "#11f08e"}),
    ("TextBox", _ARROW_A),
    ("TextBox", {**_SEGMENT, "background": "#11dff0"}),
    ("ThermalSensor", {**_SEGMENT, "background": "#11dff0"}),
    ("TextBox", {**_SEGMENT, "background": "#11dff0"}),
    ("NvidiaSensors", {**_SEGMENT, "background": "#11dff0"}),
    ("TextBox", _ARROW_B),
    ("Memory", {**_SEGMENT, "background": "#11f08e"}),
    ("TextBox", _ARROW_A),
    ("Net", {**_SEGMENT, "background": "#11dff0"}),
    ("TextBox", _ARROW_B),
    ("PhoneMirrorWidget", {**_SEGMENT, "background": "#11f08e"}),
    ("TextBox", _ARROW_A),
    ("Clock", {**_SEGMENT, "background": "#11dff0"}),
    ("Sep", {"foreground": "#000000", "background": "#000000"}),
    ("CurrentLayout", {"foreground": "#ffffff", "background": "#000000"}),
    ("StatusNotifier", {"background": "#000000"}),
]


def _colours(widget) -> dict[str, str]:
    """The colours given to a widget. A gradient of one colour reads as it."""
    given = {
        a: widget._user_config[a] for a in COLOUR_ATTRS if a in widget._user_config
    }
    return {
        a: v[0] if isinstance(v, list | tuple) and len(set(v)) == 1 else v
        for a, v in given.items()
    }


def test_every_widget_keeps_todays_colours(widgets_module):
    bar = _bar(widgets_module)

    assert [(type(w).__name__, _colours(w)) for w in bar] == TODAYS_COLOURS


@pytest.mark.usefixtures("widgets_module")
def test_window_borders_and_widget_defaults_keep_todays_colours():
    settings = sys.modules["settings"]
    background = settings.widget_defaults["background"]

    assert settings.layout_theme["border_focus"] == "#117af0"
    assert settings.layout_theme["border_normal"] == "#1D2330"
    assert (background[0] if isinstance(background, list) else background) == "#ffffff"


@pytest.fixture
def themed_widgets(request):
    # The theme first: settings.py reads it when it loads.
    request.getfixturevalue("distinct_palette")
    return request.getfixturevalue("widgets_module")


ROLE_OF = {
    "GroupBox": {
        "foreground": "text",
        "background": "bg",
        "active": "text",
        "inactive": "text",
        "highlight_color": "surface",
        "block_highlight_text_color": "on_accent",
        "this_current_screen_border": "accent",
        "this_screen_border": "other_screen",
        "other_current_screen_border": "bg",
        "other_screen_border": "bg",
    },
    "Prompt": {"foreground": "prompt_text", "background": "surface"},
    "Chord": {"foreground": "on_segment", "background": "accent_soft"},
    "WindowName": {"foreground": "title", "background": "bg"},
    "CurrentLayout": {"foreground": "text", "background": "bg"},
    "StatusNotifier": {"background": "bg"},
}


def test_every_widget_takes_the_colour_of_its_role(themed_widgets, distinct_palette):
    bar = {type(w).__name__: w for w in _bar(themed_widgets)}

    for name, roles in ROLE_OF.items():
        expected = {attr: distinct_palette[role] for attr, role in roles.items()}
        assert _colours(bar[name]) == expected, name


def test_the_powerline_takes_the_segment_roles(themed_widgets, distinct_palette):
    pairs = _segments(themed_widgets, _bar(themed_widgets))
    first_arrow, first = pairs[0]
    _, second = pairs[1]

    assert (first_arrow.background, first_arrow.foreground) == (
        distinct_palette["bg"],
        distinct_palette["segment_even"],
    )
    assert _colours(first[0])["background"] == distinct_palette["segment_even"]
    assert _colours(second[0])["background"] == distinct_palette["segment_odd"]
    assert _colours(first[0])["foreground"] == distinct_palette["on_segment"]


@pytest.mark.usefixtures("themed_widgets")
def test_borders_and_widget_defaults_take_their_roles(distinct_palette):
    settings = sys.modules["settings"]

    assert settings.layout_theme["border_focus"] == distinct_palette["accent"]
    assert settings.layout_theme["border_normal"] == distinct_palette["border_normal"]
    assert settings.widget_defaults["background"] == distinct_palette["widget_bg"]


def test_fixed_widgets_around_the_powerline(widgets_module):
    names = _names(_bar(widgets_module))

    # Chord names the active key mode, such as the VMware passthrough.
    assert names[:6] == ["Sep", "GroupBox", "Prompt", "Chord", "Sep", "WindowName"]
    assert names[-3:] == ["Sep", "CurrentLayout", "StatusNotifier"]


def test_tray_only_when_requested(widgets_module):
    assert "StatusNotifier" not in _names(_bar(widgets_module, include_tray=False))


def test_tray_finds_icons_that_applets_send_by_name(widgets_module):
    # pasystray, nm-applet and others send an icon name, not a picture. Qtile
    # looks the name up with pyxdg in icon_theme; without both it draws "?".
    from libqtile.widget.helpers.status_notifier import has_xdg

    assert has_xdg, "pyxdg is missing: the tray cannot look icons up by name"
    tray = next(w for w in _bar(widgets_module) if type(w).__name__ == "StatusNotifier")
    # Tela-dark has light panel icons for the black bar and names gnome lacks
    # (udiskie's drive-removable-media-usb-panel); Yaru and Adwaita only ship
    # status icons as symbolic.
    assert tray.icon_theme == "Tela-dark"
    guide = (SRC.parent / "docs" / "setup" / "ubuntu.md").read_text()
    assert "Tela-icon-theme/install.sh" in guide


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


@pytest.mark.parametrize("toggle", sorted(TOGGLES))
def test_disabled_toggle_removes_only_its_widget(widgets_module, monkeypatch, toggle):
    monkeypatch.setenv(TOGGLES[toggle], "false")

    names = _names(_bar(widgets_module))

    assert OWNED[toggle] not in names
    for other in set(OWNED) - {toggle}:
        assert OWNED[other] in names


@pytest.mark.parametrize(
    ("toggle", "kept"), [("thermal", "NvidiaSensors"), ("nvidia", "ThermalSensor")]
)
def test_one_sensor_off_drops_its_label_too(widgets_module, monkeypatch, toggle, kept):
    monkeypatch.setenv(TOGGLES[toggle], "off")

    pairs = _segments(widgets_module, _bar(widgets_module))

    assert [_names(seg) for _, seg in pairs][2] == ["TextBox", kept]


def test_both_sensors_off_drops_the_segment(widgets_module, monkeypatch):
    monkeypatch.setenv(TOGGLES["thermal"], "0")
    monkeypatch.setenv(TOGGLES["nvidia"], "no")

    pairs = _segments(widgets_module, _bar(widgets_module))

    assert [_names(seg) for _, seg in pairs] == [
        ["CheckUpdates"],
        ["CryptoTicker"],
        ["Memory"],
        ["Net"],
        ["PhoneMirrorWidget"],
        ["Clock"],
    ]


@pytest.mark.parametrize(
    "states",
    list(itertools.product([True, False], repeat=len(TOGGLES))),
    ids=lambda s: "".join("1" if on else "0" for on in s),
)
def test_powerline_alternates_for_every_combination(
    widgets_module, monkeypatch, states
):
    m = widgets_module
    for var, on in zip(TOGGLES.values(), states, strict=True):
        monkeypatch.setenv(var, "true" if on else "false")

    pairs = _segments(m, _bar(m))

    previous = m.palette.bg
    for index, (arrow, seg) in enumerate(pairs):
        expected = m.SEGMENT_BACKGROUNDS[index % 2]
        assert all(w.background == expected for w in seg)
        assert (arrow.background, arrow.foreground) == (previous, expected)
        previous = expected
    assert _names(pairs[-1][1]) == ["Clock"]


def test_bad_value_keeps_the_widget_and_warns(widgets_module, monkeypatch, caplog):
    monkeypatch.setenv(TOGGLES["crypto"], "nope")

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        names = _names(_bar(widgets_module))

    assert "CryptoTicker" in names
    assert any(TOGGLES["crypto"] in r.getMessage() for r in caplog.records)


def test_toggle_table_matches_the_module(widgets_module):
    assert widgets_module.WIDGET_TOGGLES == TOGGLES


# --- click actions -----------------------------------------------------------

POPUP = "kitty --class virtual-shell -e "


@pytest.mark.parametrize(
    ("widget_name", "command"),
    [
        ("CheckUpdates", POPUP + "sudo apt dist-upgrade"),
        ("CryptoTicker", POPUP + "cointop"),
        ("ThermalSensor", "psensor"),
        ("NvidiaSensors", "psensor"),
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
