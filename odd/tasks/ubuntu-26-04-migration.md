# Feature: Ubuntu 26.04 migration

Objective: move the Qtile config from Ubuntu 24.04 to 26.04 LTS (resolute). Branch `chore/ubuntu-26-04-migration` from `origin/main`, PR to `main` (user merges).
Delivery: single PR, work-unit commits (gitmoji + conventional, GPG-signed, no AI attribution). Runner: `.venv/bin/pytest` (strict test-first), ruff, mypy, `qtile check`.

## Specs

- S1 Python: "python3.12 ya no existe; el host solo trae 3.14.4 (/usr/bin/python3 -> python3.14)". Decision (a): pin `python3.14` explicitly. Affects packages/apt.txt, install.sh (DEFAULT_PYTHON, texts, version checks), .github/workflows/ci.yml (runs-on + UV_PYTHON), .python-version, pyproject.toml (comment, requires-python, ruff target, mypy python_version, pyright pythonVersion), tests/test_install_sh.py, tests/test_ci_contract.py, .vscode/launch.json, README.md, docs/setup/*.md.
- S2 Support scope: decision (b): "solo 26.04". No version detection, no 24.04 package list, single CI runner `ubuntu-26.04`.
- S3 Volume tray: "volumeicon-alsa ya no existe". Decision (c): pasystray, started as `start pasystray --notify=none --notify=new` (scroll popup covered the icon; verified live by the user). Affects packages/apt.txt, autostart.sh:59, tests/test_autostart_sh.py, README.md, docs/setup/ubuntu.md. docs/setup/kali.md is a legacy guide and stays as is.
- S4 Mixer: decision (d): keep pavucontrol on mod+alt+p. No flatpak support. launchers.toml unchanged.
- S5 Texts: "Los textos y la documentación hablan de 24.04 en README.md, docs/setup/ubuntu.md, docs/setup/shell.md e install.sh." Update to 26.04, keeping only facts verified on 26.04.
- S6 CI contract: "Si añades o quitas tests, actualiza EXPECTED_TESTS en ci.yml en el mismo commit." CI allows no skips.
- S7 Boundaries: "Nunca edites ~/.config/qtile", "Nunca ejecutes sudo, apt, flatpak install ni nada que cambie el host", ".env.example lo edito yo". Give the user the live test.

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1, S2, S6 | inline | done (RED 5 failed -> GREEN 1626 passed, 0 skipped) | f9e522b |
| T2 | S3, S6 | inline | done (RED 4 failed -> GREEN 1626 passed) | bb56141 |
| T3 | S5, S4 | inline | done (structural, 1626 passed) | 9eed17c |
| T4 | S7 | inline | done on another PC: all OK except middle-click mute (doc fixed) | eea0899 |

Route evidence: T1-T3 share packages/apt.txt, README.md and docs/setup/ubuntu.md, so no disjoint parallel units; no writer trigger. Risk: item 5 (installer, CI, dependency pins) -> one independent verifier at the feature's end.

## Log

- L1 (2026-11-16) User request, verbatim summary of the pasted brief: "Migra el config de Qtile de Ubuntu 24.04 a 26.04 LTS. El host ya está en 26.04.1 (resolute)." Problems 1-4 (python3.12, volumeicon-alsa, pavucontrol -> pwvucontrol, 24.04 texts), pre-checks, decisions a-d one at a time, rules (no ~/.config/qtile edits, no host changes, .env.example by user, gitmoji conventional GPG commits, EXPECTED_TESTS in same commit, SDD, branch from main, PR to main).
- L2 (2026-11-16) Pre-checks: on /usr/bin/python3 (3.14.4) uv.lock unchanged, ruff/mypy/qtile check clean, pytest 1622 passed, 1 failed (test_uv_agrees_the_lock_is_current: .python-version 3.12 + only-system), 1 skipped (test_install_sh.py:275 needs /usr/bin/python3.12). GitHub `ubuntu-26.04` runner GA (2026-09-17), system Python 3.14.4.
- L3 Decisions: (a) "python3.14 explicit"; (b) "26.04 only"; (d) "Keep pavucontrol"; (c) "si pasystray" + "--notify=none --notify=new ... si funciona" (2026-11-25).
- L4 (2026-11-25) SDD no longer installed; user chose "Yes, use ODD".
- L5 (2026-11-25) Every packages/apt.txt entry has a 26.04 candidate except python3.12 and volumeicon-alsa. notification-daemon still ships no D-Bus service file on 26.04 (docs/setup/ubuntu.md claim holds). pipewire-audio still conflicts with pulseaudio.
- L6 (2026-11-25) Checks: 1626 passed 0 skipped, ruff/mypy/qtile check clean, commits f9e522b bb56141 9eed17c GPG-signed. Independent verifier: S1-S7 PASS, no blockers. RDD assess high (item 5); user granted native review (readability + reliability); approved and acknowledged (lineage review-56913e163a2652bb). Advisory findings: R2 PEP 758 unparenthesized except reads like Py2 syntax (ruff format py314 enforces it); R2 CI runner test hardcodes the release literal; R3 nothing ties autostart programs to apt.txt packages; R3 WARNING hosts that skip --system-packages lose the tray icon silently (not this host: volumeicon-alsa not installed, pasystray installed).
- L7 (2026-11-25) Runtime ~/.config/qtile is clean on main 773943d (user already reverted the DEFAULT_PYTHON edit), venv on /usr/bin/python3.14. Live test handed to user.
- L8 (2026-11-25) User: "push a remote, el test live lo hare en otro pc. En este estoy haciendo otros desarrollos y no quiero reiniciar ni para, ni cerrar qtile, session, etc-". Pushed; opened https://github.com/vaayroon/qtile/pull/49. First CI run on ubuntu-26.04 pending. T4 live test moves to the other PC.
- L9 (2026-11-25) User: "funciona todio menos  menos que el clic medio silencia". Cause: Ubuntu's pasystray links libayatana-appindicator3; middle-click becomes appindicator secondary-activate, not wired. Qtile only binds mod+Button2. Fixed the doc claim in eea0899 (signed after GPG unlock), pushed, PR 49 body updated.
