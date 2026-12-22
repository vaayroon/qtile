# Feature: light and dark themes for the whole desktop

Objective: switchable themes (Tahoe, Tahoe Purple, Nord by default, more added as files) in light and dark, applied to the whole desktop, with generated wallpapers and an Apple-style dynamic island. Branch `feat/themes` from `main` (0de1194).
Delivery: ask-on-risk, small work-unit commits (gitmoji + conventional, no AI attribution, texts through /humanizer). Runner: `.venv/bin/pytest` (test-first), ruff, ruff format, mypy, `qtile check`, headless Qtile screenshots; `EXPECTED_TESTS` in `.github/workflows/ci.yml` (baseline 1907) changes in the commit that adds or removes tests.

## Specs

- S1 Choice remembered: "Elegir entre tema claro y oscuro, y que se recuerde al reiniciar."
- S2 Whole desktop: "Que cambie todo el escritorio a la vez, no solo la barra."
- S3 Wallpaper: "Un fondo de pantalla, que pueda ser distinto en cada tema." Decided: "por defecto y de momento generados por nostros como los de la maqueta. Y tambien que se pueda subir cambiar facilmente."
- S4 Style: Apple-like design system from mockup v4: one family (MacTahoe GTK/Kvantum/icons/cursors, Inter, JetBrains Mono); bar widgets with MacTahoe symbolic icons; black island. "me quedo con Nord pero damos soprote a los 3, es decir que se pueda cambiar desde un inicio. Tambien que sea facil añadir un tema, por ejemplo, un tema que uso siempre en vscode y me gusta mucho como one dark pro darker." A theme may declare one mode only (One Dark Pro is dark only).
- S5 Workspaces: "Cada monitor muestra solo el suyo el resto como 'chips'. Y el del foco muestra ademas de su icono el resalto"; chips in the accent colour when the group has an alert.
- S6 Switch: "boton en la barra de la isla de momento". lost-island hard-codes its toggles (patch needed) and shows on one monitor only (decision pending in phase 6).
- S7 Phase 1: "Me gustaria que la primera pasara la paleta a nombres (fondo, texto, acento...) sin cambiar nada a la vista."
- S8 Rules: "Rama nueva, tests primero y commits pequeños. EXPECTED_TESTS en .github/workflows/ci.yml debe coincidir en cada commit (ahora 1907). Pasa ruff y mypy antes de cada commit." "Prueba tú en un Qtile aislado sin pantalla, con capturas, antes de pedirme que pruebe yo." "No toques ~/.config/qtile ni los temas de mi sistema sin que te lo pida: dime qué copiar." "El arreglo del parpadeo de NVIDIA y la bandeja tienen que seguir funcionando." "Push y PR, solo cuando te lo diga. Los textos de commits y PR, con /humanizer."

## Tasks

- [x] T1 (S7, S8) Phase 1: named palette (`utils/palette.py`) replaces `colors`, `colors2`, the layout border colours, TreeTab's colours and `SCREEN_BACKGROUND`; pixel-identical bar in headless Qtile. Route: inline.
- [ ] T2 (S1, S4) Phase 2: theme files (`themes/*.toml`) + loader + validation (all tokens, WCAG contrast) + remembered choice in `~/.local/state/qtile/theme.json`; local themes dir. Default still today's look. Route: inline.
- [ ] T3 (S4, S5) Phase 3: new bar (Inter, MacTahoe symbolic icons, compact values), custom workspaces widget, tray icon theme per mode, `lighten_black_tray_pixmaps` dark only; Nord becomes the default. Route: inline.
- [ ] T4 (S2) Phase 4: one command applies a theme: state, gsettings, Kvantum, kitty, rofi, mako, reload. install.sh installs MacTahoe, Inter, JetBrains Mono. Route: inline.
- [ ] T5 (S3) Phase 5: generated wallpapers (cairo, per theme and mode, per monitor size) and a `wallpaper` override. Route: inline.
- [ ] T6 (S6) Phase 6: lost-island install, config from the theme, patch for the mode/theme buttons; one or three monitors (to decide). Route: inline.
- [ ] T7 (S2, S4) Phase 7: docs (ubuntu.md MacTahoe instead of Orchis/Tela, README: adding a theme and a wallpaper). Route: inline.

## Log

- L1 (2026-12-18) User request (verbatim, abridged to its own words): "Vamos a añadir temas claro y oscuro a mi configuración de Qtile, con fondo de pantalla incluido. Acepto un rediseño visual de la barra, los colores y lo que haga falta." Work plan: explore first; 2-3 proposals in a browser page; ask decisions one at a time; phased plan whose first phase names the palette without visual change. Rules in S8.
- L2 (2026-12-22) Design iterations: v1 (Pizarra/Lino/Grafito) rejected, "Try to do apple style"; v2 with real widgets; "we do not need to use one of my current themes, or icon themes or fonts. We need to be consistence"; island candidates checked (only MarcoZorn/lost-island fits Qtile's layer-shell; MIT). v3 liked most; v4 adds icon workspaces. Choices in S4-S6, wallpapers in S3. Plan approved: "me parece bien el plan, vamos con la fase 1."
- L3 (2026-12-22) Baseline on `feat/themes`: 1907 passed. Headless harness (scratch, not in repo): wlroots headless backend, clean copy without `.env`, no-op `QTILE_AUTOSTART_PATH`, XDG dirs in scratch, optional widgets off; keys bound by keycode need a dummy keysym (no keyboard in headless).
- L4 (2026-12-22) T1: `utils/palette.py` (frozen `Palette`, `CURRENT` = today's colours) replaces `colors`, `colors2` (both removed from settings), the layout border and TreeTab colours and `SCREEN_BACKGROUND`. The unused entries (#6441a5, #668bd7, colors2 0-2, 5) are dropped. Characterisation tests first (passed on main, still pass): every widget's colours in bar order, borders and widget defaults, TreeTab and Floating. RED: `test_palette` (module missing). GREEN 1914 passed. Headless check: 3 outputs, clock and live values frozen, focus on screen 1; `main` and the change are pixel-identical; control (accent -> #ff0000) differs at the focused group block, so the check sees the accent. ruff, ruff format, mypy, `qtile check` clean. Risk: none.
