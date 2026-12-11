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

# Run a program and wait for it, or report it as missing or failed.
run() {
    if command -v "$1" >/dev/null 2>&1; then
        "$@" || echo "autostart: $1 failed with exit status $?"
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
# passes systemd only a minimal subset. It runs in the foreground so the
# portals below restart with this session's values.
run dbus-update-activation-environment --systemd WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP
# The portals are systemd user services that outlive a logout. After a new
# login they are still bound to the previous compositor, so screen sharing
# offers no monitor. Restart them on this one. --no-block queues the restarts
# without waiting, so a portal stuck on the compositor does not hold up the
# keyring and the tray applets below.
run systemctl --user --no-block restart xdg-desktop-portal-wlr xdg-desktop-portal-gtk xdg-desktop-portal
start gnome-keyring-daemon --start --components=secrets

##### Notifications #####

# Shows the pop-ups from notify-send and apps. notification-daemon crashes
# under Wayland; mako is a native Wayland daemon.
start mako

##### Tray applets (StatusNotifierItem) #####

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

### Battery
# Battery charge and power settings (upowertray, built from source: see
# docs/setup/ubuntu.md). UPower still runs the critical action itself
# (CriticalPowerAction in /etc/UPower/UPower.conf).
start upowertray
