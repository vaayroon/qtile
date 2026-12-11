# Feature: Wayland tray fixes, crash guard and upowertray

Objective: bring the hotfixes tested live on the home PC (`~/.config/qtile`, uncommitted) into the repo, and replace the bar's Battery widget with upowertray. Branch `fix/wayland-tray-and-crash` from `main` (7ac72e6). The runtime clone stays as is until the PR is merged.
Delivery: ask-on-risk, work-unit commits (gitmoji + conventional, GPG-signed, no AI attribution). Runner: `.venv/bin/pytest` (test-first), ruff, mypy, `qtile check`; `EXPECTED_TESTS` in `.github/workflows/ci.yml` (baseline 1840) changes in the commit that adds or removes tests.

## Specs

- S1 Tray icon theme: zapfast showed a white square and the udiskie applet was invisible. Decided: dark desktop (Orchis-Dark, Tela-dark, `color-scheme prefer-dark`, KvAdaptaDark) and `TRAY_ICON_THEME = "Tela-dark"` (light panel icons for the black bar; has udiskie's `drive-removable-media-usb-panel`, which `gnome` lacks).
- S2 Tray pixmaps: Qtile 0.37.1 `StatusNotifierItem._reorder_bytes` only swaps ARGB bytes; Cairo ARGB32 is premultiplied, so a transparent pixel sent as white draws white. Premultiply the alpha (runtime hotfix `_premultiply_tray_pixmaps`).
- S3 Crash: Qtile segfaults in `qw_xdg_view_place` after closing upowertray's settings dialog and toggling a scratchpad. Cause: `new_wid()` reuses ids (max + 1) and `Internal.kill` deletes `windows_map[self.wid]` on every call, so a second kill of an internal window (tray menu) drops the entry of the window that reused its id; that window stays in the layouts and the next relayout places the dead view. Runtime hotfix `_guard_internal_kill` restores the entry when another window owns the id.
- S4 Battery: "me gustaria quitar el widget de la bateria y usar upower tray." Remove the bar's Battery widget and start upowertray (BenGWeeks/upowertray, v1.1.8, Qt6 SNI tray, MIT) from autostart. Not packaged for Ubuntu 26.04 (its PPA has noble, questing, devel only): document building it from source at tag v1.1.8 (855f6ef4ad0780ee35f2f97cc9fb431e4196f87a) with `sudo apt install qt6-base-dev qt6-tools-dev libgl1-mesa-dev cmake build-essential`, `cmake ..`, `make`, `sudo make install`.
- S5 Docs and repo hygiene: ubuntu.md documents the dark desktop, upowertray, the phone mirror tools (scrcpy, adb, zenity, missing from apt.txt and the docs), and the checklist uses `wpctl status` (pulseaudio-utils/`pactl` is not installed). `.claude/` goes to `.gitignore`; `.atl/skill-registry.md` stops being tracked (`.atl` is already ignored, it holds per-machine paths).

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1, S2 | delegated (context backstop) | done | 48f8f2a |
| T2 | S3 | delegated (context backstop) | done | f4b2b2a |
| T3 | S4 | delegated (context backstop) | done | c35b07b |
| T4 | S5 | delegated (context backstop) | done | d2b2c18 |

## Log

- L1 (2026-12-10) User: "por ultimo me gustaria quitar el widget de la bateria y usar upower tray. Pero ya llevamos todo los hotfix y esto ultimo a develop y dejamos runtime como está hasta hasta que la PR se mergee a main y podamos actualizar. ASi que ahora trabajemos en develop y no runtime. Vamos?"
- L2 (2026-12-10) User: "lo de .atl/skill-registry.md y .claude/ te dejo a ti decidir si lo comiteamos o metemos en gitignore." "develop" = the local clone ~/Source/Personal/MyRepos/qtile. upowertray origin found in zsh history: cloned in ~/Downloads, `cmake ..`, `make`; `/usr/local/share/applications/upowertray.desktop` shows `sudo make install`.
- L3 (2026-12-10) Evidence: segfault reproduced live at 19:20:25; a watcher saw wid 7 "upowertray - Power Settings" absent from windows_map but present in every layout of its group seconds before. Guard loaded live (`Internal.kill._guarded == True`), no crash since. The runtime hotfix was the uncommitted diff of `src/modules/widgets.py` in `~/.config/qtile`. Dev venv was stale (no qtile_extras); `uv sync --locked` -> baseline 1840 passed.
- L4 (2026-12-10) Earlier decision reversed: on 2026-11-30 (wayland-migration.md L14) the Battery widget was chosen over upowertray; the user now prefers upowertray. UPower keeps running CriticalPowerAction.
- L5 (2026-12-11) T1 48f8f2a: patches moved to `src/utils/qtile_patches.py` (idempotent, `__wrapped__` kept), applied from widgets.py. RED: collection error (module missing) and `test_tray_finds_icons_that_applets_send_by_name` (theme "gnome"). GREEN 1844 passed.
- L6 (2026-12-11) T2 f4b2b2a: `guard_internal_kill` uses `functools.wraps` so `kill` keeps its expose_command mark. RED: 3 guard tests failed (function missing); a mutation that never restores the entry fails `test_second_kill_keeps_the_window_that_reused_the_id`. GREEN 1847 passed.
- L7 (2026-12-11) T3 c35b07b: Battery segment, `utils/power.py` and its 12 tests removed; autostart starts `upowertray`. RED: `test_no_battery_widget_even_on_a_laptop[True|False]`, `test_every_program_starts_with_its_arguments` and the missing-program cases. GREEN 1836 passed.
- L8 (2026-12-11) T4 d2b2c18: ubuntu.md dark desktop, Battery tray, Phone mirror tools, `wpctl status`; zenity added to apt.txt (a widget runtime dependency like lm-sensors); upowertray build deps stay in the guide (wooz and wl-clipboard precedent). `.claude/` ignored, `.atl/skill-registry.md` untracked (file kept). Docs only, 1836 passed. ruff, ruff format, mypy and `qtile check` clean at every commit.
- L9 (2026-12-11) Native review review-1880462793b4df23 (4 lenses) approved and acknowledged, 8 informational findings. User: "adelante!" on fixing the warnings plus two leftovers. Fixed: patches now go through `qtile_patches.apply_all()`, which logs and skips a failing patch so a Qtile upgrade cannot stop the config from loading (RED 2 -> GREEN 1838); dead `first_battery` monkeypatch removed from test_widgets; `gnome-icon-theme` dropped from apt.txt (the tray uses Tela-dark); ubuntu.md Audio table: pavucontrol is Quick path step 4; this log no longer names a scratch path. Checked: importing `libqtile.backend.wayland.window` works without the compiled FFI (warning only), so the patch tests run in CI, which does not build it. ruff, ruff format, mypy src tools, qtile check clean.
