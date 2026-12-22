import os
import socket
from collections.abc import Callable
from typing import Any

from libqtile import qtile as _qtile_raw
from libqtile import widget
from qtile_extras.widget import StatusNotifier

from settings import palette, popup_terminal
from utils.env import env_flag
from utils.network import get_my_net_ip
from utils.qtile_patches import apply_all as apply_qtile_patches
from widgets.phone_mirror import PhoneMirrorWidget

qtile: Any = _qtile_raw

# Get network info
network_info = get_my_net_ip()
webdevice = network_info[0]
websymbol = network_info[1]

# Initialize prompt
prompt = "{}@{}: ".format(os.environ["USER"], socket.gethostname())


# Optional widgets, keyed by name. Each one depends on hardware, an external
# tool or a personal preference, defaults to on and can be switched off in .env.
WIDGET_TOGGLES: dict[str, str] = {
    "updates": "QTILE_WIDGET_UPDATES",
    "crypto": "QTILE_WIDGET_CRYPTO",
    "thermal": "QTILE_WIDGET_THERMAL",
    "nvidia": "QTILE_WIDGET_NVIDIA",
    "phone_mirror": "QTILE_WIDGET_PHONE_MIRROR",
}

# Powerline segments alternate between these backgrounds, left to right, over
# the segments that are enabled.
SEGMENT_BACKGROUNDS = (palette.segment_even, palette.segment_odd)
ARROW = "\uf0d9"

# A segment builds its widgets on the background it is given.
Segment = Callable[[Any], list[Any]]


def enabled_widgets() -> dict[str, bool]:
    """Toggle state of every optional widget, read from the environment."""
    return {name: env_flag(var, True) for name, var in WIDGET_TOGGLES.items()}


def _arrow(*, background: Any, foreground: Any) -> Any:
    return widget.TextBox(
        text=ARROW,
        background=background,
        foreground=foreground,
        padding=-2,
        fontsize=37,
    )


def _powerline(segments: list[Segment], *, start: Any) -> list[Any]:
    """Segments with alternating backgrounds, each one preceded by an arrow.

    The arrow is drawn in the segment's own background on top of the previous
    segment's background (`start` for the first one).
    """
    widgets: list[Any] = []
    previous = start
    for index, segment in enumerate(segments):
        background = SEGMENT_BACKGROUNDS[index % len(SEGMENT_BACKGROUNDS)]
        widgets.append(_arrow(background=previous, foreground=background))
        widgets.extend(segment(background))
        previous = background
    return widgets


def _joined(parts: list[Segment]) -> Segment:
    """One segment holding `parts` side by side on a shared background."""

    def segment(background: Any) -> list[Any]:
        return [item for part in parts for item in part(background)]

    return segment


def _updates(background: Any) -> list[Any]:
    """Pending apt upgrades; click to upgrade."""
    return [
        widget.CheckUpdates(
            foreground=palette.on_segment,
            background=background,
            colour_have_updates=palette.on_segment,
            colour_no_updates=palette.on_segment,
            no_update_string=" ",
            display_format=" :{updates}",
            update_interval=1800,
            padding=5,
            fontsize=14,
            mouse_callbacks={
                "Button1": lambda: qtile.spawn(popup_terminal("sudo apt dist-upgrade"))
            },
            distro="Debian",
        ),
    ]


def _crypto(background: Any) -> list[Any]:
    """BTC price in EUR; click for cointop."""
    return [
        widget.CryptoTicker(
            currency="EUR",
            crypto="BTC",
            symbol=" ",
            format=" : {symbol}{amount:.2f}",
            foreground=palette.on_segment,
            background=background,
            mouse_callbacks={"Button1": lambda: qtile.spawn(popup_terminal("cointop"))},
            padding=5,
        ),
    ]


def _thermal(background: Any) -> list[Any]:
    """CPU temperature (`Tctl`, AMD); click for psensor."""
    return [
        widget.TextBox(
            text=" :",
            padding=0,
            foreground=palette.on_segment,
            background=background,
            fontsize=12,
        ),
        widget.ThermalSensor(
            foreground=palette.on_segment,
            background=background,
            threshold=90,
            tag_sensor="Tctl",  # Tccd2, Tdie, Tctl, etc. Check with `sensors` command
            mouse_callbacks={"Button1": lambda: qtile.spawn("psensor")},
            padding=2,
        ),
    ]


def _nvidia(background: Any) -> list[Any]:
    """NVIDIA GPU temperature, fan and perf level; click for psensor."""
    return [
        widget.TextBox(
            text="󱤓 :", padding=2, foreground=palette.on_segment, background=background
        ),
        widget.NvidiaSensors(
            foreground=palette.on_segment,
            background=background,
            threshold=90,
            format=": {temp}°C, 󰈐 : {fan_speed}, 󰓅 : {perf}",
            mouse_callbacks={"Button1": lambda: qtile.spawn("psensor")},
            padding=2,
        ),
    ]


def _memory(background: Any) -> list[Any]:
    """Used and total RAM; click for htop."""
    return [
        widget.Memory(
            foreground=palette.on_segment,
            background=background,
            mouse_callbacks={"Button1": lambda: qtile.spawn(popup_terminal("htop"))},
            format=" :{MemUsed: .0f}{mm}/{MemTotal:.0f}{mm}",
            padding=5,
        ),
    ]


def _net(background: Any) -> list[Any]:
    """Throughput of the detected interface; click for glances."""
    return [
        widget.Net(
            interface=webdevice,
            foreground=palette.on_segment,
            background=background,
            padding=5,
            mouse_callbacks={"Button1": lambda: qtile.spawn(popup_terminal("glances"))},
            format=str(websymbol) + ": {down}↓↑{up}",
        ),
    ]


def _phone_mirror(background: Any) -> list[Any]:
    """Android mirroring through adb and scrcpy."""
    return [
        PhoneMirrorWidget(
            foreground=palette.on_segment,
            background=background,
            padding=6,
            adb_path="/opt/genymobile/adb",
            scrcpy_path="/opt/genymobile/scrcpy",
            wireless_target="",
            device="",
            turn_screen_off=True,
            quality="balanced",
            audio=False,
            restart_on_switch=True,
            show_device=False,
            update_interval=8,
        ),
    ]


def _clock(background: Any) -> list[Any]:
    """Date and time; click for khal."""
    return [
        widget.Clock(
            padding=3,
            foreground=palette.on_segment,
            background=background,
            mouse_callbacks={
                "Button1": lambda: qtile.spawn(popup_terminal("khal interactive"))
            },
            format=" : %d/%m/%Y - %H:%M:%S",
        ),
    ]


def _segments(enabled: dict[str, bool]) -> list[Segment]:
    """The bar's powerline segments, left to right, without the disabled ones."""
    segments: list[Segment] = []
    if enabled["updates"]:
        segments.append(_updates)
    if enabled["crypto"]:
        segments.append(_crypto)
    sensors: list[Segment] = [
        part
        for name, part in (("thermal", _thermal), ("nvidia", _nvidia))
        if enabled[name]
    ]
    if sensors:
        segments.append(_joined(sensors))
    segments.append(_memory)
    segments.append(_net)
    if enabled["phone_mirror"]:
        segments.append(_phone_mirror)
    segments.append(_clock)
    return segments


# Applets such as pasystray, nm-applet and udiskie send an icon name, which the
# tray looks up with pyxdg in this theme. Tela-dark has light panel icons for
# the black bar, and the names gnome lacks (udiskie's
# drive-removable-media-usb-panel); Yaru and Adwaita only ship symbolic status
# icons, so the tray would draw its "?" fallback.
TRAY_ICON_THEME = "Tela-dark"

# Importing this module patches Qtile 0.37.1 (see utils/qtile_patches): applets
# that send a picture instead of an icon name get their alpha premultiplied, or
# transparent pixels draw white (zapfast), and a black-only picture is drawn in
# white, or the black bar hides it (Claude Desktop); closing a tray menu no
# longer drops the window that reused its id (a dead view in the layouts
# segfaults the compositor); and the GPG password prompt no longer hides an open
# scratchpad. A patch that fails is logged, not raised.
apply_qtile_patches()


def init_widgets_list(*, include_tray: bool) -> list[Any]:
    widgets_list = [
        widget.Sep(
            linewidth=0, padding=6, foreground=palette.text, background=palette.bg
        ),
        widget.GroupBox(
            fontsize=19,
            margin_y=4,
            margin_x=2,
            padding_y=8,
            padding_x=10,
            borderwidth=1,
            active=palette.text,
            inactive=palette.text,
            rounded=False,
            highlight_color=palette.surface,
            highlight_method="block",
            block_highlight_text_color=palette.on_accent,
            this_current_screen_border=palette.accent,
            this_screen_border=palette.other_screen,
            other_current_screen_border=palette.bg,
            other_screen_border=palette.bg,
            foreground=palette.text,
            background=palette.bg,
        ),
        widget.Prompt(
            prompt=prompt,
            padding=10,
            foreground=palette.prompt_text,
            background=palette.surface,
        ),
        # Names the active key mode, such as the passthrough one (Super+F12).
        widget.Chord(
            padding=10, foreground=palette.on_segment, background=palette.accent_soft
        ),
        widget.Sep(
            linewidth=0, padding=40, foreground=palette.text, background=palette.bg
        ),
        widget.WindowName(foreground=palette.title, background=palette.bg, padding=0),
        *_powerline(_segments(enabled_widgets()), start=palette.bg),
        widget.Sep(
            linewidth=0, padding=10, foreground=palette.bg, background=palette.bg
        ),
        widget.CurrentLayout(foreground=palette.text, background=palette.bg, padding=5),
    ]

    if include_tray:
        # StatusNotifierItem tray: X11's Systray (XEmbed) does not exist under
        # Wayland, and Qtile drops it from the bar with a warning. qtile-extras'
        # version, unlike Qtile's, shows the applet's menu on right click.
        widgets_list.append(
            StatusNotifier(background=palette.bg, padding=5, icon_theme=TRAY_ICON_THEME)
        )

    return widgets_list


def init_widgets_screen1() -> list[Any]:
    return init_widgets_list(include_tray=True)


def init_widgets_screen2() -> list[Any]:
    return init_widgets_list(include_tray=False)


def init_widgets_screen3() -> list[Any]:
    return init_widgets_list(include_tray=False)
