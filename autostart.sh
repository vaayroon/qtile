#!/bin/sh
#
# autostart.sh — Start the session helpers and tray applets once per login.
#
# Qtile runs this script in the background at the start of each session. Its
# output goes to $XDG_DATA_HOME/qtile/autostart.log. It is plain POSIX sh, so
# it needs neither zsh nor bash. Every program is optional: a missing one is
# reported in the log and skipped, and the rest still start.

# Start a program in the background, or report it as missing.
start() {
    if command -v "$1" >/dev/null 2>&1; then
        "$@" &
    else
        echo "autostart: $1 not found, skipping"
    fi
}

##### Environment for D-Bus and systemd user services #####

# The whole environment for D-Bus activated services such as the keyring.
start dbus-update-activation-environment --all
# systemd user services only get what the screen-sharing portals need
# (xdg-desktop-portal and xdg-desktop-portal-wlr): the compositor's socket and
# the desktop name that selects qtile-portals.conf. Ubuntu's Xsession.d also
# passes systemd only a minimal subset.
start dbus-update-activation-environment --systemd WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP
start gnome-keyring-daemon --start --components=secrets

##### Tray applets (StatusNotifierItem) #####

# The battery is the bar's Battery widget, not a tray applet.

### Volume icon
# Only new-device pop-ups: the default one on scroll covers the icon and
# blocks further scrolling.
start pasystray --notify=none --notify=new

### Disk manager
# --appindicator: its default GtkStatusIcon (XEmbed) cannot show on Wayland.
start udiskie -t --appindicator

### Network manager
start nm-applet

### Bluetooth
start blueman-applet
