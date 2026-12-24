# Qtile — Personal Tiling Window Manager Config

[![CI](https://github.com/vaayroon/qtile/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vaayroon/qtile/actions/workflows/ci.yml)

A complete, batteries-included [Qtile](https://qtile.org/) configuration for Wayland: multi-monitor aware, a slightly see-through bar with MacTahoe icons, media/brightness keys, and a custom widget to mirror and control an Android phone over wireless ADB + scrcpy.

> Built and tested on Ubuntu 26.04.1 LTS with Python 3.14 and Qtile 0.37.1.

![Session selector](.screenshots/select_manager.png)

---

## Features

- **Modular config** — keys, groups, layouts, screens, hooks, and widgets live in separate files under `src/modules/`.
- **Dynamic multi-monitor** — one bar per output Qtile reports; after startup and on every hotplug `wlr-randr` places them left to right, in an order configurable by serial or port, and turns the laptop panel off when the lid is closed.
- **11 layouts** — MonadTall, MonadWide, Max, Tile, Stack, TreeTab, Matrix, and more.
- **Powerline status bar** — system updates, crypto ticker, CPU/GPU temps, memory, network, clock, and a system tray.
- **Phone mirroring widget** — start/stop scrcpy, reconnect or switch device, and control phone volume straight from the bar.
- **App launcher registry** — the app keys live in [`launchers.toml`](launchers.toml), with personal additions in a gitignored local file; see [App launchers](#app-launchers).
- **Keybinding cheat sheet** — `mod + F1` lists every binding in rofi; the [Keybindings](#keybindings) tables are generated from the same `desc` strings.
- **`.env`-driven** — runtime behavior (monitor ordering, phone mirror, optional bar widgets) is configured through environment variables, not hardcoded.
- **Reproducible deps** — managed and locked with [uv](https://docs.astral.sh/uv/) (`uv.lock`, exact installs); linted, formatted and type-checked with `ruff` and `mypy`, gated by GitHub Actions CI and local pre-commit hooks.

---

## Requirements

- **wlroots 0.20**, built from source into `/usr/local`: Qtile's Wayland backend needs it and Ubuntu 26.04 does not package it. See [Wayland backend](docs/setup/ubuntu.md#wayland-backend).
- **Python 3.14+** from your distro (`/usr/bin/python3.14`). The venv backs your login session, so `install.sh` builds it on that exact interpreter (override with `PYTHON=/path/to/python3.14 ./install.sh`) and fails if `.venv/pyvenv.cfg` says otherwise; uv never downloads a Python. Merely having a Homebrew or pyenv Python earlier on your `PATH` does not change this.
- **[uv](https://docs.astral.sh/uv/)** — manages the virtual environment and dependencies. `install.sh` requires it but never installs it for you:

  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

  Other installation methods are listed in the [uv docs](https://docs.astral.sh/uv/getting-started/installation/).
- **Inter** for the bar; until it is installed, the bar falls back to the default sans-serif font. `./install.sh --fonts` installs it, with JetBrains Mono, for your user.
- A **Nerd Font**: TreeTab's tabs and the scratchpad terminal use `CaskaydiaCove Nerd Font`. `./install.sh --nerd-font` installs it for your user, or grab it from [nerdfonts.com](https://www.nerdfonts.com/).
- A display manager that reads `/usr/share/wayland-sessions/` (GDM, SDDM, etc.).
- The **system packages** in [`packages/apt.txt`](packages/apt.txt): the native libraries the venv loads (cairo, pango, xcb), what the wlroots and Wayland backend builds need, the X utilities and the programs the keybindings, bar and autostart use. On Ubuntu 26.04, `./install.sh --system-packages` installs them.

---

## Quick start

This config is designed to live at `~/.config/qtile`.

```bash
git clone https://github.com/vaayroon/qtile.git ~/.config/qtile
cd ~/.config/qtile
./install.sh
```

`install.sh` syncs the virtual environment from `uv.lock`, compiles Qtile's
Wayland backend into it, sets up `.env` from the template, registers the Wayland session entry (that step prompts for
`sudo`), installs the [screen-sharing portal config](docs/setup/ubuntu.md#screen-sharing), and writes a rofi launcher per
[scratchpad](#toggle-from-rofi-or-a-script). Then **log out and pick "Qtile (Wayland)"** from your display manager.

Useful flags:

| Flag | Effect |
|---|---|
| `--system-packages` | First run `sudo apt-get update` and `sudo apt-get install` with every package in [`packages/apt.txt`](packages/apt.txt). The names target Ubuntu 26.04, and apt asks before it installs. It fails without `apt-get`. Without the flag, apt is never touched. |
| `--nerd-font` | Install `CaskaydiaCove Nerd Font` into `~/.local/share/fonts` (no `sudo`). It downloads a pinned Nerd Fonts release, refuses it unless the SHA-256 matches, and is skipped when `fc-list` already finds the font. |
| `--fonts` | Install Inter (its static files, which Pango matches as `Inter Medium` and `Inter Semibold`) and JetBrains Mono into `~/.local/share/fonts/qtile-Inter` and `qtile-JetBrainsMono` (no `sudo`; a font folder of your own is never touched), the same way: pinned downloads, SHA-256 checked, each skipped when `fc-list` already finds it. Needs `unzip`. |
| `--desktop-themes` | Install the MacTahoe GTK, icon, cursor and Kvantum themes that `tools/theme.py` switches between, for your user: GTK themes in `~/.themes`, icons and cursors in `~/.local/share/icons`, Kvantum in `~/.config/Kvantum`. It downloads pinned commits, checks their SHA-256 and runs MacTahoe's own GTK and icon installers. It never uses `sudo`: it stops first when `sassc`, `glib-compile-resources`, `xmllint` or `gtk-update-icon-cache` is missing (all in `packages/apt.txt`), and it removes the `gnome-theme-switcher` app MacTahoe's GTK installer adds, unless you had it already. Skipped when every theme is already installed. |
| `--dev` | Also install the dev tools (`ruff`, `mypy`, `pytest`, `pytest-asyncio`, `pre-commit`). Without it they are removed. |
| `--force` | Recreate the virtual environment. The old one is moved to `.venv.bak` while the new one is synced, restored if the sync or the Wayland backend build fails, and deleted once both succeed. |
| `--skip-session` | Don't write the Wayland session entry (no `sudo`). It replaces `--skip-xsession`, which now stops the run with a message naming the new flag. |

Environment overrides (set them on the command line; `install.sh` does not read `.env`):

| Variable | Default | Effect |
|---|---|---|
| `PYTHON` | `/usr/bin/python3.14` | Interpreter uv builds the venv on. See [Requirements](#requirements). |
| `QTILE_WLROOTS_PATH` | `/usr/local/include/wlroots-0.20` | The wlroots 0.20 headers the Wayland backend is compiled against. An empty value uses the default. The run stops before `.env` when `wlr/config.h` is missing there. |
| `QTILE_SESSION_FILE` | `/usr/share/wayland-sessions/qtile-venv.desktop` | Where the Wayland session entry is written. It replaces `QTILE_XSESSION_FILE`; a non-empty value of the old variable stops the run before any work, with a message naming the new one. An empty value uses the default. The directory must already exist: the script does not create it, and a missing one fails the run after the venv is synced. When the existing entry (or, for a new one, the directory) is not writable, the entry is written with `sudo tee`. A relative path is resolved against the directory you run the script from. |

> The script is re-runnable. `.env` is never overwritten, and `.venv` is
> converged to `uv.lock` on every run: missing packages are installed and
> unlocked ones are pruned (dev tools included, unless `--dev`). uv leaves the
> venv's seed packages (such as `pip`) alone, so they may still be present.
> Use `--force` to rebuild the venv from scratch. If the sync fails, the script
> exits non-zero before writing `.env` or any session entry.

### Manual setup

Prefer to do it by hand? The steps the script performs:

```bash
uv sync --locked --no-dev                    # 1. .venv + runtime dependencies from uv.lock
.venv/bin/python tools/build_wayland_ffi.py  # 2. Wayland backend (needs wlroots 0.20)
cp .env.example .env && $EDITOR .env         # 3. configure
```

Then register the session by creating `/usr/share/wayland-sessions/qtile-venv.desktop`:

```ini
[Desktop Entry]
Name=Qtile (Wayland)
Comment=Qtile Wayland Session
Type=Application
Keywords=wm;tiling
DesktopNames=qtile
Path=/home/YOUR_USER/.config/qtile
Exec=/home/YOUR_USER/.config/qtile/.venv/bin/qtile start -b wayland -c /home/YOUR_USER/.config/qtile/src/config.py
```

> ⚠️ Replace `YOUR_USER` with your username. `Exec` and `Path` must be absolute —
> the display manager does not expand `~`. `Path` sets the session's working
> directory (the display manager would otherwise use `$HOME`); `.env` is resolved
> from the config's own location, so it is loaded either way.

### Try it without logging out

Run `./test-nested.sh` from an X11 session to run the config as a nested Wayland compositor, each output in its own window. It validates the config with `qtile check` first, so a typo never costs you a black screen, then starts Qtile with the wlroots x11 backend (`WLR_BACKENDS=x11`), the only nested backend the [wlroots build](docs/setup/ubuntu.md#wayland-backend) includes.

```bash
./test-nested.sh                       # one output
./test-nested.sh 2                     # two outputs, to check the bar on each screen
CHECK_ONLY=1 ./test-nested.sh          # validate only, do not launch (no X needed)
```

| Argument | Default | Purpose |
|---|---|---|
| `$1` | `1` | Number of nested outputs (`WLR_X11_OUTPUTS`). |

The script needs `.venv/bin/qtile` with the Wayland backend (run `./install.sh` first) and an X display (`DISPLAY`). It unsets `WAYLAND_DISPLAY`, so wlroots never looks for its wayland backend. Super shortcuts may not reach the nested session while the host window manager grabs Super.

### Take a screenshot without a session

`tools/headless-shot.sh` runs the config in a headless Qtile and saves what it draws. It uses a copy of the repo with its own HOME, XDG directories and D-Bus session, so your session, files and `.env` stay out of it. It needs `grim` and `wlr-randr`.

```bash
tools/headless-shot.sh out.png                        # the working tree, one monitor
tools/headless-shot.sh -r main -n 3 out.png           # another git ref, three monitors
tools/headless-shot.sh -t tahoe -m light out.png      # a theme and mode
tools/headless-shot.sh -s "Nightcall/Kavinsky" out.png  # with a song playing
tools/headless-shot.sh -a -c "pamixer --decrease 30; sleep 1" out.png  # a volume change
# Change the primary monitor and reload; also saves out-before.png.
tools/headless-shot.sh -n 2 -E QTILE_PRIMARY_MONITOR=HEADLESS-2 out.png
```

The monitors are named `HEADLESS-1`, `HEADLESS-2` and so on. Widgets that need the network, a sensor or a phone are off; `-e QTILE_WIDGET_CRYPTO=1` turns one on. At the end the script prints the warnings and errors Qtile logged. It cannot show NVIDIA rendering problems, because it draws in software.

### Upgrading from a pip-based install

If your clone's `.venv` was created by an older `install.sh` (pip and
the old requirements files), migrate it once. The session entry does not change, because
it still launches `.venv/bin/qtile`. Do it from a TTY, not from inside the Qtile
session:

1. Install uv and confirm it works: `uv --version`.
2. Log out of the Qtile session and switch to a TTY (for example `Ctrl+Alt+F3`).
3. Update the clone:

   ```bash
   cd ~/.config/qtile
   git switch main && git pull --ff-only
   ```

4. Keep the old environment as a backup and build the new one:

   ```bash
   mv .venv .venv.pip
   ./install.sh --skip-session
   ```

5. Check it: `.venv/bin/qtile --version` should print `0.37.1`, then validate the
   config with `.venv/bin/qtile check -c src/config.py` (it needs no X server)
   and log back in.
   A runtime-only venv has no `mypy`/`stubtest`, so `qtile check` prints
   `Missing dependencies. Skipping type checking.` and does not print
   `Your config can be loaded by Qtile.` That is expected: the config was still
   loaded and validated. Success is exit code 0 (`echo $?`); errors print
   `Errors found in config`. Type checking runs in a `--dev` venv.
6. Once everything is stable, delete the backup: `rm -rf .venv.pip`.

**Rollback:** the backup only works under its original name, because the scripts
inside a venv embed absolute paths: `.venv.pip/bin/qtile` points at
`.venv/bin/python`, i.e. at the new environment. From a TTY, run
`rm -rf .venv && mv .venv.pip .venv`. The repository does not need to be reverted
for the old environment to start.

---

## Configuration

Runtime behavior is controlled through `.env` (loaded by `python-dotenv` at startup). Copy `.env.example` and adjust:

### Monitors

| Variable | Default | Purpose |
|---|---|---|
| `QTILE_SCREEN_SERIAL_ORDER` | _(empty)_ | Comma-separated monitor serials, highest priority for ordering. Use the `serial` that `wlr-randr --json` prints. |
| `QTILE_SCREEN_PORT_ORDER` | _(empty: alphabetical)_ | Port-name fallback order when serials are missing. Use the `name` that `wlr-randr` prints, such as `DP-1` or `HDMI-A-1`. |
| `QTILE_PRIMARY_MONITOR` | _(empty: the leftmost)_ | Monitor that gets the main bar (tray) and the focus at login, by serial or port name. Position does not change: the order variables still place it. A change takes effect on a config reload (`mod + Shift + r`): the main bar moves, the keyboard focus stays where it is. To go back to the leftmost, leave the value empty; deleting the line keeps the old value until Qtile restarts. |
| `QTILE_SCREEN_GROUPS` | _(empty: 1, 2, 3...)_ | Workspace numbers shown at login on the monitors from left to right, such as `2,1`. Unlisted workspaces follow in order; plugging a monitor in later never moves them. |
| `QTILE_INTERNAL_OUTPUTS` | `eDP-1` | Outputs treated as the internal laptop panel. |
| `QTILE_WALLPAPER` | _(empty: the theme's)_ | A picture of your own for every monitor, theme and mode, such as `~/Pictures/beach.png`. See [Wallpapers](#wallpapers). |

### Phone mirroring

| Variable | Default | Purpose |
|---|---|---|
| `QTILE_PHONE_MIRROR_WIRELESS_TARGET` | _(empty)_ | ADB wireless target, e.g. `192.168.1.15:5555`. |
| `QTILE_PHONE_MIRROR_DEVICE` | _(empty)_ | Fixed ADB serial (empty = first device found). |
| `QTILE_PHONE_MIRROR_ADB_PATH` | `/opt/genymobile/adb` | Path to the `adb` binary. |
| `QTILE_PHONE_MIRROR_SCRCPY_PATH` | `/opt/genymobile/scrcpy` | Path to the `scrcpy` binary. |
| `QTILE_PHONE_MIRROR_SCREEN_OFF` | `true` | Start scrcpy with the phone screen off (`-S`). |
| `QTILE_PHONE_MIRROR_QUALITY` | `balanced` | Video preset for a USB device: `low` (1024 px, 4M, 30 fps), `balanced` (1600 px, 8M, 60 fps) or `high` (native size, 16M, 60 fps). |
| `QTILE_PHONE_MIRROR_WIFI_QUALITY` | `low` | Video preset for a Wi-Fi device (`host:port` or an `adb-…._adb-tls-connect._tcp` name), same values as above. It defaults to `low` because heavy scrcpy traffic over Wi-Fi coincided with Wi-Fi link problems and a phone network-stack crash in testing. The code never changes any network setting of this computer. The chosen preset and the reason are logged at each start. |
| `QTILE_PHONE_MIRROR_AUDIO` | `false` | Forward the phone audio to the computer (`--no-audio` when off). |
| `QTILE_PHONE_MIRROR_HWDEC` | `auto` | Hardware video decoding on this computer, passed to scrcpy as `--hwdec=<mode>`: `auto` (the first hardware decoder, software otherwise), `disabled` (always software) or `vaapi`. An invalid value falls back to `auto` and is logged. If scrcpy prints `hardware accelerator failed to decode picture` while the mode is not `disabled` (a lone `Decoding (video) failed`, for example from a corrupt packet on a weak Wi-Fi link, does not count), the widget restarts mirroring once on the same device with `--hwdec=disabled`, keeps software decoding for the rest of the session, logs it and notifies once ("Hardware video decoding failed; using software decoding"). It never restarts a second time, and not when scrcpy already ended for another reason (you closed the window, the phone dropped). Set `disabled` yourself to skip the failed first attempt. |
| `QTILE_PHONE_MIRROR_RESTART_ON_SWITCH` | `true` | Reopen mirroring on the new device after a right-click switch, only if it was running. |
| `QTILE_PHONE_MIRROR_PAIR_TTL` | `180` | Seconds the Wi-Fi pairing QR stays valid (clamped to 120-300). |
| `QTILE_PHONE_MIRROR_SHOW_DEVICE` | `false` | Append the device serial to the bar status text. |
| `QTILE_PHONE_MIRROR_VOLUME_STEP` | `5` | ADB volume key-events sent per scroll tick. |

### Startup

| Variable | Default | Purpose |
|---|---|---|
| `QTILE_AUTOSTART_PATH` | _(empty)_ | Script run once per login (empty = [`autostart.sh`](autostart.sh) from this checkout). |

The script is started in the background; a missing or non-executable script only logs a warning. Its output is written to `$XDG_DATA_HOME/qtile/autostart.log` (default `~/.local/share/qtile/autostart.log`) and truncated each session.

The shipped `autostart.sh` is plain POSIX `sh`. It starts the keyring, the `mako` notification daemon and the tray applets (`pasystray`, `udiskie`, `nm-applet`, `blueman-applet`, `upowertray`). A program that is not installed is logged and skipped. Their icons appear in the bar's `StatusNotifier` tray on the first screen: Wayland has no X11 system tray, so only StatusNotifierItem (AppIndicator) applets show. That is why `udiskie` runs with `--appindicator`. Applets that send an icon name (`pasystray`, `nm-applet`, `udiskie`) get it through `pyxdg` from the theme's MacTahoe icon theme when it is installed, otherwise from `Tela-dark` on a dark bar or `Tela-light` on a light one (installed as in [the Ubuntu guide](docs/setup/ubuntu.md#desktop-theme)); without an icon theme the tray draws a `?`. Applets that send a picture instead get its alpha premultiplied (`src/utils/qtile_patches.py`), so their transparent pixels do not draw white, and on a dark bar a black-only picture (Claude Desktop's logo) is drawn in white.

The battery is the `upowertray` tray applet (battery charge and a power settings dialog). Ubuntu 26.04 does not package it; [Battery tray](docs/setup/ubuntu.md#battery-tray) builds it from source. The critical action (for example hibernating) is UPower's own, set by `CriticalPowerAction` in `/etc/UPower/UPower.conf`.

### Terminal

`mod + Return` and the bar widgets' click actions open `kitty`. The widgets run their tool (`htop`, `glances`, `cointop`, `khal`, `apt`) with `kitty --class virtual-shell`, and a floating rule matches that class, so the popup floats. The terminal is not configurable: under Wayland only the app's own option can set the class the rule needs, and `qterminal` has none.

### Bar widgets

Each monitor's bar shows the workspace on that monitor as its icon, inside an accent pill on the monitor with the focus. Every other workspace is a small chip, in the accent colour when one of its windows asks for attention; click a workspace to show it on that monitor, or scroll over them to step through the workspaces. The icons come from [MacTahoe-icon-theme](https://github.com/vinceliuice/MacTahoe-icon-theme) and live in [`src/assets/icons/`](src/assets/icons), drawn in the theme's colours.

Widgets that depend on hardware, an external tool or a personal preference can be switched off. Every toggle defaults to `true`, so an empty `.env` keeps the full bar.

| Variable | Default | Widget |
|---|---|---|
| `QTILE_WIDGET_UPDATES` | `true` | Pending apt upgrades (`CheckUpdates`, Debian-based distros). |
| `QTILE_WIDGET_CRYPTO` | `true` | BTC/EUR ticker (`CryptoTicker`, needs network access). |
| `QTILE_WIDGET_THERMAL` | `true` | CPU temperature and its icon (`ThermalSensor`, reads the AMD `Tctl` sensor via `lm-sensors`). |
| `QTILE_WIDGET_NVIDIA` | `true` | NVIDIA GPU temperature and its icon (needs `nvidia-smi`; a dash means it gives none). |
| `QTILE_WIDGET_PHONE_MIRROR` | `true` | The [phone mirror widget](#phone-mirror-widget). |
| `QTILE_WIDGET_ISLAND` | `true` | The [island](#island) on the primary monitor's bar. |

Values are case-insensitive: `1`, `true`, `yes`, `on` enable a widget and `0`, `false`, `no`, `off` disable it. An empty value uses the default. Any other value also uses the default and logs `env: QTILE_WIDGET_...=... is not a boolean` to `qtile.log`.

A config reload (`mod + Shift + r`) reads `.env` again, so changing a value applies at once. Deleting a line does not: the old value stays in Qtile's environment until you log out. To turn a widget back on, set it to `true` rather than deleting its line.

Each value has its MacTahoe icon before it, and a disabled widget takes its icon with it. The workspaces, window name, memory, network, clock, current layout and system tray are always shown.

### Island

The bar of the primary monitor has a pill in its centre for what is going on; the window name on its left says where you are. While something plays, the pill has the icon of the app and a small wave. Each new song shows its title and artist for three seconds. It follows every MPRIS player (browsers, Spotify, VLC and others) and shows the one that started last; an app without an icon in the icon theme gets a note. When nothing plays, or the player is paused, it shrinks to a dot. A change of volume or mute takes the pill for two seconds, whether it comes from the keys, the tray or `pavucontrol`; it follows the default output.

A click on the pill or `mod + i` opens a card under it, and another one closes it. The card has the song beside its cover, how far it is, previous, play or pause, next, and two buttons for the desktop theme. One switches between light and dark, when the theme has both. The other, "Theme", unfolds the list of [themes](#themes), your own included, each with a dot of its accent and a tick on the current one; with more than eight, the wheel moves the list. Changing the theme closes the card, and the pill names the new one for two seconds. The card never takes the keyboard, so an open scratchpad stays open. It asks the player for the position once a second while it is open and the song plays, and never while it is closed; a song without a length, such as a live stream, has no progress bar. The cover comes only from a file on this computer, as browsers and most local players give it. The card never downloads one: with a player that gives a web address, or none, it shows the icon of the app.

mako shows the notifications; the island keeps the ones you missed. One that expires untouched adds to a bell with a number in the pill, and the card lists them, newest first, with the app and the title. Each has a cross, and "Clear all" empties the list. It leaves out the ones you dismissed, the ones the app withdrew, low urgency ones and those sent as transient (`notify-send -e`). The text of a notification is never kept, and the list is lost when you log out.

The pill moves with `QTILE_PRIMARY_MONITOR` when you reload the config, and uses the theme's colours.

### Themes

The bar, the window borders, the screens and the wallpaper take their colours from a theme. The repo ships four in [`themes/`](themes):

| Theme | Modes |
|---|---|
| `nord` (default) | light, dark |
| `tahoe` | light, dark |
| `tahoe-purple` | light, dark |
| `classic` | dark |

Qtile reads the choice from `~/.local/state/qtile/theme.json` (`$XDG_STATE_HOME/qtile/theme.json` when that is set) at every start and config reload:

```json
{"theme": "nord", "mode": "dark"}
```

`"mode": null` uses the theme's default mode. With no file, Qtile uses Nord in dark mode; with a theme or mode that does not exist, it uses the default and logs why to `qtile.log`. Without any theme file, the bar falls back to the built-in classic colours.

`tools/theme.py` switches the whole desktop at once:

```bash
.venv/bin/python tools/theme.py list              # * marks the current theme
.venv/bin/python tools/theme.py set tahoe light   # without a mode it keeps the current one
.venv/bin/python tools/theme.py next              # the next one in the list, same mode if it has it
.venv/bin/python tools/theme.py mode toggle       # or: mode light, mode dark
.venv/bin/python tools/theme.py --dry-run set nord   # print what would change
```

A switch saves the choice, writes colour files for kitty (`~/.config/kitty/qtile-theme.conf`), mako (`~/.config/mako/qtile-theme`, there even when `XDG_CONFIG_HOME` is set, because mako includes only `~/` or absolute paths) and rofi (`~/.config/rofi/themes/qtile.rasi`), sets GTK's light or dark preference with `gsettings`, and reloads kitty, mako and Qtile. When the theme's GTK, icon, cursor and Kvantum themes (MacTahoe) are installed it sets those too, and Qtile's pointer uses the cursor theme; the ones that are missing are named and left as they were. Classic changes no GTK or Qt setting.

Terminals keep their own colours unless you ask for the theme's. To use the generated files, add one line to each config, after the first switch has written them:

| App | File | Line |
|---|---|---|
| kitty | `~/.config/kitty/kitty.conf` | `include qtile-theme.conf` (at the end) |
| scratchpad terminal | [`src/assets/scratchpad/kitty.conf`](src/assets/scratchpad/kitty.conf) | uncomment `include ~/.config/kitty/qtile-theme.conf` (at the end) |
| rofi | `~/.config/rofi/config.rasi` | `@theme "qtile"` (at the end) |
| mako | `~/.config/mako/config` | `include=~/.config/mako/qtile-theme` (first line; the shipped config already has it) |

mako does not start when the file its `include` names is missing, so add that line only once the file exists. Qt apps follow the Kvantum theme once Qt uses Kvantum (`QT_QPA_PLATFORMTHEME=qt5ct` with the kvantum style).

#### Adding a theme

A theme is one TOML file: a `name`, a `default_mode` and a `[light]` and/or `[dark]` table with every colour role of [`src/utils/palette.py`](src/utils/palette.py). Two may be left out: `alert`, the red of a high temperature, for which Qtile picks one that reads on your bar, and `floating`, the border of a focused window that floats, which then is the `accent`. Put your own in `themes.local/` (gitignored); one with the same file name as a shipped theme replaces it. `QTILE_THEMES_LOCAL_DIR` moves that directory. A broken file is skipped and named in the log, and a personal theme below the WCAG contrast the shipped ones meet gets a warning there too.

The quickest start is a copy of a shipped theme:

```bash
mkdir -p themes.local
cp themes/nord.toml themes.local/forest.toml
```

Change its `name` and colours, then pick it by its file name:

```bash
.venv/bin/python tools/theme.py set forest dark
```

Each mode can also have:

- A `[<mode>.desktop]` table with the `gtk_theme`, `icon_theme`, `cursor_theme` and `kvantum_theme` to apply with it, by their installed names. Without it, the switch leaves GTK and Qt as they are.
- A `[<mode>.wallpaper]` table, described below.

#### Wallpapers

Each mode of a theme can have a wallpaper, given in a `[<mode>.wallpaper]` table of its file. Nord, Tahoe and Tahoe Purple draw theirs from colours: a gradient from `top` to `bottom` with three soft `glow` colours and two waves. Qtile draws it at each monitor's size and keeps the PNG in `~/.cache/qtile/wallpapers/` (`$XDG_CACHE_HOME/qtile/wallpapers/` when that is set). The first start with a new theme, mode or monitor size takes about 0.4 s per size to draw it; after that the cached file is used. Classic has no wallpaper and paints its solid screen colour.

```toml
[dark.wallpaper]
top = "#23272F"
bottom = "#23272F"
glow = ["#4C7BD9", "#8FB3E8", "#82AC5D"]
```

To use one picture with every theme and mode, set it in `.env` and reload the config (`mod + Shift + r`):

```bash
QTILE_WALLPAPER=~/Pictures/beach.png
```

To go back to the theme's wallpaper, leave the value empty; deleting the line keeps the old value until Qtile restarts.

For a picture in one theme or mode only, give `image` instead of the colours in its table:

```toml
[dark.wallpaper]
image = "~/Pictures/beach.png"
```

For a shipped theme, copy its file to `themes.local/` with the same name and change the table there; your copy replaces the shipped one. The picture fills each monitor, cropped to its shape. A theme switch (`tools/theme.py`) reloads Qtile, which shows the new wallpaper. It can be a PNG, JPEG, WebP or any other format that gdk-pixbuf reads; on Ubuntu, WebP needs the `webp-pixbuf-loader` package. When the image is missing or cannot be read, or a wallpaper cannot be drawn, Qtile logs a warning to `qtile.log` and paints the screen colour. Remove the table to keep the screen colour.

Borders are 2px with 6px gaps. The mod key is `Super` (Windows key).

---

## Keybindings

`mod` = `Super` (Windows key).

<!-- BEGIN GENERATED KEYBINDINGS: tools/generate_keybindings.py -->

### Windows & layouts

| Keys | Action |
|---|---|
| `mod + Tab` | Toggle through layouts |
| `mod + Shift + c` | Kill active window |
| `mod + k` | Move focus down in current stack pane |
| `mod + j` | Move focus up in current stack pane |
| `mod + Shift + k` | Move windows down in current stack |
| `mod + Shift + j` | Move windows up in current stack |
| `mod + h` | Expand window (MonadTall), increase number in master pane (Tile) |
| `mod + l` | Shrink window (MonadTall), decrease number in master pane (Tile) |
| `mod + n` | Normalize window size ratios |
| `mod + m` | Toggle window between minimum and maximum sizes |
| `mod + Shift + f` | Toggle floating |
| `mod + Page_Down` | Focus and raise the next window, floating ones included |
| `mod + Page_Up` | Focus and raise the previous window, floating ones included |
| `mod + Shift + Page_Up` | Bring window to the front |
| `mod + Shift + Page_Down` | Send window to the back |
| `mod + Shift + m` | Toggle fullscreen |
| `mod + Shift + space` | Switch which side main pane occupies (XmonadTall) |
| `mod + space` | Switch window focus to other pane(s) of stack |
| `mod + Ctrl + Return` | Toggle between split and unsplit sides of stack |
| `mod + Ctrl + j` | Move up a section in treetab |
| `mod + Ctrl + k` | Move down a section in treetab |

### Groups (workspaces)

| Keys | Action |
|---|---|
| `mod + 1` | Switch to group 1 |
| `mod + Shift + 1` | Move focused window to group 1 |
| `mod + 2` | Switch to group 2 |
| `mod + Shift + 2` | Move focused window to group 2 |
| `mod + 3` | Switch to group 3 |
| `mod + Shift + 3` | Move focused window to group 3 |
| `mod + 4` | Switch to group 4 |
| `mod + Shift + 4` | Move focused window to group 4 |
| `mod + 5` | Switch to group 5 |
| `mod + Shift + 5` | Move focused window to group 5 |
| `mod + 6` | Switch to group 6 |
| `mod + Shift + 6` | Move focused window to group 6 |
| `mod + 7` | Switch to group 7 |
| `mod + Shift + 7` | Move focused window to group 7 |

### Monitors

| Keys | Action |
|---|---|
| `mod + q` | Keyboard focus to primary monitor |
| `mod + w` | Keyboard focus to left monitor |
| `mod + e` | Keyboard focus to second monitor from the left |
| `mod + r` | Keyboard focus to third monitor from the left |
| `mod + period` | Move focus to next monitor |
| `mod + comma` | Move focus to previous monitor |

### Launchers

| Keys | Action |
|---|---|
| `mod + Return` | Launches My Terminal |
| `mod + Shift + Return` | Rofi Run Launcher |
| `Menu` | Rofi App Launcher |
| `XF86Favorites` | Rofi App Launcher |
| `XF86HomePage` | Rofi App Launcher |
| `mod + Shift + 0xc9` | Rofi App Launcher (Copilot key) |
| `Ctrl + Alt + p` | Bitwarden Passwords |
| `mod + Alt + Return` | Launches Virtual Kitty |
| `XF86Explorer` | Private Brave window |
| `Ctrl + Alt + t` | Open Trash |
| `mod + Alt + r` | Remmina Remote Desktop Client |
| `mod + Alt + p` | Volume Control Utility |
| `mod + Alt + v` | VMware Workstation Player |
| `mod + Alt + w` | ONLYOFFICE Desktop Editors |

### Scratchpad keys

| Keys | Action |
|---|---|
| `mod + º` | Toggle floating dropdown terminal (key below Esc, es layout) |
| `XF86Calculator` | Toggle calculator scratchpad |
| `mod + Ctrl + l` | Grow focused scratchpad (cycle size presets) |
| `mod + Ctrl + h` | Shrink focused scratchpad (cycle size presets) |
| `mod + s` | Scratchpad chord: press a sub-key to toggle a dropdown |
| `mod + s, then n` | Toggle Scratchpad Files |
| `mod + s, then b` | Toggle Scratchpad Private Browser |
| `mod + s, then c` | Toggle Scratchpad Calculator |

### Media, audio & brightness

| Keys | Action |
|---|---|
| `mod + d` | Toggle OpenWhispr dictation |
| `XF86AudioMute` | Toggle Mute |
| `XF86AudioLowerVolume` | Lower Volume |
| `XF86AudioRaiseVolume` | Raise Volume |
| `XF86AudioPlay` | Play/Pause |
| `XF86AudioNext` | Next Track |
| `XF86AudioPrev` | Previous Track |
| `XF86AudioStop` | Stop Playback |
| `XF86MonBrightnessUp` | Increase Brightness |
| `XF86MonBrightnessDown` | Decrease Brightness |

### Phone

| Keys | Action |
|---|---|
| `mod + p` | Toggle phone mirroring |
| `mod + Shift + p` | Pair phone over Wi-Fi |

### Screenshots

| Keys | Action |
|---|---|
| `mod + Shift + s` | Screenshot of a selected region |
| `mod + Alt + f` | Screenshot of every monitor |
| `mod + Alt + s` | Record a selected region, or stop the recording |
| `Ctrl + 1` | Toggle a zoom of the monitor under the mouse (wooz) |

### Session

| Keys | Action |
|---|---|
| `mod + i` | Open or close the island's card (music, theme, notifications) |
| `mod + Shift + r` | Reload Qtile |
| `mod + Shift + q` | Shutdown Qtile |
| `Ctrl + Alt + l` | Lock screen |
| `mod + F1` | Show this keybinding cheat sheet |
| `mod + F12` | Passthrough mode: every key goes to the window (VMware) |
| `mod + F12, then mod + F12` | Leave passthrough mode |

<!-- END GENERATED KEYBINDINGS -->

> The tables above are generated from each binding's `desc` in [`src/modules/keys.py`](src/modules/keys.py) and [`src/modules/groups.py`](src/modules/groups.py). After changing a binding, run `.venv/bin/python tools/generate_keybindings.py`; CI fails while they are out of date.
>
> The `mod + s` sub-keys come from the shipped `scratchpads.toml`, so entries from your `scratchpads.local.toml` are not listed here. `mod + F1` shows the live list, local entries included, in a rofi popup. See [Scratchpads](#scratchpads) to add your own and [Size presets](#size-presets) for the grow/shrink keys.
>
> Likewise, the Launchers table lists the core launchers and the shipped [`launchers.toml`](launchers.toml), not your `launchers.local.toml`. See [App launchers](#app-launchers).

### Floating windows

Floating windows stay above the tiled ones. Among themselves, the last one raised is on top.

| Action | Effect |
|---|---|
| Click a floating window | Focuses it and brings it to the front |
| `mod` + left drag | Moves a floating window |
| `mod` + right drag | Resizes a floating window |
| `mod` + middle click | Brings the window to the front |

`mod + j`/`mod + k` only cycle the tiled windows. `mod + Page_Down` and `mod + Page_Up` cycle every window of the group, floating ones included, and raise the one they focus. `mod + Shift + Page_Up` and `mod + Shift + Page_Down` bring the focused window to the front or send it to the back.

---

## App launchers

App keys such as `mod + Alt + r` (Remmina) are declared in [`launchers.toml`](launchers.toml), one `[[launcher]]` table per app. Keep your changes in [`launchers.local.toml`](#local-launchers), then reload with `mod + Shift + r`.

The core launchers stay in [`src/modules/keys.py`](src/modules/keys.py), so a broken registry never takes them away: the terminal (`mod + Return`), the rofi command runner (`mod + Shift + Return`), the rofi app menu (`Menu`, `XF86Favorites`, `XF86HomePage`) and the Bitwarden passwords menu (`Ctrl + Alt + p`).

```toml
[[launcher]]
name = "remmina"
command = "remmina"
keys = ["mod+alt+r"]
desc = "Remmina Remote Desktop Client"
```

| Field | Default | Notes |
|---|---|---|
| `name` | required | Unique identifier: a letter or digit, then letters, digits, `.`, `_` or `-`. |
| `command` | required | Command line to start the app. It runs without a shell, split like a command line, so pipes and `~` are not expanded. |
| `keys` | required | One or more combos, such as `"mod+alt+e"`, `"ctrl+1"` or `"XF86Explorer"`. Modifiers are `mod` (the config's mod key), `alt`, `ctrl` and `shift`, in any order and any case; the last part is the key, as an X keysym (write `plus` for `+`). |
| `desc` | `Launch <name>` | Text shown in the [Keybindings](#keybindings) tables and the `mod + F1` cheat sheet. |

- An invalid combo, or one whose key is not a known X keysym name (Qtile would reject the whole config for it), is ignored with a warning; the entry keeps its other combos. Key names ignore case, so `mod+S` is the same combo as `mod+s`. An entry with no valid combo, or a missing or wrong `name` or `command` (such as unbalanced quotes), is skipped.
- A combo another binding already uses is skipped with a warning: the keys in `src/modules/keys.py` and `src/modules/groups.py` always win, and so does the `mod + s` scratchpad chord. Between two launchers, the first one wins.
- An unknown field is ignored with a warning. The loader never raises, and an empty registry is valid.

### Local launchers

Put machine-specific launchers in `launchers.local.toml`, next to `launchers.toml`. It is gitignored and optional, and it follows the scratchpad [override rules](#personal-overrides):

```toml
# launchers.local.toml

# Same name as a shipped entry: replaces it completely.
[[launcher]]
name = "onlyoffice"
command = "flatpak run org.onlyoffice.desktopeditors"
keys = ["mod+alt+w"]
desc = "ONLYOFFICE (Flatpak)"

# New name: appended after the shipped entries.
[[launcher]]
name = "obsidian"
command = "obsidian"
keys = ["mod+alt+o"]
desc = "Obsidian notes"

# enabled = false: removes the shipped entry and frees its keys.
[[launcher]]
name = "vmware"
enabled = false
```

`mod + F1` lists your local launchers; the README tables do not.

---

## Scratchpads

Scratchpads are floating dropdown apps (a quake-style terminal, a calculator…) toggled with a key. They are declared in [`scratchpads.toml`](scratchpads.toml), one `[[scratchpad]]` table per app. Edit that file or, better, keep your changes in [`scratchpads.local.toml`](#personal-overrides), then reload with `mod + Shift + r`.

| Name | App | Toggle |
|---|---|---|
| `term` | `kitty` with [`src/assets/scratchpad/kitty.conf`](src/assets/scratchpad/kitty.conf) | `mod + º` |
| `files` | `nautilus` | `mod + s`, `n` |
| `private` | Brave in incognito, with its own profile directory | `mod + s`, `b` |
| `calc` | `gnome-calculator` | `mod + s`, `c` (or `XF86Calculator`) |

### Add a scratchpad

Append a table with at least `name` and `command`. Add `key` to get a `mod + s` sub-key:

```toml
[[scratchpad]]
name = "notes"
command = "gnome-text-editor --new-window"
match_wm_class = "org.gnome.TextEditor"
key = "t"
```

`match_wm_class` is optional. It is the window class Qtile uses to identify the app's window; find it by focusing the app's window and running `qtile cmd-obj -o window -f get_wm_class`. For a native Wayland app this is its `app_id`; an XWayland app keeps its X11 class.

| Field | Default | Notes |
|---|---|---|
| `name` | required | Unique identifier, used by `dropdown_toggle` (see [Toggle from rofi or a script](#toggle-from-rofi-or-a-script)). |
| `command` | required | Command line to start the app. `{repo}` expands to this config's `src/` directory. |
| `key` | _(empty)_ | Sub-key after `mod + s`. Without it the app has no chord entry. Blank, whitespace or `Escape` skips the whole entry. |
| `x`, `y` | `0.25`, `0.15` | Top-left corner, as a fraction of the screen (`0` to `1`). |
| `width`, `height` | `0.5`, `0.6` | Size, as a fraction of the screen (`0 < v <= 1`). |
| `opacity` | `1.0` | Window opacity (`0` to `1`). |
| `on_focus_lost_hide` | `true` | Hide the dropdown when it loses focus. The GPG password prompt does not count, nor does the preview of Rusty Files over its own scratchpad. |
| `warp_pointer` | `true` | Move the pointer to the dropdown when it appears. |
| `match_wm_class` | _(empty)_ | Window class Qtile uses to identify the app's window. |
| `match_title_regex` | _(empty)_ | Regex on the window title, to tell apart windows of one class. Must compile, and needs `match_wm_class` or `profile_dir`. |
| `profile_dir` | _(empty)_ | Separate profile for a Chromium-family browser (`~` is expanded). Qtile appends `--user-data-dir=<dir> --class=qtile-scratchpad-<name>` to `command`, so `command` must contain neither flag, and matches the window by that class; `match_wm_class` is ignored. Under Wayland the browser keeps its usual app ID with any profile, so only `--class` tells the scratchpad window apart from your main browser. |
| `medium_width`, `medium_height`, `small_width`, `small_height` | _(derived)_ | Override the [size presets](#size-presets) (`0 < v <= 1`). An invalid value is ignored with a warning and the entry still loads. |
| `label` | `name` | Name of the entry's [rofi launcher](#toggle-from-rofi-or-a-script). |
| `icon` | `utilities-terminal` | Icon name of the rofi launcher (as in a `.desktop` file's `Icon=`). |
| `desktop_entry` | `true` | Write a rofi launcher for the entry. `false` writes none and removes one written before. |

A wrong type or an out-of-range value skips that entry with a warning in `qtile.log`; an unknown field is ignored with a warning. See [Troubleshooting](#troubleshooting).

### Personal overrides

Put machine-specific changes in `scratchpads.local.toml`, next to `scratchpads.toml`. It is gitignored, optional, and read from the repository location, not from the current directory.

```toml
# scratchpads.local.toml

# Same name as a shipped entry: replaces it completely.
[[scratchpad]]
name = "calc"
command = "gnome-calculator"
match_wm_class = "org.gnome.Calculator"
key = "k"
width = 0.3

# New name: appended after the shipped entries.
[[scratchpad]]
name = "notes"
command = "gnome-text-editor --new-window"
match_wm_class = "org.gnome.TextEditor"
key = "t"

# enabled = false: removes the shipped entry.
[[scratchpad]]
name = "private"
enabled = false
```

- A local entry with the same `name` **replaces** the base entry in full and keeps its position. Nothing is inherited, so repeat every field you still need (including `medium_*` and `small_*`).
- A local entry with a new `name` is appended.
- `enabled = false` (a real boolean) in the local file removes the base entry of that name. In `scratchpads.toml` it has no effect.
- Within one file, a repeated `name` keeps the first and logs a warning.
- A missing local file is silent. A malformed one logs a warning and contributes no entries; the base file still loads.
- If no valid entry remains, a built-in `kitty` `term` is used. The loader never raises.
- Changes apply on config reload (`mod + Shift + r`).

### Size presets

`mod + Ctrl + l` grows and `mod + Ctrl + h` shrinks the **focused** scratchpad through a fixed cycle that wraps around:

| Preset | Size |
|---|---|
| `full` | Whole screen, less 24 px on each side |
| `medium` | Halfway between the default and full (derived), or `medium_*` |
| `default` | The entry's own `x`, `y`, `width`, `height` |
| `small` | About 60% of the default, at least 5% (derived), or `small_*` |

Grow moves toward `full`, shrink toward `small`. Presets stay centered on the default's center and are clamped to the screen. Presets that coincide with an earlier one are dropped. The size is kept per dropdown across hide and show, resets on config reload, and is never written to disk. The keys do nothing when the focused window is not a dropdown.

### Toggle from rofi or a script

Any entry can be toggled from outside Qtile through its IPC interface:

```bash
.venv/bin/qtile cmd-obj -o group scratchpad -f dropdown_toggle -a <name>
```

`./install.sh` also writes one rofi launcher per entry with `desktop_entry = true`, so `rofi -show drun` can toggle every scratchpad by its `label` (for example "Scratchpad Calculator"). Each one is `qtile-scratchpad-<name>.desktop` in `$XDG_DATA_HOME/applications` (default `~/.local/share/applications`) and runs [`src/assets/scratchpad/scratchpad-toggle.sh`](src/assets/scratchpad/scratchpad-toggle.sh) `<name>`, which uses the repository's `.venv/bin/qtile` and falls back to `qtile` on your `PATH`.

Qtile refreshes them on every start and config reload (`mod + Shift + r`), so an edit to either registry file reaches rofi after a reload. It only does this when the config runs from the runtime clone, `$XDG_CONFIG_HOME/qtile` (default `~/.config/qtile`): any other clone, such as a dev clone under `./test-nested.sh`, would point every launcher at itself, so it leaves them alone and logs why at INFO level. To refresh them without Qtile, run:

```bash
.venv/bin/python tools/generate_scratchpad_desktops.py
```

Both rewrite only launchers that changed, remove the ones they wrote for entries that are gone or set `desktop_entry = false` (and the old single `qtile-scratchpad.desktop`), and never touch a file they did not write. A `name` that does not start with a letter or digit, or has characters other than letters, digits, `.`, `_` or `-`, gets no launcher and a warning.

---

## The status bar

Left to right, the bar shows: group box → window name → [island](#island) (primary monitor only) → available updates → BTC/EUR ticker → CPU & GPU temps → memory → network → **phone mirror** → clock → current layout → system tray (primary monitor only). The updates, ticker, temperature and phone mirror widgets can be switched off in `.env`; see [Bar widgets](#bar-widgets).

### Phone mirror widget

A custom widget ([`src/widgets/phone_mirror.py`](src/widgets/phone_mirror.py)) that controls scrcpy from the bar:

| Interaction | Action |
|---|---|
| **Left click** | Start / stop mirroring |
| **Right click** | Reconnect / switch device |
| **Middle click** | Toggle "phone screen off" mode for the next start |
| **Scroll up / down** | Phone volume up / down |

**`mod + p`** toggles mirroring from the keyboard. The bar has one widget per screen, but they all share a single controller ([`src/widgets/phone_mirror_controller.py`](src/widgets/phone_mirror_controller.py)), so only one scrcpy process ever runs. A click that arrives while an action is still in progress is ignored.

**Device selection.** Every adb call that targets a device passes `-s <serial>`, so having several devices attached (for example a phone over USB plus an emulator) works. The device is chosen like this: if `QTILE_PHONE_MIRROR_DEVICE` is set, that serial is used. With exactly one ready device, it is used. With several, a `rofi -dmenu` selector titled "Phone" lists them with physical devices first and emulators (`emulator-*`) last, labelled by model and transport, such as `Pixel_10 (usb)`. Cancelling the selector aborts quietly with a log line. The choice is remembered for the session by the shared controller; if that device disappears, the next action asks again. The periodic status refresh never opens the selector.

**Right click (reconnect / switch device)** forgets the remembered device, stops mirroring if it was running, redoes `adb disconnect` + `adb connect` for `QTILE_PHONE_MIRROR_WIRELESS_TARGET` only when one is set (it never runs a bare `adb disconnect`), and then resolves the device again: the selector appears when several are ready, a single device is used directly, and a notification names the one now selected. If `QTILE_PHONE_MIRROR_DEVICE` is set it wins and the notification says so. If mirroring was running and `QTILE_PHONE_MIRROR_RESTART_ON_SWITCH` is `true` (the default), it reopens on the new device and the notification says so; with `false` it stays stopped. Mirroring that was not running is never started by a switch. Cancelling the selector leaves no device selected and does not restart anything.

**Middle click while mirroring** still flips the screen-off preference, which scrcpy only reads at start, so it applies on the next start. A notification says so and reminds you that `Alt+O` and `Alt+Shift+O` inside the scrcpy window turn the phone screen off and on right now.

Status text: `PHONE:READY` (connected, idle) · `PHONE:MIRROR` (running) · `PHONE:DISC` (no device) · `PHONE:ERR` (adb/scrcpy not found) · `PHONE:PAIR 02:41` (pairing, with the time left) · `PHONE:CONN` (pairing or connecting step: `adb pair` / `adb connect`) If no device can be reached it opens a `zenity` dialog to fix paths and targets on the fly.

Start and failure messages are sent as desktop notifications that name the reason (unauthorized, offline, unreachable, missing binary), and scrcpy's output goes to the dedicated phone mirror log `$XDG_STATE_HOME/qtile/phone_mirror.log` (default `~/.local/state/qtile/phone_mirror.log`, INFO and above, rotated at about 1 MB with 3 backups), not to `qtile.log`. Each mirror start and stop is logged with the time, serial, transport (`usb` or `wifi`), preset and exit code. Warnings and errors are also sent to `qtile.log`. The pairing password is never logged.

**Config reload.** A config reload (`mod + Shift + r`) stops a running mirror on purpose: the widgets are rebuilt, and the last one to go away shuts scrcpy down. Start it again with `mod + p`. Stopping sends SIGTERM and, if scrcpy has not exited after a few seconds, SIGKILL.

**Wireless pairing.** `mod + Shift + p` pairs the phone over Wi-Fi (Android 11 or newer), with no cable:

1. A floating kitty window shows a QR code and the widget reads `PHONE:PAIR mm:ss`.
2. On the phone open **Developer options, Wireless debugging, Pair device with QR code** and scan it.
3. The code polls `adb mdns services` every 2 seconds until the phone advertises its pairing entry under the random name inside the QR. It then runs `adb pair host:port`, finds the phone's `_adb-tls-connect._tcp` entry **on the same host** (its instance name is the device's own, not ours) and runs `adb connect`. A notification reports the result.
4. Press `mod + Shift + p` again, or close the QR window, to cancel.

Each attempt has a fresh random name and password (Python's `secrets`) and expires after `QTILE_PHONE_MIRROR_PAIR_TTL` seconds (default 180); an expired password is never used. The password is never logged, never put in a notification or a file, and reaches `adb pair` through stdin, so it does not show up in `ps`. The QR PNG is a private (`0600`) file under `$XDG_RUNTIME_DIR/qtile/`, deleted when pairing ends, is cancelled or expires, when qtile shuts down or reloads the config during a pairing, and at startup if a crash left one behind (the phone does not enforce the expiry itself). A non-numeric or non-finite `QTILE_PHONE_MIRROR_PAIR_TTL` falls back to the default.

The QR is rendered with [`segno`](https://pypi.org/project/segno/), a regular runtime dependency installed by `uv sync --locked`, and shown with `kitty`.

**Manual fallback.** If segno or kitty is missing, `adb mdns` is unavailable, or the phone is not found before the code expires, a notification explains the likely causes and a `zenity` form asks for the pairing address (`host:port`) and the 6-digit code shown by **Pair device with pairing code** on the phone. It then runs `adb pair` and `adb connect` the same way. Cancelling the form runs nothing. The usual causes of a failed discovery are: the phone and the computer are on different networks, the router isolates Wi-Fi clients (AP isolation), a firewall blocks mDNS (multicast DNS), or a VPN is active. The code only reports this and never changes network settings. `adb tcpip` is never run by any pairing or reconnect flow.

**Remembered phone.** After a successful pairing, or a wireless connect whose phone advertises an mDNS entry, the widget remembers the phone in `$XDG_STATE_HOME/qtile/phone_mirror.json` (default `~/.local/state/qtile/phone_mirror.json`). The file is written atomically (a `.part` file, then a rename) with mode `0600`. It is keyed by the mDNS instance name (for example `adb-56201FDCR0077W-I7p3gg`), not by the port, because the connect port changes over time. It also stores the serial embedded in that name, the last `host:port` and the pairing time. The pairing password is never stored. A corrupt file is ignored and the widget starts with no remembered phone. Delete the file to forget the phone.

**Automatic reconnect.** The widget never starts a retry loop just because a remembered phone is absent (for example at login, when the phone is simply elsewhere). At startup it makes one silent attempt (no notification) to reach the remembered phone and then waits. The retry loop only starts for a remembered phone that was connected and ready in this session and then dropped (neither listed by `host:port`, by its serial over USB, nor by its mDNS name). It retries with a growing delay: 8, 16, 32, 64, 128 and 300 seconds, at most 6 attempts per drop, with nothing in between (no busy loop). Each attempt looks up the phone's current endpoint with `adb mdns services` (the `_adb-tls-connect._tcp` entry with the same instance name), falls back to the last known `host:port`, and runs `adb connect`. `adb connect` saying "connected" does not count as success: the attempt budget is only refilled, and "Reconnected to the phone." only shown, when the device is listed as ready, so a phone that stays offline or unauthorized runs out of attempts. After the sixth attempt the widget waits one more grace period (10 seconds) so the next probe can see the phone; if it shows up ready, you only get "Reconnected to the phone.". Otherwise a normal (not critical) notification says so and the widget waits for you: `mod + p` or a right click try the remembered phone right away and start counting again, as does any other user action. It never reconnects while mirroring, while a pairing is waiting, or when `QTILE_PHONE_MIRROR_WIRELESS_TARGET` is set (that target is connected as before). The timer lives on the qtile event loop, only one runs at a time, and it is cancelled on shutdown and on config reload.

**States.** `PHONE:PAIR mm:ss` (waiting for the phone to scan the QR) goes to `PHONE:CONN` (the `adb pair` and `adb connect` steps, also used by right click, by `mod + p` with a wireless target and by every automatic reconnect attempt), then to `PHONE:READY` (a device is usable), then to `PHONE:MIRROR` (scrcpy is running). `PHONE:DISC` means no usable device and `PHONE:ERR` means `adb` or `scrcpy` is missing. A failure at any step goes back to `PHONE:DISC` with a notification that names the reason. Transitions are validated: for example `PHONE:DISC` can never jump straight to `PHONE:MIRROR`, and pairing is refused while mirroring (stop it first).

**Preset over Wi-Fi.** A device that is a `host:port` or an `adb-...._adb-tls-connect._tcp` name uses `QTILE_PHONE_MIRROR_WIFI_QUALITY` (default `low`: 1024 px, 4M, 30 fps); a USB device keeps `QTILE_PHONE_MIRROR_QUALITY`. An unknown Wi-Fi value falls back to `low`. The log says which preset was chosen and why. This is a precaution: during testing, heavy scrcpy traffic over Wi-Fi coincided with a failed Wi-Fi link negotiation between the computer and the phone and a crash of the phone's network stack. The code does not touch any network setting of this computer; if you want to investigate the link itself, that is your call to make outside this config.

**Log.** `$XDG_STATE_HOME/qtile/phone_mirror.log` (default `~/.local/state/qtile/phone_mirror.log`) is a rotating file (about 1 MB, 3 backups) that only this feature writes, at INFO and above, whatever level qtile runs at (qtile normally starts without `-l`, so INFO lines never reach `qtile.log`). It records each mirror start and stop with the time, serial, transport (`usb` or `wifi`), preset and exit code, every scrcpy output line, the reconnect attempts and the state changes. Warnings and errors are also forwarded to `qtile.log`. Pairing passwords are never written to either file.

**Host network safety.** Every process the phone mirror code starts goes through one allowlisted runner ([`src/widgets/phone_mirror_runner.py`](src/widgets/phone_mirror_runner.py)): only `adb`, `scrcpy`, `zenity` (the setup and pairing forms), `rofi` (the device selector) and `kitty` (the pairing QR window) may run, the last three with only the exact flags the code builds (`kitty` runs one argv template that shows `$XDG_RUNTIME_DIR/qtile/pair-qr.png`, nothing else), and `adb` is limited to `devices`, `connect`, `disconnect`, `pair`, `mdns`, `shell input keyevent`, `tcpip` and `version`. It never touches NetworkManager, firewall rules, routes, DNS or any system service. Tests enforce this.

#### Known issues

**The phone freezes for a few seconds, repeatedly, while mirroring over Wi-Fi.** After a while the computer can also lose its internet connection until its Wi-Fi is reconnected.

- **Symptom:** you mirror over Wi-Fi and use the phone actively from the computer (clicks, typing, scrolling). The phone freezes for a few seconds, again and again. Rebooting the phone does not help; reconnecting the computer's Wi-Fi does.
- **Cause, as diagnosed on one machine:** heavy two-way traffic makes the phone (seen with a Pixel 10) start TDLS, a direct Wi-Fi link between the phone and the computer. The computer's Wi-Fi driver (MediaTek MT7921, `mt7921e`) fails to install the link key (`TDLS: Failed to set TPK to the driver`), and the negotiation keeps retrying. Other phones and Wi-Fi chips may behave differently.
- **Diagnose:** while using the mirror, run `journalctl -f -u wpa_supplicant | rg TDLS` (or `grep TDLS`). Repeated `TDLS` failures while the freezes happen point to this issue.
- **Workarounds, applied by you and never by this config:**
  - Use USB for long sessions. This avoids the problem entirely.
  - Disable TDLS until the next reboot with `sudo wpa_cli -i wlo1 set tdls_disabled 1`, and revert it with `sudo wpa_cli -i wlo1 set tdls_disabled 0`. Replace `wlo1` with the name of your Wi-Fi interface.

  The second workaround changes the network behaviour of your computer. Whether to do it is your choice: this config never runs it, never changes a network setting and only documents it.

**Mirroring stops with `hardware accelerator failed to decode picture` followed by `Decoding (video) failed`.** This happens when a VA-API driver is installed but cannot decode the stream (seen with the NVIDIA VA-API/NVDEC driver and scrcpy 5.0.1, whose default `--hwdec=auto` picks VA-API). The failing scrcpy can ignore SIGTERM; the widget kills it after a 3-second grace period.

- **Automatic:** the widget restarts mirroring once with `--hwdec=disabled`, remembers that for the session, logs it and shows one notification. It never loops.
- **Permanent:** set `QTILE_PHONE_MIRROR_HWDEC=disabled` in `.env` so scrcpy never tries the hardware decoder.

**`Failed to initialise VAAPI connection` in the scrcpy output.** Harmless. It appears on machines without a VA-API video driver, and scrcpy falls back to software decoding.

---

## External tools

The config spawns external programs for keybindings, the bar, and widget click actions. [`packages/apt.txt`](packages/apt.txt) is the single list of the system packages, grouped by what uses them. Install it with:

```bash
./install.sh --system-packages
```

On another distro, install the equivalent packages with your package manager.

**Phone mirroring:** [`adb`](https://developer.android.com/tools/adb) and [`scrcpy`](https://github.com/Genymobile/scrcpy) (the config expects them under `/opt/genymobile/`; override via `.env`), and `zenity` (in `packages/apt.txt`) for its forms. See [Phone mirror tools](docs/setup/ubuntu.md#phone-mirror-tools).

Other optional integrations referenced in keybindings: `nautilus`, `pavucontrol`, `psensor`, `cointop`, `gnome-calendar`, `brave-browser`, `onlyoffice-desktopeditors`, `vmware` and `remmina`. None are required — unbound tools simply do nothing when their key is pressed.

---

## Full desktop setup

The sections above cover Qtile itself. To reproduce the rest of the desktop (audio, screens, notifications, themes and display manager), follow the guide for your distro. For the shell and the terminal (zsh, Powerlevel10k, kitty) on any distro, see [docs/setup/shell.md](docs/setup/shell.md). To bind laptop keys that Qtile does not see under their printed name (such as the Copilot key or an `Fn` key), see [docs/setup/laptop-keys.md](docs/setup/laptop-keys.md). To move a machine that still runs this config on X11, with or without an X11 session kept as a fallback, see [docs/setup/x11-to-wayland.md](docs/setup/x11-to-wayland.md).

| Distro | Guide | Status |
|--------|-------|--------|
| Ubuntu 26.04 | [docs/setup/ubuntu.md](docs/setup/ubuntu.md) | Current |
| Kali Linux | [docs/setup/kali.md](docs/setup/kali.md) | Legacy (2022), X11 only, may be outdated |

---

## Troubleshooting

Start with the logs, then validate the config.

| Log | Path | Notes |
|---|---|---|
| Qtile | `~/.local/share/qtile/qtile.log` | `$XDG_DATA_HOME/qtile/qtile.log`. Scratchpad messages are prefixed `scratchpad registry:` (loading) and `scratchpad size:` (size keys); launcher messages `launcher registry:`. |
| Autostart | `~/.local/share/qtile/autostart.log` | Output of the autostart script; truncated each session. |

Validate the config without an X server: `.venv/bin/qtile check -c src/config.py` (what to expect is explained in [Upgrading from a pip-based install](#upgrading-from-a-pip-based-install), step 5).

| Symptom | Look for in `qtile.log` | Fix |
|---|---|---|
| `mod + s` chord does nothing | `scratchpad registry: chord leader mod4+s is already bound` | Another binding uses `mod + s`: free it in [`src/modules/keys.py`](src/modules/keys.py). The chord is also absent when no entry has a `key`. |
| `mod + º` or `XF86Calculator` does nothing | `scratchpad registry: mod4+masculine toggles entry 'term', which is not in the registry; binding skipped` (or `XF86Calculator ... 'calc'`) | These two keys toggle `term` and `calc` by name. If your local file disables or renames the entry, the key is not bound. Keep the name, or toggle the new one with the `mod + s` chord. |
| A scratchpad is missing or not loading | `scratchpad registry: entry ... missing required field`, `... expected a ..., got`, `... out of range`, `... skipping` | The entry was skipped. Fix the field the message names (see the [field table](#add-a-scratchpad)). Unknown fields only warn. |
| An entry from the local file does not apply | `scratchpad registry: duplicate entry name=... in ..., keeping first occurrence`, or `... has invalid TOML` | Remove the repeated `name`, or fix the TOML syntax. A file with invalid TOML contributes no entries. |
| The app has no `mod + s` sub-key | `scratchpad registry: dropping chord key ... (reserved or already used by another entry)` | Pick a different `key`. The scratchpad still exists and can be [toggled from a script](#toggle-from-rofi-or-a-script). |
| Only a plain terminal scratchpad exists | `scratchpad registry: no valid entries found, falling back to the built-in terminal` | Every entry failed validation. Read the warnings above that line. |
| `mod + Ctrl + l` / `mod + Ctrl + h` do nothing | Nothing at the default log level | The focused window must be a scratchpad. Focus one first. Start Qtile with `-l DEBUG` to see `scratchpad size: focused window is not a dropdown`. |
| A bar widget stays on after you set its `QTILE_WIDGET_*` toggle | `env: QTILE_WIDGET_...=... is not a boolean` | The value was not recognised, so the widget kept its default (`true`). Use one of the values listed in [Bar widgets](#bar-widgets). No warning means the new `.env` has not been loaded yet: reload with `mod + Shift + r`. |
| A launcher key does nothing | `launcher registry: ... is already bound; combo skipped`, `... is not a known key name`, `... invalid combo`, `... missing required field`, `... skipping` | Another binding uses the combo, or the entry was skipped. Pick a free combo or fix the field the message names (see [App launchers](#app-launchers)). |
| Autostart apps did not start | `startup: autostart: script not found` or `script not executable` | Run `chmod +x autostart.sh`, or check `QTILE_AUTOSTART_PATH`. If the script ran, read `autostart.log`. |
| `Can't grab <Key (['mod4'], masculine)> (unknown keysym: ba)` at startup | The line itself | Harmless. The Spanish layout is applied after Qtile starts; when the keymap changes, Qtile re-grabs every key, so `mod + º` works. |

---

## Development

Dependencies are declared in **`pyproject.toml`** (the single source of truth)
and locked to exact versions in **`uv.lock`**, which is generated: never edit it
by hand and always commit it together with the `pyproject.toml` change that
caused it. The dev tools (`ruff`, `mypy`, `pytest`, `pytest-asyncio`,
`pre-commit`) live in the `dev` dependency group.

```bash
uv sync --locked                 # runtime + dev tools, exactly as locked
                                 # (plain `uv sync` installs the dev group too)

# The checks CI runs
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src tools
uv run --locked pytest

# Apply the formatter
uv run --locked ruff format .

# Git hooks: install once per clone (ruff and the lock check on commit, mypy on push)
uv run --locked pre-commit install
uv run --locked pre-commit run --all-files                        # on demand
uv run --locked pre-commit run --all-files --hook-stage pre-push
```

> `--locked` makes uv fail instead of silently re-locking when `uv.lock` is out
> of date with `pyproject.toml`.
>
> The hooks are local and run `uv run --locked ...`, so ruff and mypy come from
> `uv.lock` exactly as in CI. A few things to know:
>
> - The hooks call `uv`, so it must be on the `PATH` of whatever runs `git` (a
>   GUI client or an IDE often has a shorter `PATH` than your shell).
> - `./install.sh` without `--dev` removes the dev tools from `.venv`, `pre-commit`
>   included, so the installed git hooks then fail. Run `./install.sh --dev` and
>   `uv run --locked pre-commit install` again to restore them.
> - The `uv lock --check` hook needs network access or a warm uv cache, because
>   it resolves the dependencies to prove the lock is current.

### Upgrading dependencies

Upgrades are manual and one package at a time, so each bump can be checked on its
own:

```bash
uv lock --upgrade-package <pkg>   # bump one package inside its allowed range
uv sync --locked                  # apply the new lock to .venv
uv lock --check                   # verify uv.lock still matches pyproject.toml
```

Run the checks above before committing the new `uv.lock`. Dependabot also
proposes upgrades, see [Continuous integration](#continuous-integration).

Qtile itself is pinned exactly (`qtile==X.Y.Z`), because the config and the tests
rely on libqtile internals. To upgrade it, change the pin in `pyproject.toml`,
`project.version` (it mirrors the pin) and the version in the README banner
together, then run `uv lock --upgrade-package qtile` and `uv sync --locked`. The
contract tests fail if the pin, `project.version`, the README banner and
`uv.lock` disagree.

### Continuous integration

`.github/workflows/ci.yml` runs on every pull request to `main` and on every
push to `main`. It is a single job named `checks` on `ubuntu-26.04` with the
distro Python 3.14 (no download) and uv 0.13.5, and it runs the commands above
in this order: `uv lock --check`, `uv sync --locked`, `ruff check .`,
`ruff format --check .`, `mypy src tools` and `pytest -rs`. Then
`tools/check_junit.py` reads pytest's JUnit report and fails when any test is
skipped, xfailed or xpassed, or when the number of passed tests is not exactly
`EXPECTED_TESTS`, so a deleted or silently skipped test cannot go unnoticed even
though pytest exits 0.

- **`EXPECTED_TESTS`** (in `ci.yml`) is the exact number of tests that must
  pass, not a floor. The commit that adds or removes tests sets it to the new
  count in the same commit (the gate prints the number to use); a difference in
  either direction fails CI, and removing tests needs a commit message saying
  which ones. `xfail_strict` is on in `pyproject.toml`, so an unexpected pass
  fails instead of passing unnoticed.
- **Actions are pinned** to commit SHAs with a `# vX.Y.Z` comment. Dependabot
  updates both together.
- **uv in CI** is pinned in the `setup-uv` step (`version: "0.13.5"`). Dependabot
  does not touch it: bump it by hand when you upgrade the local uv.
- **Dependabot** (`.github/dependabot.yml`) opens weekly grouped pull requests for
  `uv.lock` (minor and patch together, majors alone) and for the actions, after
  a cooldown. `qtile` is ignored: bump it as described above.

#### Branch protection

The owner enables this by hand, once, **after this workflow is merged and the
`checks` job has run on `main`** (GitHub only lets you require a check it has
already seen). Nothing in the repository applies it.

The target protection of `main` keeps the pull request flow ready for outside
contributors and adds CI on top of it:

- the `checks` check is required (from the GitHub Actions app, id 15368) and the
  branch must be up to date before merging (`strict`);
- a pull request needs 1 approving review, from a code owner, and the last push
  must be approved by someone other than its author;
- `enforce_admins` stays off, so the owner, who cannot approve their own pull
  requests, merges them with *Merge without waiting for requirements to be met
  (bypass rules)*.

> **This is a full replacement, not a patch.** `PUT .../protection` overwrites
> every rule of `main`. The payload below restates the review rules `main`
> already has, so running it only adds the required check. Anything set to its
> default (force pushes, deletions, linear history, signatures, conversation
> resolution) is reset to off; check the current rule first if you changed any.

```bash
gh api --method PUT repos/vaayroon/qtile/branches/main/protection --input - <<'EOF'
{
  "required_status_checks": {
    "strict": true,
    "contexts": [],
    "checks": [{"context": "checks", "app_id": 15368}]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "require_code_owner_reviews": true,
    "require_last_push_approval": true,
    "dismiss_stale_reviews": false
  },
  "restrictions": null
}
EOF
```

`contexts` stays empty because the API schema requires the key; the check itself
goes in `checks`. Confirm the app id before running it
(`gh api /apps/github-actions --jq .id`) and read the result back afterwards:

```bash
gh api repos/vaayroon/qtile/branches/main/protection
```

From the UI, the equivalent is Settings > Branches > the `main` rule: keep
*Require a pull request before merging* and its review options as they are, tick
*Require status checks to pass before merging* and *Require branches to be up to
date before merging*, add `checks`, and leave *Do not allow bypassing the above
settings* unticked.

The bypass is a deliberate trade-off: it lets the owner merge alone and push a
hotfix straight to `main`, but it also skips the `checks` gate, so wait for CI to
go green before using it. If more people get write access, tick *Do not allow
bypassing* (`enforce_admins: true`) so the rules bind everyone.

Renaming the `checks` job in `ci.yml` leaves every pull request waiting for a
check that never reports, which is why a test pins the name.

#### Recommended repository settings

Also manual, also optional, and not applied by anything in the repository:

- **Settings > Actions > General > Workflow permissions**: set the default to
  *Read repository contents and packages permissions*. `ci.yml` already asks for
  `contents: read`, this makes it the default for any future workflow.
- **Settings > Actions > General**: tick *Require actions to be pinned to a
  full-length commit SHA*. Every action here already is, and Dependabot keeps the
  pins fresh.
- **Settings > Advanced Security** (*Code security* in older UIs): enable *Dependabot alerts* (and, if you want,
  security updates). The version updates in `.github/dependabot.yml` work without
  them; alerts are what flag a vulnerable pinned dependency.

---

## Project structure

```
src/
├── config.py        # Qtile entry point — assembles everything
├── settings.py      # Mod key, terminal, palette, fonts, layout theme
├── modules/         # groups · hooks · keys · layouts · mouse · screens · widgets
├── widgets/         # Custom widgets (PhoneMirrorWidget, Workspaces, Island)
├── assets/          # scratchpad/ — kitty.conf and the rofi/script toggle script
└── utils/           # cheatsheet · desktop_entries · launchers · network · palette (colours by role) · themes (theme files, saved choice) · scratchpads · scratchpad_size · startup · system · toml_registry helpers
scratchpads.toml     # Scratchpad registry (personal overrides go in scratchpads.local.toml, gitignored)
launchers.toml       # App launcher registry (personal launchers go in launchers.local.toml, gitignored)
themes/              # Theme files: classic (default), tahoe, tahoe-purple, nord (personal themes go in themes.local/, gitignored)
.github/             # CI workflow (workflows/ci.yml) and Dependabot config
tools/               # build_wayland_ffi.py (Qtile Wayland backend, run by install.sh) · check_junit.py (CI gate on test count and skips) · generate_keybindings.py (README keybinding tables) · generate_scratchpad_desktops.py (rofi launchers) · headless-shot.sh (screenshot of the config in an isolated Qtile)
.pre-commit-config.yaml  # Local hooks (ruff, uv lock --check, mypy)
pyproject.toml       # Project metadata + dependency declarations (source of truth)
uv.lock              # Generated uv lock file (exact versions of every package)
.python-version      # Python minor version uv uses (3.14)
.env.example         # Template for runtime configuration
install.sh           # Bootstrap script (apt packages, uv sync, Wayland backend, .env, Wayland session, rofi launchers)
autostart.sh         # Keyring and tray applets, run once per login (POSIX sh)
screenshot.sh        # Screenshot keys: grim + slurp, copied, and opened in satty when installed (POSIX sh)
record.sh            # Screen recording key: slurp + wf-recorder, no sound (POSIX sh)
passwords.sh         # Passwords key: pick an rbw profile, then rofi-rbw (POSIX sh)
packages/apt.txt     # System packages for Ubuntu 26.04 (install.sh --system-packages)
test-nested.sh       # Validate the config and run it as a nested Wayland compositor
docs/setup/          # Per-distro desktop guides, plus shell.md (zsh, Powerlevel10k, kitty)
.screenshots/        # README assets
```

---

## License

Personal configuration — use it, fork it, adapt it freely.
