# Ubuntu 26.04 desktop setup

This guide covers the desktop around Qtile on Ubuntu 26.04: the wlroots
library its Wayland backend needs, audio, screens, notifications, passwords,
GTK and Qt themes, and the display manager. Steps 1 to 3 of the quick path install Qtile
itself; the rest of the guide is what comes after it. For
the shell and the terminal, see
[shell.md](shell.md). If the machine runs this config on X11 today, start
with [x11-to-wayland.md](x11-to-wayland.md).

## Quick path

1. Install the system packages in [`packages/apt.txt`](../../packages/apt.txt),
   which include what the wlroots build needs:

   ```bash
   sudo apt-get install $(sed 's/#.*//' packages/apt.txt)
   ```

2. Build wlroots 0.20.2 into `/usr/local` ([Wayland backend](#wayland-backend)).
3. Install Qtile with the [README quick start](../../README.md#quick-start):

   ```bash
   ./install.sh --nerd-font --fonts --desktop-themes
   ```

4. Install the desktop extras that [`packages/apt.txt`](../../packages/apt.txt)
   does not list:

   ```bash
   sudo apt install pavucontrol \
       qt5ct qt5-style-kvantum qt5-style-kvantum-themes
   ```

5. Point Qt at Kvantum ([Qt theme](#qt-theme)) and pick a theme
   ([Desktop theme](#desktop-theme)).
6. Build the battery tray applet ([Battery tray](#battery-tray)) and, for the
   phone mirror widget, install its tools ([Phone mirror tools](#phone-mirror-tools)).
7. Log out, pick **Qtile (Wayland)** in GDM ([Display manager](#display-manager)),
   and check the result with the [checklist](#checklist).

## What install.sh already does

| Step | Where |
|---|---|
| Virtual environment, `.env`, Wayland session entry, screen-sharing portal config, notification config, rofi launchers | `./install.sh` |
| Qtile's Wayland backend, compiled into the venv on every run | `./install.sh` (needs [wlroots 0.20](#wayland-backend)) |
| System packages: keybinding targets, bar tools, tray applets | `./install.sh --system-packages` ([`packages/apt.txt`](../../packages/apt.txt)) |
| `CaskaydiaCove Nerd Font` for your user | `./install.sh --nerd-font` |
| Inter and JetBrains Mono for your user | `./install.sh --fonts` |
| MacTahoe GTK, icon, cursor and Kvantum themes for your user | `./install.sh --desktop-themes` |
| Keyring, notifications and tray applets at login | [`autostart.sh`](../../autostart.sh) |
| Monitor layout | `.env`, see [Monitors](../../README.md#monitors) |

The sections below only cover what is left.

## Wayland backend

Qtile 0.37 runs on wlroots 0.20, and Ubuntu 26.04 only packages
`libwlroots-0.19`. Build wlroots 0.20.2 from source into `/usr/local` once;
the packages it needs are in [`packages/apt.txt`](../../packages/apt.txt):

```bash
git clone --branch 0.20.2 --depth 1 \
    https://gitlab.freedesktop.org/wlroots/wlroots.git ~/Source/wlroots-0.20.2
cd ~/Source/wlroots-0.20.2 &&
    test "$(git rev-parse HEAD)" = d783533489e1f75d6886c2ab5c5960090ef268f8 &&
    meson setup build --prefix=/usr/local --buildtype=release -Dexamples=false \
        -Dbackends=drm,libinput,x11 -Dxwayland=enabled &&
    ninja -C build &&
    sudo ninja -C build install &&
    sudo ldconfig
```

The `test` line checks the commit the `0.20.2` tag pointed to when this guide
was written. The build is installed with `sudo` and loaded by the session, so
the `&&` chain stops before building anything if the tag now points somewhere
else (nothing is printed: compare `git rev-parse HEAD` yourself). The `x11`
backend lets you test Qtile nested in a window of an X session.
Check the install:

```bash
ls /usr/local/include/wlroots-0.20/wlr/config.h
ldconfig -p | grep libwlroots-0.20
```

The PyPI wheel of Qtile ships its Wayland backend as C sources only.
`./install.sh` compiles it into the venv after every sync with
[`tools/build_wayland_ffi.py`](../../tools/build_wayland_ffi.py), against the
headers in `/usr/local/include/wlroots-0.20` (set `QTILE_WLROOTS_PATH` for
another location). If wlroots is missing, or the build fails, `install.sh`
stops before `.env` and the session entry. To rebuild the backend by hand:

```bash
QTILE_WLROOTS_PATH=/usr/local/include/wlroots-0.20 \
    .venv/bin/python tools/build_wayland_ffi.py
```

To update wlroots, check out the new tag, put its commit in the `test` line
above once you have checked it, rebuild and reinstall it, then run
`./install.sh` again.

The build also adds explicit sync (`linux-drm-syncobj-v1`) to Qtile, which
0.37 does not offer. Without it, part of a window can turn black or show old
content on NVIDIA each time the bar updates. It takes effect at the next login,
not on a config reload. To rule it out when debugging, start the session with
`WLR_RENDER_NO_EXPLICIT_SYNC=1`.

## Audio

Ubuntu 26.04 ships PipeWire as the sound server. `pipewire-pulse` provides the
PulseAudio API, so the PulseAudio tools work unchanged:

| Tool | Role | Package |
|---|---|---|
| `pamixer` | Volume keys (`XF86AudioRaise/Lower/Mute`) | `packages/apt.txt` |
| `playerctl` | Media keys | `packages/apt.txt` |
| `pasystray` | Tray volume icon: scroll for volume, its menu opens `pavucontrol`. Middle-click mute does not work with Ubuntu's appindicator build; use the mute key | `packages/apt.txt` |
| `pavucontrol` | Graphical mixer: outputs, inputs and per-app volume | Quick path step 4 |

Do not install the `pulseaudio` package. Ubuntu's `pipewire-audio` package
conflicts with it, so apt would remove PipeWire's audio set.

Check that PipeWire runs and sees your outputs with its own tool, `wpctl`
(from `wireplumber`, installed with PipeWire). `pactl` is not installed: it
comes with `pulseaudio-utils`.

```bash
wpctl status
# PipeWire 'pipewire-0' [...]
# ...
# Audio
#  ├─ Sinks:
#  │  *   ... your default output, marked with *
```

## Screens

Qtile sets the monitor layout with `wlr-randr` at login and again whenever a
monitor is plugged in or out, from the variables in `.env` (see
[Monitors](../../README.md#monitors)). Make lasting changes there. Qtile
places up to three monitors left to right and turns the others off; with the
lid closed and an external monitor connected, the laptop
panel stays off. Wayland has no primary output: `QTILE_PRIMARY_MONITOR` only
chooses which monitor gets the main bar and the focus at login, wherever it
sits. To move the main bar to another monitor, change it in `.env` and reload
Qtile with `mod + Shift + r`; no new login is needed. `mod + w`, `mod + e` and `mod + r` focus the monitors from left to
right, and `mod + q` the primary one. At login the monitors show workspaces
1, 2, 3... from left to right; `QTILE_SCREEN_GROUPS` changes which.

To see the output names and serials the variables use, or to try a layout
during a session:

```bash
wlr-randr          # connected outputs, such as DP-1, HDMI-A-1 or eDP-1
wlr-randr --json   # the same, with the "serial" field
```

## Keyboard layout

Qtile reads the keyboard layout from `/etc/default/keyboard` (`XKBLAYOUT`,
`XKBVARIANT` and `XKBOPTIONS`) at every start and config reload. Wayland does
not take it from anywhere else, so a missing layout means `us`. To change it
for the whole system, then reload Qtile (`mod + Shift + r`):

```bash
sudo dpkg-reconfigure keyboard-configuration
```

## Screenshots

`mod + Shift + s` captures a region you select and `mod + Alt + f` captures
every monitor, with `grim` and `slurp` (installed from `packages/apt.txt`).
Captures go to `~/Pictures/Screenshots` (your XDG Pictures folder) and are
copied to the clipboard.

To annotate them before saving, install [satty](https://github.com/Satty-org/Satty)
(optional). It is not packaged for Ubuntu 26.04, so take the prebuilt x86-64
binary from its releases page. With satty installed, every capture is
copied and opens in its editor. satty copies it again after each annotation, and
saves it to the same folder only when you press `Ctrl + s`. The script needs satty
0.21 or newer; if satty fails, the capture is saved without it.

1. Download `satty-x86_64-unknown-linux-gnu.tar.gz` from the
   [latest release](https://github.com/Satty-org/Satty/releases/latest) and
   check it against the SHA-256 digest shown next to the file:

   ```bash
   sha256sum ~/Downloads/satty-x86_64-unknown-linux-gnu.tar.gz
   ```

2. Unpack it and install the binary into `~/.local/bin`, which Ubuntu puts on
   `PATH` at login when the folder exists:

   ```bash
   tmp=$(mktemp -d)
   tar -xzf ~/Downloads/satty-x86_64-unknown-linux-gnu.tar.gz -C "$tmp"
   mkdir -p ~/.local/bin
   install -m 755 "$(find "$tmp" -type f -name satty)" ~/.local/bin/satty
   rm -rf "$tmp"
   satty --version
   ```

satty needs GTK 4 and libadwaita (`libgtk-4-1`, `libadwaita-1-0`,
`libepoxy0`), which an Ubuntu desktop already has. To update it, repeat both
steps with the newer release; to remove it, delete `~/.local/bin/satty`.

## Screen recording

`mod + Alt + s` records a region you select, without sound. Press it again to
stop. The video goes to `~/Videos/Recordings` (your XDG Videos folder) as an
H.264 MP4, and its path is copied to the clipboard.

`record.sh` uses `slurp` and `wf-recorder` (installed from `packages/apt.txt`).
It encodes on the NVIDIA GPU, and on the CPU when the GPU encoder cannot start:
on other GPUs, or for a region too small for NVENC.

## Screen zoom

`ctrl + 1` zooms into the monitor under the mouse with
[wooz](https://github.com/negrel/wooz), which replaces the X11-only `boomer`.
It freezes that monitor and shows the capture fullscreen: the mouse wheel
zooms, a left-button drag pans, a double click resets, and `Esc`, a right
click or `ctrl + 1` again closes it. It does not zoom live. wooz is not packaged for Ubuntu
26.04; build it once from the last upstream commit (the repository is
archived) with the packages from `packages/apt.txt`:

```bash
git clone https://github.com/negrel/wooz.git ~/Source/wooz
cd ~/Source/wooz
git checkout 24e2856bf2cc13810f00971ae143973840555321
meson setup build
ninja -C build
sudo ninja -C build install    # installs /usr/local/bin/wooz
```

Without wooz, `ctrl + 1` shows a notification that points here.

## Notifications

`mako` shows the pop-ups that `notify-send` and other apps send.
`./install.sh --system-packages` installs it (`mako-notifier` in
[`packages/apt.txt`](../../packages/apt.txt)) and `autostart.sh` starts it at
every login. `./install.sh` also copies
[`src/assets/mako/config`](../../src/assets/mako/config) to
`~/.config/mako/config`: notifications close after 5 seconds, critical ones
(a low battery) stay until clicked, and apps that set their own timeout keep
it. Without that file mako keeps every notification until it is clicked. A
copy you edited is kept; after editing it, apply it with `makoctl reload`.
For the other options see `man 5 mako`. Test it after logging in:

```bash
notify-send "Notification test"
```

Do not use `notification-daemon`: under Wayland it crashes (signal 11) as
soon as D-Bus starts it. If you registered it with D-Bus for an older setup,
remove its service file, `~/.local/share/dbus-1/services/org.freedesktop.Notifications.service`
or the same name under `/usr/share/dbus-1/services/`. Otherwise D-Bus can
start it when a notification arrives before `mako`.

## Passwords

`Ctrl + Alt + p` runs [`passwords.sh`](../../passwords.sh), which opens
[rofi-rbw](https://github.com/fdw/rofi-rbw): a rofi menu over your Bitwarden
vault that types the chosen entry into the focused window, or copies it. It
reads the vault through [rbw-ng](https://github.com/TimotheFCN/rbw-ng), an
unofficial Bitwarden client whose agent keeps the vault unlocked for a while.
rbw-ng is a fork of [rbw](https://github.com/doy/rbw) with the same commands
(`rbw`, `rbw-agent`) and configuration;
[why the fork](#going-back-to-the-original-rbw) is explained below.
`./install.sh --system-packages` installs `wtype`, the typer rofi-rbw uses
under Wayland ([`packages/apt.txt`](../../packages/apt.txt)). The rest is
newer than Ubuntu 26.04 packages:

| Piece | Needs | Ubuntu has |
|---|---|---|
| rbw | 1.14 or later (rofi-rbw runs `rbw list --raw`) | 1.13.2 |
| wl-clipboard | 2.3 or later (rofi-rbw copies with `wl-copy --sensitive`) | 2.2.1 |
| rofi-rbw | not packaged | none |

With the older versions the menu never opens (rbw), or copying does
nothing while typing still works (wl-clipboard), and nothing is logged.

Install the rbw-ng 1.24.0 release binaries into `/usr/local/bin`, which comes
before `/usr/bin` on PATH. The `test` line checks the checksum the tarball
had when this guide was written:

```bash
cd "$(mktemp -d)" &&
    curl -fsSLO https://github.com/TimotheFCN/rbw-ng/releases/download/1.24.0/rbw-ng-1.24.0-x86_64-unknown-linux-musl.tar.gz &&
    test "$(sha256sum < rbw-ng-1.24.0-x86_64-unknown-linux-musl.tar.gz)" = \
        "af2cb5c8616b9783643c97ec37a2936857cc10a880dea6ab3c5731962523a66b  -" &&
    tar -xzf rbw-ng-1.24.0-x86_64-unknown-linux-musl.tar.gz &&
    cd rbw-ng-1.24.0-x86_64-unknown-linux-musl &&
    sudo install -m 755 rbw rbw-agent /usr/local/bin/ &&
    sudo install -D -m 644 completion/zsh /usr/local/share/zsh/site-functions/_rbw
rbw --version   # rbw-ng 1.24.0
```

After replacing rbw, stop the agents that are still running the old version
with `pkill rbw-agent` (each profile has its own): a new client talking to an
old agent can wait forever.

Build wl-clipboard 2.3.0 into `/usr/local` (meson and the Wayland headers are
already in `packages/apt.txt`); the `test` line checks the tag's commit:

```bash
git clone --branch v2.3.0 --depth 1 \
    https://github.com/bugaevc/wl-clipboard.git ~/Source/wl-clipboard-2.3.0
cd ~/Source/wl-clipboard-2.3.0 &&
    test "$(git rev-parse HEAD)" = 67a7b937895bceec1ae5ccebb10216f63f70ca1b &&
    meson setup build --prefix=/usr/local &&
    ninja -C build &&
    sudo meson install -C build
wl-copy --version   # wl-clipboard 2.3.0
```

Install rofi-rbw for your user:

```bash
uv tool install rofi-rbw
```

uv puts it in `~/.local/bin`. GDM starts Qtile without that directory on
PATH, so `src/config.py` adds it when it exists. Then log in to your vault
once:

```bash
rbw config set email you@example.com   # the official bitwarden.com server is the default
rbw login                               # master password, then your two-step code
rbw list | head -3                      # names of a few entries: it works
```

This build supports email, authenticator-app and Yubico OTP two-step login,
not passkeys, security keys or Duo. An account without two-step login gets a
verification code by email on every new device, and `rbw login` asks for it.
If the login still fails, register this device with your personal API key
first, then log in again:

```bash
rbw register   # asks for client_id and client_secret
```

The key is in the Bitwarden web vault under **Settings → Security → Keys →
View API key**. The agent logs the cause of a failed login in
`~/.local/share/rbw/agent.err` (`rbw-work` for a profile named `work`).

### Several accounts

Each rbw profile is a separate account, with its own config, vault and
agent. The default profile lives in `~/.config/rbw`; a profile named `work`
lives in `~/.config/rbw-work` and is selected with `RBW_PROFILE=work`. Set one
up the same way as the default one:

```bash
RBW_PROFILE=work rbw config set email you@work.example
RBW_PROFILE=work rbw login
```

With one profile, `Ctrl + Alt + p` opens it straight away. With several, it
first asks which one, listing each profile with its email (the default one
as `default`); `Esc` closes the menu.

An account on the EU server (`vault.bitwarden.eu`) needs one more setting
before `rbw login`, written exactly like this: rbw derives the other EU
addresses (identity, vault, notifications) from this value.

```bash
RBW_PROFILE=work rbw config set base_url https://api.bitwarden.eu
```

### Going back to the original rbw

The original rbw is the preferred client, and rbw-ng is a stopgap. As of
2026-12-24, rbw 1.15.0 is its latest release and cannot use an EU account:

- [ ] [rbw issue #400](https://github.com/doy/rbw/issues/400): the server
      refuses the login with `invalid_client_version`.
- [ ] [rbw issue #401](https://github.com/doy/rbw/issues/401): the sync fails
      on new accounts, which store their entries in a newer format.

Go back when an rbw release fixes both and reads accounts with Bitwarden's V2
encryption: rbw-ng saves the entries it edits on those accounts in a format
that older clients cannot read. For each profile, run `rbw purge` with rbw-ng
(it deletes the local copy of the vault, not the vault on the server), then
stop the agents, install the rbw release over these binaries, and log in
again. The profiles' configuration stays valid.

## Desktop theme

Each theme in [`themes/`](../../themes) names the GTK, icon, cursor and
Kvantum themes that match its colours: the **MacTahoe** family by
vinceliuice, in a light and a dark variant. `./install.sh --desktop-themes`
installs them for your user, without `sudo` (see the
[README](../../README.md#quick-start) for what it checks first).

`tools/theme.py` applies a theme to the whole desktop at once:

```bash
.venv/bin/python tools/theme.py set nord dark
.venv/bin/python tools/theme.py mode toggle
```

It sets the GTK, icon and cursor themes and the light or dark preference with
`gsettings`, selects the Kvantum theme, and writes the colour files for kitty,
rofi and mako (each needs one line in its config, listed in
[Themes](../../README.md#themes)). GTK apps under Wayland take the theme from
GSettings, so an older `~/.config/gtk-3.0/settings.ini` with other theme names
does not get in the way. Restart open GTK apps to see a change.

libadwaita apps (most GTK 4 GNOME apps) ignore the GTK theme and only follow
the light or dark preference. If an earlier setup ran the Orchis script with
`-l`, its links in `~/.config/gtk-4.0` (`assets`, `gtk.css` and
`gtk-dark.css`) keep them on Orchis whatever the theme. The same script
removes them:

```bash
~/.cache/themes/Orchis-theme/install.sh -r -l
```

A theme whose MacTahoe variant is missing still switches the bar and the
terminal colours; `tools/theme.py` names what it skipped. Classic has no
desktop themes and leaves GTK and Qt as they are.

Without the theme's MacTahoe icons, the tray looks icons up in **Tela**
(`Tela-dark` on a dark bar, `Tela-light` on a light one), which classic uses
too. Its own script installs both for your user:

```bash
git clone --depth=1 https://github.com/vinceliuice/Tela-icon-theme.git ~/.cache/Tela-icon-theme
~/.cache/Tela-icon-theme/install.sh
```

## Qt theme

Qt apps ignore the GTK theme. `qt5ct` lets you pick their style, and the
Kvantum style engine draws it.

1. Tell Qt to use `qt5ct`. Add this line to `~/.profile`, which GDM reads at
   login:

   ```bash
   export QT_QPA_PLATFORMTHEME=qt5ct
   ```

2. Log out and back in, run `qt5ct`, and set **Style** to `kvantum`.
3. Pick a theme with `tools/theme.py` ([Desktop theme](#desktop-theme)): it
   selects the matching MacTahoe Kvantum theme. Running Qt apps keep their
   look until they restart.

Use either `qt5ct` or `QT_STYLE_OVERRIDE=kvantum`, not both. The
[legacy Kali guide](kali.md#qt-tuned-to-kde-and-lxqt) uses the override; it
forces Kvantum but leaves the fonts, icons and colors to each app.

## Battery tray

The battery icon is [upowertray](https://github.com/BenGWeeks/upowertray), a
Qt 6 StatusNotifierItem applet that reads UPower; `autostart.sh` starts it with
the other tray applets. Its PPA has no build for Ubuntu 26.04 (only noble,
questing and devel), so build v1.1.8 from source into `/usr/local`. The `test`
line checks the tag's commit:

```bash
sudo apt install qt6-base-dev qt6-tools-dev libgl1-mesa-dev cmake build-essential
git clone --branch v1.1.8 --depth 1 \
    https://github.com/BenGWeeks/upowertray.git ~/Source/upowertray-1.1.8
cd ~/Source/upowertray-1.1.8 &&
    test "$(git rev-parse HEAD)" = 855f6ef4ad0780ee35f2f97cc9fb431e4196f87a &&
    mkdir -p build && cd build &&
    cmake .. &&
    make &&
    sudo make install
```

The critical-battery action (for example hibernating) stays UPower's own:
`CriticalPowerAction` in `/etc/UPower/UPower.conf`.

## Phone mirror tools

The [phone mirror widget](../../README.md#phone-mirror-widget) runs three programs
that [`packages/apt.txt`](../../packages/apt.txt) does not all cover:

| Tool | Role | Where it comes from |
|---|---|---|
| `scrcpy` | Mirrors the phone | Not in [`packages/apt.txt`](../../packages/apt.txt). Unpack the Linux release from [scrcpy's releases](https://github.com/Genymobile/scrcpy/releases), or build it from source, so that it is `/opt/genymobile/scrcpy` |
| `adb` | Finds, pairs and connects the phone | Not in [`packages/apt.txt`](../../packages/apt.txt). Use the `adb` that comes with scrcpy, as `/opt/genymobile/adb` |
| `zenity` | Setup and manual pairing forms | [`packages/apt.txt`](../../packages/apt.txt) |

`/opt/genymobile/` is where the bar looks by default; to use other paths, set
`QTILE_PHONE_MIRROR_SCRCPY_PATH` and `QTILE_PHONE_MIRROR_ADB_PATH` in `.env`
([Phone mirroring settings](../../README.md#phone-mirroring)). Without
them the widget shows `PHONE:ERR`.

## Screen sharing

On Wayland, apps share the screen and take screenshots through
xdg-desktop-portal. On wlroots compositors such as Qtile the
ScreenCast backend is `xdg-desktop-portal-wlr`, and `xdg-desktop-portal-gtk`
covers the rest (file pickers). Both are in
[`packages/apt.txt`](../../packages/apt.txt). Two more pieces connect them to
the session:

- `./install.sh` copies
  [`qtile-portals.conf`](../../src/assets/portals/qtile-portals.conf) to
  `~/.config/xdg-desktop-portal/`. The session entry sets
  `XDG_CURRENT_DESKTOP=qtile`, and the wlr backend does not declare itself
  for qtile, so without this file no backend handles screen sharing. A copy
  you edited is kept.
- `autostart.sh` passes `WAYLAND_DISPLAY`, `DISPLAY` and `XDG_CURRENT_DESKTOP`
  to systemd user services, where the portals run, and then restarts the
  portals. They outlive a logout, so after a new login they would still be
  bound to the previous compositor and offer no monitor to share.

Only whole monitors can be shared, not single windows. To pick the monitor,
click it with the `slurp` crosshair that appears. `xdg-desktop-portal-wlr`
can share a window, but only on compositors with the
`ext-foreign-toplevel-list-v1` and `ext-image-copy-capture-v1` protocols, and
Qtile 0.37 has neither. Apps that offer "Share a window" show an error
instead.

If sharing offers nothing, check the portals after logging in. The last
command prints `u 0` when no backend offers a source to share:

```bash
systemctl --user status 'xdg-desktop-portal*'
systemctl --user show-environment | grep -E 'WAYLAND_DISPLAY|XDG_CURRENT_DESKTOP'
busctl --user get-property org.freedesktop.portal.Desktop /org/freedesktop/portal/desktop org.freedesktop.portal.ScreenCast AvailableSourceTypes
```

Restarting the portals by hand fixes a stale one:

```bash
systemctl --user restart xdg-desktop-portal-wlr xdg-desktop-portal-gtk xdg-desktop-portal
```

## Display manager

Ubuntu 26.04 uses **GDM**. It lists every session in
`/usr/share/wayland-sessions/`, where `install.sh` registers
`qtile-venv.desktop` to run `qtile start -b wayland`. No GDM configuration is
needed. An install from before the Wayland move also left an X11 entry in
`/usr/share/xsessions/qtile-venv.desktop`; `install.sh` reports it with the
`sudo rm` command that removes it, since this config no longer runs on X11.

1. Log out.
2. Click your user.
3. Open the gear menu in the bottom-right corner and pick **Qtile (Wayland)**.
4. Enter your password.

GDM remembers the choice for the next login. If **Qtile (Wayland)** is missing,
rerun `./install.sh` without `--skip-session`.

## Laptop special keys

If a laptop key (such as the Copilot key or an `Fn` key) does nothing in
Qtile, see [laptop-keys.md](laptop-keys.md).

## Checklist

- [ ] `wpctl status` lists PipeWire's outputs with your default one marked `*`, and the volume keys work.
- [ ] `notify-send "Notification test"` shows a pop-up.
- [ ] `Ctrl + Alt + p` opens the Bitwarden menu ([Passwords](#passwords)).
- [ ] GTK apps (such as Nautilus) use the theme's MacTahoe GTK theme and icons, and `.venv/bin/python tools/theme.py mode toggle` switches them, the bar and the wallpaper between light and dark.
- [ ] Qt apps (such as `qt5ct` itself) use the theme's MacTahoe Kvantum theme.
- [ ] The tray shows the volume, network and battery (`upowertray`) icons.
- [ ] `mod + Shift + s` lets you select a region and saves it to `~/Pictures/Screenshots` (or opens it in satty). Either way it can be pasted right away.
- [ ] `mod + Alt + s` records a region and, pressed again, saves it to `~/Videos/Recordings`.
- [ ] Screen sharing works in a call (for example in rusty-teams): the app
      asks which output to share. If nothing is offered, see
      [Screen sharing](#screen-sharing).
- [ ] To test config changes without logging out, run `./test-nested.sh` from an X11 session ([Try it without logging out](../../README.md#try-it-without-logging-out)).

## Next step

Set up zsh, its plugins, Powerlevel10k and kitty with [shell.md](shell.md).
