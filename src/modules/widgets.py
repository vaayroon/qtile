import os
import socket
from collections.abc import Callable
from typing import Any

from libqtile import qtile as _qtile_raw
from libqtile import widget
from qtile_extras.widget import StatusNotifier

from settings import palette, popup_terminal
from utils.env import env_flag
from utils.group_specs import GROUP_ICONS
from utils.network import get_my_net_ip
from utils.qtile_patches import apply_all as apply_qtile_patches
from widgets.phone_mirror import PhoneMirrorWidget
from widgets.symbolic_icon import SymbolicIcon
from widgets.workspaces import Workspaces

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

# Space between one value and the next icon, and the icon size.
STAT_GAP = 10
ICON_SIZE = 16


def enabled_widgets() -> dict[str, bool]:
    """Toggle state of every optional widget, read from the environment."""
    return {name: env_flag(var, True) for name, var in WIDGET_TOGGLES.items()}


def _icon(name: str, *, space_before: int = STAT_GAP) -> SymbolicIcon:
    """A MacTahoe symbolic icon in the muted colour, labelling the next value."""
    return SymbolicIcon(
        icon=name,
        colour=palette.muted,
        size=ICON_SIZE,
        padding=4,
        space_before=space_before,
    )


def _updates() -> Any:
    """Pending apt upgrades; click to upgrade."""
    return widget.CheckUpdates(
        foreground=palette.text,
        colour_have_updates=palette.text,
        colour_no_updates=palette.muted,
        no_update_string="0",
        display_format="{updates}",
        update_interval=1800,
        mouse_callbacks={
            "Button1": lambda: qtile.spawn(popup_terminal("sudo apt dist-upgrade"))
        },
        distro="Debian",
    )


def _crypto() -> Any:
    """BTC price in EUR; click for cointop."""
    return widget.CryptoTicker(
        currency="EUR",
        crypto="BTC",
        format="{amount:,.0f} €",
        foreground=palette.text,
        mouse_callbacks={"Button1": lambda: qtile.spawn(popup_terminal("cointop"))},
    )


def _thermal() -> Any:
    """CPU temperature (`Tctl`, AMD); click for psensor."""
    return widget.ThermalSensor(
        foreground=palette.text,
        threshold=90,
        tag_sensor="Tctl",  # Tccd2, Tdie, Tctl, etc. Check with `sensors` command
        format="{temp:.0f}°",
        mouse_callbacks={"Button1": lambda: qtile.spawn("psensor")},
    )


def _nvidia() -> Any:
    """NVIDIA GPU temperature; click for psensor."""
    return widget.NvidiaSensors(
        foreground=palette.text,
        threshold=90,
        format="{temp}°",
        mouse_callbacks={"Button1": lambda: qtile.spawn("psensor")},
    )


def _memory() -> Any:
    """Used RAM in GiB; click for htop."""
    return widget.Memory(
        foreground=palette.text,
        measure_mem="G",
        format="{MemUsed:.1f}{mm}",
        mouse_callbacks={"Button1": lambda: qtile.spawn(popup_terminal("htop"))},
    )


def _net() -> Any:
    """Throughput of the detected interface; click for glances."""
    return widget.Net(
        interface=webdevice,
        foreground=palette.text,
        format="{total:.1f}{total_suffix}",
        mouse_callbacks={"Button1": lambda: qtile.spawn(popup_terminal("glances"))},
    )


def _phone_mirror() -> Any:
    """Android mirroring through adb and scrcpy."""
    return PhoneMirrorWidget(
        foreground=palette.text,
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
        format_ready="ready",
        format_disconnected="off",
        format_mirroring="live",
        format_connecting="…",
        format_error="error",
        format_pairing="pair {countdown}",
    )


def _clock() -> Any:
    """Date and time; click for khal."""
    return widget.Clock(
        foreground=palette.text,
        font="Inter Semibold",
        padding=STAT_GAP,
        format="%a %d %b  %H:%M",
        mouse_callbacks={
            "Button1": lambda: qtile.spawn(popup_terminal("khal interactive"))
        },
    )


# The optional values, left to right, with the icon before each one.
_STATS: tuple[tuple[str | None, str, Callable[[], Any]], ...] = (
    ("updates", "system-update", _updates),
    ("crypto", "money", _crypto),
    ("thermal", "am-temperature", _thermal),
    ("nvidia", "video-display", _nvidia),
    (None, "am-memory", _memory),
    (None, "network-transmit-receive", _net),
    ("phone_mirror", "smartphone", _phone_mirror),
)


def _stats(enabled: dict[str, bool]) -> list[Any]:
    """Icon and value of every stat, without the disabled ones."""
    widgets: list[Any] = []
    for toggle, icon, make in _STATS:
        if toggle is None or enabled[toggle]:
            widgets += [_icon(icon), make()]
    return widgets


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
        Workspaces(
            icons=GROUP_ICONS,
            accent=palette.accent,
            on_accent=palette.on_accent,
            text=palette.text,
            muted=palette.muted,
            margin=9,
        ),
        widget.Prompt(
            prompt=prompt,
            padding=10,
            foreground=palette.prompt_text,
            background=palette.surface,
        ),
        # Names the active key mode, such as the passthrough one (Super+F12).
        widget.Chord(
            padding=8, foreground=palette.on_accent, background=palette.accent
        ),
        widget.WindowName(foreground=palette.title, padding=20),
        *_stats(enabled_widgets()),
        _clock(),
        _icon("view-grid", space_before=0),
        widget.CurrentLayout(foreground=palette.muted, padding=2),
    ]

    if include_tray:
        # StatusNotifierItem tray: X11's Systray (XEmbed) does not exist under
        # Wayland, and Qtile drops it from the bar with a warning. qtile-extras'
        # version, unlike Qtile's, shows the applet's menu on right click.
        widgets_list += [
            widget.Sep(
                linewidth=1, padding=20, size_percent=50, foreground=palette.line
            ),
            StatusNotifier(padding=6, icon_theme=TRAY_ICON_THEME),
        ]

    return widgets_list


def init_widgets_screen1() -> list[Any]:
    return init_widgets_list(include_tray=True)


def init_widgets_screen2() -> list[Any]:
    return init_widgets_list(include_tray=False)


def init_widgets_screen3() -> list[Any]:
    return init_widgets_list(include_tray=False)
