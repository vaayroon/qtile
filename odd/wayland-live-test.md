# Qtile Wayland live test

Branch `feat/wayland-migration`. Run it on the test PC, in the runtime clone
`~/.config/qtile`.

## 1. Clean up the X11 setup (from an Ubuntu GNOME session)

```bash
cp ~/.config/qtile/.env ~/qtile-env.x11.bak
sudo rm /usr/share/xsessions/qtile-venv.desktop
sudo apt remove cbatticon flameshot i3lock
```

Keep `xserver-xorg` and `x11-xserver-utils`: `xorg` depends on them, and the
nested test runs from an X11 session.

## 2. Install the Wayland branch

```bash
cd ~/.config/qtile && git fetch origin && git switch feat/wayland-migration
sudo apt-get install $(sed 's/#.*//' packages/apt.txt)
ls /usr/local/include/wlroots-0.20/wlr/config.h && ldconfig -p | grep libwlroots-0.20
./install.sh --force
.venv/bin/python -c "from libqtile.backend.wayland._ffi import lib; print('ffi OK')"
```

- If wlroots is missing, build it with the "Wayland backend" section of
  `docs/setup/ubuntu.md`.
- `install.sh --force` prints `Warning: Wayland backend not built` once,
  right after `Compiling Qtile's Wayland backend`: that is libqtile noticing
  the backend before it is compiled. The last command must print `ffi OK`.
- In `.env`, remove `QTILE_PRIMARY_MONITOR` and `QTILE_TERMINAL`.

## 3. Nested test (optional, from an X11 session)

```bash
./test-nested.sh 2
```

One bar per window and the config loads. Super shortcuts may not reach it.

## 4. First Wayland login

1. Log out, open the gear menu in GDM, pick **Qtile (venv)**.
2. Run `wlr-randr --json`, put the serials in `QTILE_SCREEN_SERIAL_ORDER` in
   `.env`, then reload with `mod + Shift + r`.

## 5. Checks

- [ ] One bar per monitor, in the right order. Laptop: closing and opening
      the lid rearranges the screens.
- [ ] Spanish keyboard: `ñ` types, `mod + º` opens the terminal scratchpad.
- [ ] Scratchpads open and close.
- [ ] Bar clicks open their kitty floating window: updates, crypto, memory,
      net, calendar. CPU/GPU opens psensor.
- [ ] Tray: volume, network, udiskie, bluetooth. Laptop: battery widget.
- [ ] Volume, brightness and media keys; `notify-send hola` shows a pop-up.
- [ ] `Ctrl + Alt + l` locks with swaylock; the password unlocks.
- [ ] `mod + Shift + s` captures a region, `mod + Alt + f` the full screen,
      into `~/Pictures/Screenshots` (or satty).
- [ ] The Copilot key opens rofi (raw keycode 201: the riskiest binding on
      Wayland).
- [ ] An X11-only app opens through Xwayland.
- [ ] Screen sharing in a rusty-teams call offers the monitors. If not:

  ```bash
  systemctl --user status 'xdg-desktop-portal*'
  systemctl --user show-environment | grep -E 'WAYLAND_DISPLAY|XDG_CURRENT_DESKTOP'
  ```

## If something fails

- Logs: `~/.local/share/qtile/qtile.log` and `autostart.log` next to it.
- Back to X11: log into Ubuntu GNOME (or a TTY), then
  `git switch main && ./install.sh --force`, and reinstall
  `cbatticon flameshot i3lock`. `main` writes the X session entry again.
