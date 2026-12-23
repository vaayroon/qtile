# Feature: a dynamic island inside Qtile

Objective: our own island on the primary monitor's bar, instead of lost-island. Branch `feat/island` from `main` (9b71c23).
Delivery: ask-on-risk, small work-unit commits (gitmoji + conventional, no AI attribution, texts through /humanizer). Runner: `.venv/bin/pytest` (test-first), ruff, ruff format, mypy, headless Qtile screenshots; `EXPECTED_TESTS` in `.github/workflows/ci.yml` (baseline 2171) changes in the commit that adds or removes tests.

## Specs

- S1 Place: "La isla va solo en el monitor principal, como parte de la barra principal, así sigue a QTILE_PRIMARY_MONITOR al recargar (mod+shift+r)."
- S2 Look: "Usa los colores de la paleta del tema activo." The mockup is `~/Documents/qtile-island/themes/versions/v4.html`; its always-black island gives way to the palette.
- S3 Pill: "píldora con lo que suena (MPRIS)". A dot when nothing plays; the song is there again after a reload.
- S4 Volume: "aviso de volumen". About 2 s on a volume or mute change from any source, never at startup. New dependency approved: `pulsectl-asyncio`.
- S5 Card: "Tarjeta expandida con botones de claro/oscuro y siguiente tema (tools/theme.py; "siguiente tema" no existe todavía)." A click on the pill opens and closes it; song, controls and the two buttons. On a theme change it closes and the pill names the new theme. It never takes the keyboard focus.
- S6 Next theme: `tools/theme.py next`, by name order, keeping the mode when the theme has it.
- S7 Harness: "prueba en Qtile aislado con capturas antes de pedirme que pruebe"; "shot.sh todavía apunta al scratchpad de la sesión anterior y a una carpeta de fuentes que ya no existe: adáptalo primero, o propón meterlo en el repo como herramienta de pruebas." Approved: `tools/headless-shot.sh`, with its own D-Bus, a fake player and a change of primary monitor on reload.
- S8 Phase 2: "notificaciones, sin quitarle el sitio a mako." Which ones the island shows is decided then.
- S9 Unchanged: "no toques ~/.config/qtile (dime qué hacer); el arreglo del parpadeo de NVIDIA y la bandeja tienen que seguir funcionando; push y PR solo cuando lo diga".

## Tasks

- [x] T1 (S7) Headless harness in the repo. Inline. ee64678, warnings fixed in 43bbec8.
- [x] T2 (S6) `theme.py next`. Inline. 403b2ed.
- [x] T3 (S1, S2, S3) Pill with the music. Inline.
- [x] T4 (S4) Volume peek. Inline.
- [ ] T5 (S5) Card. Inline.
- [ ] T6 (S1-S5, S9) `QTILE_WIDGET_ISLAND`, docs, screenshots with 1 and 3 monitors in light and dark, live check by the user.
- [ ] T7 (S8) Phase 2: notifications.

## Log

- L1 (2026-12-22) User: "Nueva función en ~/Source/Personal/MyRepos/qtile: una isla dinámica propia dentro de Qtile (sustituye a lost-island; decisión tomada, ver engram "Qtile themes: own island inside Qtile replaces lost-island" y odd/tasks/qtile-themes.md L39-L43). [...] Fase 1: píldora con lo que suena (MPRIS), aviso de volumen y la tarjeta con los botones. Fase 2: notificaciones, sin quitarle el sitio a mako. [...] Primero explora y proponme el plan por fases." The rest of the message is quoted in the specs.
- L2 (2026-12-22) Explored (probes in headless Qtile). `Bar._resize` centres the block between two stretch groups. Stock `Mpris2` without `objname` never asks for the state at start, so it would be empty after each reload. A popup control with a click callback takes the keyboard focus unless `can_focus=False`; a popup survives `reload_config`, so its widget must close it; `show()` places it on the current screen; `PopupText` clears its own background. `pulsectl-asyncio` 1.3.2 reads the default sink on Python 3.14. Headless Qtile has no keyboard, so keys bound by keycode need a dummy keysym.
- L3 (2026-12-22) User: "sí, apruebo el plan, empieza por el arnés".
- L4 (2026-12-22) T1: `tools/headless-shot.sh` with `tools/headless/` (bus without on-demand services, fake player, dummy keysym, no-op `pkill` so `theme.py` never signals the user's kitty). It clears the `QTILE_*` variables that a running Qtile exports, and places the monitors side by side (a resized one overlapped the next). RED 15 -> GREEN; suite 2186. Real runs: 3 monitors, primary HEADLESS-1 -> HEADLESS-3 moves the tray on reload; `-r main`; `Next` on the fake player changes its title. `test_install_sh.py` must run in the foreground: a background shell job ignores SIGINT, which fails its two INT tests. Risk: none.
- L5 (2026-12-22) T2: `theme.py next` follows the order of `list`, starts over after the last and includes `themes.local/`; the mode rule is shared with `set`. RED 3 -> GREEN; suite 2189. The first try at the T1 commit failed: the GPG prompt timed out. Risk: none (adds a command).
- L6 (2026-12-22) Review of T1 and T2 (resilience, reliability): one blocking finding, `-m` without `-t` was dropped in silence; fixed with a usage error, validated, approved and acknowledged. Four warnings fixed next: an unknown theme or mode is refused, any failure prints the end of Qtile's log, a Qtile that ignores SIGTERM is killed after about 3 s, waits count seconds. RED 4 -> GREEN; count 2194. Risk: none.
- L7 (2026-12-22) User unlocked GPG: "ya está desbloqueada, haz los commits y sigue".
- L8 (2026-12-22) T3: `widgets/island_player.py` (own D-Bus connection: asks every player at start, merges changes, a playing one wins, the last started first; skips the playerctld proxy) and `widgets/island.py` (pill up to 340 px, title then artist, wave; a dot when nothing plays or it is paused), between WindowName and a Spacer on the primary bar. The artist uses `muted`, or `text` where muted reads under 4.5:1 on `surface` (classic). `QTILE_WIDGET_ISLAND` and its docs came with it; `.env.example` is a denied path, so the user adds the line. Found on the screenshot: `widget_defaults` sets `padding` 0 on every widget and beat the pill's own option, now `inset`. RED -> GREEN; suite 2228. Headless: 1 and 3 monitors, nord, tahoe light, classic; primary HEADLESS-1 -> HEADLESS-2 moves the pill, with its song, on reload; Next and PlayPause follow. Risk: none.
- L9 (2026-12-22) Review of 403b2ed..fcf5008 (reliability, resilience) approved and acknowledged; its five notes fixed: a player that did not answer the first read is read again at its next signal, an answer older than a signal is asked for again, a player that closes while it is read is dropped, and the README's Island section moved after the toggle notes. A player with two names (VLC) stays until it drops both. RED 15 -> GREEN; suite 2232. Risk: none.
- L10 (2026-12-22) T4: `widgets/island_volume.py` (pulsectl-asyncio, loaded on first use so a missing library or libpulse only costs the volume; baseline at connect; another default output is followed without a peek; reconnects every 10 s with one warning) and a `Peek` that takes the pill for 2 s at a fixed width. Four MacTahoe volume icons. Harness `-a`: a private PipeWire with one null sink, no session manager and no ALSA. Found on the screenshots: the song vanished after the monitor was resized, because the cached texts belonged to the bar's old drawer; pinned by a test. Headless: pamixer down, mute, back to the song, after a reload, light theme. New dependency: the runtime clone needs `./install.sh` (uv sync). Risk: item 5 (new runtime dependency); its absence is tested.
