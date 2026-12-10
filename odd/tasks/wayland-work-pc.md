# Feature: Wayland on the work PC

Objective: move the work laptop (Lenovo LOQ 15ARP9, single NVIDIA RTX 4050, Ubuntu 26.04.1, driver 620.73.04) from X11 to the Wayland session, with the tools the user asked for. Branch `feat/wayland-work-pc` from `main` (after PR #54).
Delivery: ask-on-risk, work-unit commits (gitmoji + conventional, GPG-signed, no AI attribution). Runner: `.venv/bin/pytest` (test-first), ruff, mypy, `qtile check`.

## Specs

- S1 VMware: "Lo de vmware tambien." Under Wayland, Qtile grabs Super and Alt+Tab before VMware sees them (Qtile 0.37.1 lacks `xwayland-keyboard-grab`). A passthrough mode that releases every Qtile binding except one exit key, so Super, Alt+Tab and Escape reach the VM. The bar shows when the mode is on.
- S2 woomer: "woomer me gustaria tenerlo." A Wayland replacement for the X11-only `boomer -w` zoom launcher.
- S3 Guide: "crear una guia de migracion de X11 a wayland. tanto para tener solo wayland, como para tener como respaldo x11." Two paths: Wayland only, and Wayland with an X11 session kept as fallback (the X11 session needs its own checkout of the `x11` branch, since `main` no longer runs on X11).
- S4 (answer only, no code) "porque en ubuntu 26 lts se usa ya wayland?. Y porque empresas como RustDesk/TeamViewer prefieren Xorg. Ademas en Ubuntu si que se puede compartir ventana" (screenshots of the GNOME portal picker offering windows in Rusty Teams).

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1 | inline | done (RED 3 -> GREEN 1834), live-tested by the user | da3b5de |
| T2 | S2 | inline | done: wooz on the monitor under the mouse, ctrl+1 toggles; live-tested by the user | dd98da3, 88b72e8 |
| T4 | S2 | inline | dropped by the user after a manual wl-mirror trial | |
| T3 | S3 | inline | done: guide + session renamed Qtile (Wayland) (RED 1 -> GREEN) | ded284c, 83bf8f3 |

## Log

- L1 (2026-12-10) User: "no nadie se conecta a mi PC. Pero si el soporte es minimo en este sentido, porque en ubuntu 26 lts se usa ya wayland?. Y  porque empresas como RustDesk/TeamViewer prefieren Xorg. Ademas en Ubuntu si que se puede compartir ventana, con rusty teams sale lo de las imagenes. [Image #2] [Image #3]. woomer me gustaria tenerlo. Lo de vmware tambien. y tambien crear una guia de migracion de X11 a wayland. tanto para tener solo wayland, como para tener como respaldo x11."
- L2 (2026-12-10) Work PC facts (user output): Ubuntu 26.04.1, kernel 7.0.0-48, only GPU NVIDIA AD107M RTX 4050 Laptop (Ryzen 7 7435HS has no iGPU), driver 620.73.04, nvidia_drm modeset=Y, card1-eDP-1/DP-1/HDMI-A-1 connected, two AOC 24G2W1G4 plus the AUO panel. Nobody connects to the PC (AnyDesk incoming is unsupported on Wayland per AnyDesk docs, checked). Verified locally in Qtile 0.37.1's FFI: no xwayland_keyboard_grab, ext_image_copy_capture or ext_foreign_toplevel_list; screencopy, keyboard_shortcuts_inhibit and output_power present. KeyChord always appends `Key([], "Escape")` (libqtile/config.py:110) and a mode exits on it (core/manager.py:560), so the passthrough mode must drop that Escape.
- L3 (2026-12-10) T1: `mod + F12` enters a `passthrough` KeyChord mode whose only submapping is `mod + F12` (lazy.ungrab_chord); the auto-appended Escape is dropped. widget.Chord after Prompt shows the mode name. Cheatsheet lists it under Session; README regenerated. RED 3 failed -> GREEN 1834, ruff, mypy clean.
- L4 (2026-12-10) User: "passthrough probado y todo bien. respecto  woomer si esta fuera, oboleto o trae muchos bugs con multiples pantallas, entonces o buscamos otra alternativa, o dejamos apuntado para hacerlo nosotros mismos mas adelante o simplemente de momento no se tiene una alternativa de boomer en nuestro qtile wayland." woomer: no binaries, Cargo.toml pins a deleted libwayshot branch, open multi-monitor bugs (#10, #39). Alternative wooz (negrel/wooz, archived upstream, active forks): C, meson, wlr-screencopy, shm rendering (no EGL), one fullscreen window per output, `--output NAME`, no flashlight. Built cleanly here from 24e2856 (2025-12-27) with meson/ninja/wayland-protocols already installed. T3: guide docs/setup/x11-to-wayland.md (Wayland only; Wayland with an x11-branch checkout at ~/.config/qtile-x11 registered as /usr/share/xsessions/qtile-x11.desktop); the Wayland entry is now named "Qtile (Wayland)" so it differs from the x11 branch's "Qtile (venv)". Ubuntu 26.04 release notes: non-GNOME sessions can still start on X.org.
- L5 (2026-12-10) User: "pero como selecionaria el monitor que hace zoom, por lo que he probado no selecciona en el que estas en ese momento" then "si, intégralo con el monitor bajo el ratón" and "ctrl + 1 no hace toogle, sino que anida". ctrl+1 (Screenshots section) runs `wooz --output <port>` for qtile.find_closest_screen(pointer) (find_screen returns None on the shared edge); a window with app_id dev.negrel.wooz is closed instead (wooz exits on xdg_toplevel close). launchers.toml no longer has boomer. Docs: ubuntu.md "Screen zoom" builds wooz at 24e2856bf2cc13810f00971ae143973840555321. User confirmed it works.
- L6 (2026-12-10) User: "Respecto al zoom live podemos probar wl-mirror". ZoomIt LiveZoom per PowerToys strings: "Live Zoom keeps windows updating while zoomed." No full-screen live magnifier exists for wlroots (wlr-peek README: feedback loop, no global cursor position for clients). Live region windows: wl-mirror (Ubuntu 26.04 package 0.18.5-1), wzoom, wlr-peek mirror. Trying wl-mirror next (T4).
- L7 (2026-12-10) User: "lo descartamos" (wl-mirror live zoom). No live zoom in the config; wooz on ctrl+1 stays. wl-mirror stays installed on the home PC by the user's apt, nothing in the repo references it.
