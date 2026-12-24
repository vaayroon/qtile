import os
from pathlib import Path

from libqtile import layout
from libqtile.config import Match, Rule

from modules import (
    init_groups,
    init_keys,
    init_layouts,
    init_mouse,
)
from modules.inputs import init_input_rules
from modules.screens import generate_screens_module
from settings import (
    POPUP_WM_CLASS,
    cursor_theme,
    extension_defaults,
    floating_theme,
    widget_defaults,
)
from utils.env import prepend_user_bin
from utils.window_match import from_process, rusty_files_extra

# Keys spawn their commands with Qtile's PATH, and GDM leaves ~/.local/bin out.
prepend_user_bin(os.environ, Path.home())

# Initialize all components
keys = init_keys()
groups = init_groups()
layouts = init_layouts()
mouse = init_mouse()

# Qtile calls this with its outputs, so screens never need a display client at
# import time (under Wayland one would deadlock the compositor).
generate_screens = generate_screens_module

# Wayland ignores the X server's keyboard layout; carry the system one over.
wl_input_rules = init_input_rules()

# Default widget settings
widget_defaults = widget_defaults
extension_defaults = extension_defaults

# Other global settings
dgroups_key_binder = None
dgroups_app_rules: list[Rule] = []
main = None
follow_mouse_focus = True
bring_front_click = False  # a clicked float is raised by modules/hooks.py
floats_kept_above = True
cursor_warp = False
wl_xcursor_theme = cursor_theme

# The windows that float on their own: dialogs, scratchpads and the rules below.
# The Floating layout of the list is another one, with the same border colour.
floating_layout = layout.Floating(
    **floating_theme,
    float_rules=[
        *layout.Floating.default_float_rules,
        # Under Wayland Qtile matches wm_class against a native app's app_id
        # (measured live for the apps below), and against the X11 WM_CLASS only
        # for apps that still run through XWayland.
        Match(wm_class="confirm"),
        Match(wm_class="dialog"),
        Match(wm_class="download"),
        Match(wm_class="error"),
        Match(wm_class="org.gnome.Calculator"),
        Match(wm_class="file_progress"),
        Match(wm_class="notification"),
        Match(wm_class="splash"),
        Match(wm_class="toolbar"),
        Match(wm_class="Thunar"),
        Match(wm_class="org.gnome.Nautilus"),
        Match(wm_class="Vmware-modconfig"),
        Match(wm_class="blueman-manager"),
        Match(wm_class="fortitray"),
        Match(wm_class="Dnieremotewizard"),
        # Every Rusty Teams window floats. Its mod+s t scratchpad window already
        # does, so the rule never takes it out of the dropdown. Its call windows
        # have no app_id, so they are matched by their process instead: the
        # rusty-teams package installs the binary as `teams`.
        Match(wm_class="rusty-teams"),
        Match(func=from_process("teams")),
        # The preview and downloads of Rusty Files; its file lists are tiled.
        Match(func=rusty_files_extra),
        Match(wm_class="nm-connection-editor"),
        Match(wm_class="phone-pair-qr"),  # QR window of the phone pairing
        Match(wm_class="xfce4-appfinder"),
        Match(wm_class=POPUP_WM_CLASS),  # bar widget popups (kitty --class)
        Match(func=lambda c: bool(c.is_transient_for())),
        Match(wm_class="org.gnome.Calendar"),
        Match(wm_class="org.pulseaudio.pavucontrol"),  # Volume Control
        Match(wm_class="confirmreset"),  # gitk
        Match(wm_class="makebranch"),  # gitk
        Match(wm_class="maketag"),  # gitk
        Match(title="branchdialog"),  # gitk
        Match(title="pinentry"),  # GPG key password entry
        Match(wm_class="ssh-askpass"),  # ssh-askpass
        Match(wm_class="localsend_app"),  # LocalSend
        Match(wm_class="com.gabm.satty"),  # screenshot editor
        Match(wm_class="Solaar"),
        Match(wm_class="Boomer"),
        Match(wm_class="Psensor"),
        Match(wm_class="Lxappearance"),
        # Browser open/save dialogs come from the portal process, with no
        # parent window: Qtile has no xdg-foreign to link them to the browser.
        Match(wm_class="xdg-desktop-portal-gtk"),
    ],
)

auto_fullscreen = True
focus_on_window_activation = "smart"
focus_previous_on_window_remove = False
reconfigure_screens = True

auto_minimize = True

wmname = "LG3D"
