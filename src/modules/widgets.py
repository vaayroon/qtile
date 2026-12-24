import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from libqtile import qtile as _qtile_raw
from libqtile import widget
from qtile_extras.widget import StatusNotifier

from settings import desktop, palette, popup_terminal, theme
from utils.env import env_flag
from utils.group_specs import GROUP_ICONS
from utils.network import get_my_net_ip
from utils.qtile_patches import apply_all as apply_qtile_patches
from utils.qtile_patches import colour_symbolic_icons, lighten_black_icons
from utils.themes import Desktop, detail_colour, is_dark, load_themes, theme_dirs
from widgets.gpu_temperature import GpuTemperature
from widgets.island import Island
from widgets.island_card import ThemeChoice
from widgets.phone_mirror import PhoneMirrorWidget
from widgets.symbolic_icon import SymbolicIcon
from widgets.workspaces import Workspaces

qtile: Any = _qtile_raw

# The interface the Net widget reads.
webdevice = get_my_net_ip()[0]

# Optional widgets, keyed by name. Each one depends on hardware, an external
# tool or a personal preference, defaults to on and can be switched off in .env.
WIDGET_TOGGLES: dict[str, str] = {
    "updates": "QTILE_WIDGET_UPDATES",
    "crypto": "QTILE_WIDGET_CRYPTO",
    "thermal": "QTILE_WIDGET_THERMAL",
    "nvidia": "QTILE_WIDGET_NVIDIA",
    "phone_mirror": "QTILE_WIDGET_PHONE_MIRROR",
    "island": "QTILE_WIDGET_ISLAND",
}

# Switches the desktop theme everywhere and reloads Qtile.
THEME_TOOL = Path(__file__).resolve().parents[2] / "tools" / "theme.py"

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
        foreground_alert=palette.alert,
        threshold=90,
        tag_sensor="Tctl",  # Tccd2, Tdie, Tctl, etc. Check with `sensors` command
        format="{temp:.0f}°",
        mouse_callbacks={"Button1": lambda: qtile.spawn("psensor")},
    )


def _nvidia() -> Any:
    """NVIDIA GPU temperature; click for psensor."""
    return GpuTemperature(
        foreground=palette.text,
        foreground_alert=palette.alert,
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


def _theme_choices() -> list[ThemeChoice]:
    """The themes, yours included, in the order ``theme.py list`` prints."""
    mode = theme.mode if theme is not None else ""
    current = theme.theme.key if theme is not None else ""
    return [
        ThemeChoice(
            key,
            choice.name,
            choice.palettes.get(mode, choice.palettes[choice.default_mode]).accent,
            key == current,
        )
        for key, choice in sorted(load_themes(*theme_dirs()).items())
    ]


def _island() -> list[Any]:
    """The island, centred: Qtile centres what sits between two stretches.

    The window name is the stretch on its left.
    """
    return [
        Island(
            surface=palette.surface,
            line=palette.line,
            text=palette.text,
            detail=detail_colour(palette),
            accent=palette.accent,
            icon_theme=tray_icon_theme(desktop, palette.bg),
            theme=theme.theme.name if theme is not None else "",
            mode=theme.mode if theme is not None else "",
            modes=theme.theme.modes if theme is not None else (),
            themes=_theme_choices,
            set_theme=[sys.executable, str(THEME_TOOL), "set"],
            toggle_mode=[sys.executable, str(THEME_TOOL), "mode", "toggle"],
        ),
        widget.Spacer(),
    ]


# Applets such as pasystray, nm-applet and udiskie send an icon name, which the
# tray looks up with pyxdg in its icon theme. The theme's own icons come first;
# without them, Tela-dark (light icons) or Tela-light (dark icons) by the bar:
# Tela has the names gnome lacks (udiskie's drive-removable-media-usb-panel),
# while Yaru and Adwaita only ship symbolic status icons, so the tray would
# draw its "?" fallback.
TELA_ON_DARK = "Tela-dark"
TELA_ON_LIGHT = "Tela-light"


def _icon_dirs() -> list[Path]:
    """Where icon themes live, in the XDG icon theme spec's order."""
    home = Path.home()
    data_home = os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [
        home / ".icons",
        *(Path(d) / "icons" for d in [data_home, *data_dirs.split(":")] if d),
    ]


def icon_theme_installed(name: str) -> bool:
    return any((d / name / "index.theme").is_file() for d in _icon_dirs())


def tray_icon_theme(
    desktop: Desktop | None,
    bar_colour: str,
    installed: Callable[[str], bool] = icon_theme_installed,
) -> str:
    """The theme's icon theme when installed, else Tela for the bar's shade."""
    if desktop is not None and installed(desktop.icon_theme):
        return desktop.icon_theme
    return TELA_ON_DARK if is_dark(bar_colour) else TELA_ON_LIGHT


# Importing this module patches Qtile 0.37.1 (see utils/qtile_patches): applets
# that send a picture instead of an icon name get their alpha premultiplied, or
# transparent pixels draw white (zapfast); on a dark bar, a black-only picture
# is drawn in white, or the bar hides it (Claude Desktop); closing a tray menu
# no longer drops the window that reused its id (a dead view in the layouts
# segfaults the compositor); and the GPG password prompt no longer hides an open
# scratchpad. The symbolic icons that apps install take the bar's text colour,
# and a config reload loads the open applets' icons again, so a theme switch
# reaches them. A patch that fails is logged, not raised.
apply_qtile_patches()
lighten_black_icons(on=is_dark(palette.bg))
colour_symbolic_icons(palette.text)


def init_widgets_list(*, include_tray: bool) -> list[Any]:
    """A bar's widgets; the primary bar, the one with the tray, has the island."""
    enabled = enabled_widgets()
    widgets_list = [
        Workspaces(
            icons=GROUP_ICONS,
            accent=palette.accent,
            on_accent=palette.on_accent,
            text=palette.text,
            muted=palette.muted,
            margin=9,
        ),
        # Names the active key mode, such as the passthrough one (Super+F12).
        widget.Chord(
            padding=8, foreground=palette.prompt_text, background=palette.surface
        ),
        # Only the title: Qtile's default adds a "V " to a floating window's.
        widget.WindowName(foreground=palette.title, padding=20, format="{name}"),
        *(_island() if include_tray and enabled["island"] else []),
        *_stats(enabled),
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
            StatusNotifier(
                padding=6,
                icon_theme=tray_icon_theme(desktop, palette.bg),
                menu_background=palette.surface,
                menu_foreground=palette.text,
                menu_foreground_disabled=palette.muted,
                menu_foreground_highlighted=palette.on_accent,
                highlight_colour=palette.accent,
                separator_colour=palette.line,
            ),
        ]

    return widgets_list


def init_widgets_screen1() -> list[Any]:
    return init_widgets_list(include_tray=True)


def init_widgets_screen2() -> list[Any]:
    return init_widgets_list(include_tray=False)


def init_widgets_screen3() -> list[Any]:
    return init_widgets_list(include_tray=False)
