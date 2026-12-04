# Laptop special keys

Some laptop keys never reach Qtile under their printed name. This guide shows
how to find out what a key sends and how to bind it. The examples come from a
Lenovo Ideapad, but the steps work on any distro with systemd.

## Find out what the key sends

Check two levels, the compositor first. `wev` (`sudo apt install wev`) opens a
window and prints every key it receives, the way Qtile receives it:

```bash
wev -f wl_keyboard:key
```

Press the key with the `wev` window focused. If `wev` prints a `key` event with
a keysym, Qtile sees the key and can bind it. If `wev` prints nothing, check
the kernel level (on Ubuntu, `sudo apt install libinput-tools` first):

```bash
sudo libinput debug-events --show-keycodes
```

| `libinput` | `wev` | Meaning | Fix |
|---|---|---|---|
| nothing | nothing | The firmware handles the key itself | None |
| `KEY_XXX (N)` | nothing, or no keysym | The kernel sends the key, but the keymap gives it no keysym | [Remap it with hwdb](#remap-a-key-qtile-cannot-see) |
| `KEY_XXX (N)` | a keysym | Qtile sees the key | [Bind it in Qtile](#bind-a-key-qtile-can-see) |

The keymap numbers keys as kernel code + 8 (`N + 8`). Under X11 a kernel code
above 247 is lost, because X11 keycodes stop at 255. XWayland apps still have
that limit, so a remapped low code is the safe choice for every app.

## Bind a key Qtile can see

Use the keysym `wev` prints, as in any other `Key`. If Qtile's keysym table
does not know the name, reloading fails with `Unknown keysym` and **every**
binding stops working. In that case, pass the keycode (kernel code + 8) as an
integer instead.

### The Copilot key

The Copilot key has no code of its own. The firmware sends **Super + Shift +
F23**. The keymap gives F23 keycode 201 (kernel code 193 + 8), whose Shift
level is `XF86Assistant`, so key viewers show `Super + XF86Assistant` and hide
the Shift.

Qtile has no `XF86Assistant` keysym, and Shift is really held, so the binding
needs both modifiers and the raw keycode:

```python
Key([mod, "shift"], 201, lazy.spawn("rofi -show drun"), desc="Rofi App Launcher (Copilot key)"),
```

[`src/modules/keys.py`](../../src/modules/keys.py) ships this binding.

## Remap a key Qtile cannot see

Tell the kernel to send a key with a low code instead, using a udev hwdb rule.

1. Get the key's scancode and the input device's name. Run `sudo evtest`, pick
   the device, and press the key:

   ```text
   Event: ... type 4 (EV_MSC), code 4 (MSC_SCAN), value 101
   Event: ... type 1 (EV_KEY), code 364 (KEY_FAVORITES), value 1
   ```

   The `MSC_SCAN` value (`101` here) is the scancode. Special keys often come
   from a separate device, such as `Ideapad extra buttons`, not from the main
   keyboard. `grep -B5 "eventN " /proc/bus/input/devices` prints the name of
   `/dev/input/eventN`.

2. Pick a kernel key whose keysym you want. Keymap keycode = kernel code + 8.
   `/usr/share/X11/xkb/keycodes/evdev` names each keycode and its kernel key,
   and `/usr/share/X11/xkb/symbols/inet` gives the keysyms of the special
   keys. For example, `XF86Favorites` is keycode 164 (`<I164>`), which is
   kernel code 156, `KEY_BOOKMARKS`:

   ```bash
   grep -w '<I164>' /usr/share/X11/xkb/keycodes/evdev /usr/share/X11/xkb/symbols/inet
   ```

3. Write the rule. The second line must start with a space, and the key name is
   the lowercase kernel name without `KEY_`:

   ```bash
   sudo tee /etc/udev/hwdb.d/90-ideapad-favorites.hwdb <<'EOF'
   evdev:name:Ideapad extra buttons:*
    KEYBOARD_KEY_101=bookmarks
   EOF
   ```

   The rule matches the device by name, so it keeps working if the `eventN`
   number changes after a reboot.

4. Apply it:

   ```bash
   sudo systemd-hwdb update
   sudo udevadm trigger --sysname-match="event*"
   ```

5. Press the key in `wev -f wl_keyboard:key`. It now prints keycode 164 with
   the keysym `XF86Favorites`. If it does not, reboot and try again.

This config already binds `XF86Favorites` to the rofi app menu, so on that
Ideapad `Fn + F9` opens rofi with no Qtile change.
