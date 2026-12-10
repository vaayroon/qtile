# Moving a machine from X11 to Wayland

This guide moves a machine that runs this config on X11 (the `x11` branch, or
`main` before the Wayland move) to the Wayland session. There are two ways to
do it:

- [Wayland only](#wayland-only): one checkout, one session.
- [Wayland with an X11 fallback](#wayland-with-an-x11-fallback): a second
  checkout of the `x11` branch keeps an X11 session in the login screen, for
  the days something only works on X11.

`main` no longer runs on X11, so the fallback cannot reuse the Wayland
checkout: it needs its own copy of the `x11` branch.

## Before you start

Check that the machine can run the Wayland session:

```bash
lsb_release -ds                                     # Ubuntu 26.04
cat /sys/module/nvidia_drm/parameters/modeset       # NVIDIA only: Y
cat /sys/module/nvidia_drm/parameters/fbdev         # NVIDIA only: Y
lspci -nn | grep -Ei 'vga|3d|display'               # which GPUs there are
```

With an NVIDIA GPU, both parameters must be `Y`. NVIDIA's driver README
requires `modeset=1` for Wayland and recommends `fbdev=1`, which keeps the
kernel's simple framebuffer from driving the same screen. The config is tested
on machines with a single NVIDIA GPU driving every screen. A laptop with an
integrated GPU and an NVIDIA one has not been tested.

Then read what changes on Wayland, because some of it may decide which way
you go:

| What | On Wayland with Qtile |
|---|---|
| Being controlled remotely (AnyDesk, TeamViewer, RustDesk incoming) | AnyDesk does not support incoming connections on Wayland. TeamViewer and RustDesk call it experimental, and Qtile's portal (xdg-desktop-portal-wlr) has no RemoteDesktop interface. Controlling other machines works. |
| Sharing your screen in a call | Whole monitors only, not single windows. Qtile 0.37.1 lacks the protocols that window sharing needs (draft PR [qtile#5681](https://github.com/qtile/qtile/pull/5681)). |
| VMware and other apps that need every key | Qtile keeps Super and Alt+Tab for itself. `mod + F12` enters a passthrough mode that hands every key to the window; `mod + F12` again leaves it. The bar shows `passthrough` while it is on. |
| `boomer` (the "zoom" launcher) | X11 only. `ctrl + 1` now runs [wooz](ubuntu.md#screen-zoom) on the monitor under the mouse; it zooms a frozen capture, not the live screen. |
| Clipboard tools | `xclip` and `xsel` do not reach Wayland apps; use `wl-copy` and `wl-paste`. |
| Remmina, browsers, VS Code, WPS, Java apps (AutoFirma) | Work, natively or through Xwayland. |

## Wayland only

1. Keep a copy of the X11 `.env`, since its output names stop matching:

   ```bash
   cp ~/.config/qtile/.env ~/.config/qtile/.env.x11
   ```

2. Move the checkout to `main` and install it. `install.sh` builds Qtile's
   Wayland backend, which needs wlroots 0.20.2 first
   ([Wayland backend](ubuntu.md#wayland-backend)):

   ```bash
   cd ~/.config/qtile
   git fetch origin
   git switch main
   git pull --ff-only
   sudo apt-get install $(sed 's/#.*//' packages/apt.txt)
   ./install.sh
   ```

3. Remove the old X11 session entry. `install.sh` prints this command when it
   finds the entry:

   ```bash
   sudo rm /usr/share/xsessions/qtile-venv.desktop
   ```

4. Log out and pick **Qtile (Wayland)** in the login screen
   ([Display manager](ubuntu.md#display-manager)).

5. Fix the monitor variables in `.env`. On Wayland the outputs have kernel
   names (`eDP-1`, `DP-1`, `HDMI-A-1`), not the NVIDIA X11 ones (`DP-0`,
   `HDMI-0`, `DP-2`). The serials can differ from what `xrandr` showed too. List
   them from the new session:

   ```bash
   wlr-randr
   ```

   Each output starts with its name, followed by its make, model and serial.

   Then set the order, the primary monitor and the login workspaces
   ([Screens](ubuntu.md#screens)). For example, for a laptop with two external
   monitors where the panel sits on the right:

   ```bash
   QTILE_SCREEN_PORT_ORDER=HDMI-A-1,DP-1,eDP-1
   QTILE_PRIMARY_MONITOR=DP-1
   QTILE_SCREEN_GROUPS=
   ```

   `.env.example` lists every variable. Delete `QTILE_TERMINAL` if it is still
   there: the Wayland config ignores it and logs a warning.

6. Log out and in again, and go through the [checklist](ubuntu.md#checklist).
   On a laptop, also check:

   - Brightness keys: they use `brightnessctl`. If they do nothing, see which
     device `ls /sys/class/backlight` lists and whether
     `brightnessctl --list` can change it.
   - Suspend and resume: with NVIDIA, `systemctl is-enabled
     nvidia-suspend.service nvidia-resume.service` should print `enabled`
     twice.
   - Closing the lid with external monitors: the panel turns off at the next
     login or monitor change, not the moment the lid closes.

## Wayland with an X11 fallback

Do every step of [Wayland only](#wayland-only) except step 3: the X11 entry
from the old install is replaced by the fallback below, which has its own
name. Then:

1. Clone the `x11` branch into its own directory:

   ```bash
   git clone --branch x11 https://github.com/vaayroon/qtile.git ~/.config/qtile-x11
   ```

2. Give it the X11 `.env` you saved in step 1:

   ```bash
   cp ~/.config/qtile/.env.x11 ~/.config/qtile-x11/.env
   ```

3. Install it with a session entry of its own, so it does not overwrite the
   old `qtile-venv.desktop` that the Wayland `install.sh` warns about:

   ```bash
   cd ~/.config/qtile-x11
   QTILE_XSESSION_FILE=/usr/share/xsessions/qtile-x11.desktop ./install.sh
   sudo rm -f /usr/share/xsessions/qtile-venv.desktop
   ```

4. The login screen now lists **Qtile (Wayland)** and **Qtile (venv)**, the
   X11 one. Ubuntu 26.04 still starts X11 sessions for desktops other than
   GNOME ([release notes](https://documentation.ubuntu.com/release-notes/26.04/summary-for-lts-users/)).

The two checkouts are independent: changes to `main` do not reach the X11
session, and the `x11` branch gets no new work. Keep the X11 `.env` with the
X11 output names. Both write the rofi launchers of the scratchpads to
`~/.local/share/applications`; each session rewrites them for its own
checkout when it starts, so they always point at the running one.

To drop the fallback later:

```bash
sudo rm /usr/share/xsessions/qtile-x11.desktop
rm -rf ~/.config/qtile-x11
```
