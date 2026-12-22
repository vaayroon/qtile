"""Choose the desktop theme and mode, and apply them everywhere at once.

Saves the choice where Qtile reads it (``$XDG_STATE_HOME/qtile/theme.json``),
writes the colour files kitty, mako and rofi include, sets the GTK colour
scheme and the GTK, icon, cursor and Kvantum themes that are installed, then
reloads kitty, mako and Qtile. Rofi reads its theme on each start.

Usage: ``.venv/bin/python tools/theme.py [--dry-run] COMMAND``

  list                   the themes and their modes; * marks the current one
  show                   the current theme and mode
  set THEME [MODE]       switch theme; without MODE it keeps the current mode
                         when THEME has it
  next                   switch to the next theme in the list, same mode rule
  mode light|dark|toggle switch mode and keep the theme

``--dry-run`` prints what would change and changes nothing. Exits 0 when all
went well; 1 when the choice, a file or a setting could not be saved or Qtile
did not reload (the rest is still applied); 2 for an unknown theme or a mode
the theme does not have. kitty or mako not running is reported, not a failure.
"""

import argparse
import bisect
import logging
import sys
from collections.abc import Callable
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src"
sys.path.insert(0, str(SRC))

from utils import desktop_theme  # noqa: E402
from utils.themes import (  # noqa: E402
    Choice,
    Theme,
    load_themes,
    read_choice,
    resolve,
    save_choice,
    theme_dirs,
)

Run = Callable[[tuple[str, ...]], bool]


def _qtile() -> str:
    venv = REPO / ".venv" / "bin" / "qtile"
    return str(venv) if venv.exists() else "qtile"


def reload_commands() -> dict[str, tuple[str, ...]]:
    """How each running app picks the new theme up, by app name."""
    return {
        # kitty rereads its config on SIGUSR1.
        "kitty": ("pkill", "-USR1", "-x", "kitty"),
        "mako": ("makoctl", "reload"),
        "qtile": (_qtile(), "cmd-obj", "-o", "root", "-f", "reload_config"),
    }


class UsageError(Exception):
    pass


def _kept_mode(theme: Theme, mode: str) -> str:
    """``mode`` when the theme has it, else the theme's own default."""
    return mode if mode in theme.modes else theme.default_mode


def _target(themes: dict[str, Theme], args: argparse.Namespace) -> tuple[Theme, str]:
    current = resolve(themes, read_choice())
    if args.command == "set":
        theme = themes.get(args.theme)
        if theme is None:
            names = ", ".join(sorted(themes))
            raise UsageError(f"unknown theme {args.theme!r}; choose one of: {names}")
        mode = args.mode or _kept_mode(theme, current.mode)
    elif args.command == "next":
        # The order `list` prints, starting over after the last one.
        keys = sorted(themes)
        following = bisect.bisect_right(keys, current.theme.key) % len(keys)
        theme = themes[keys[following]]
        mode = _kept_mode(theme, current.mode)
    else:
        theme = current.theme
        mode = args.mode
        if mode == "toggle":
            mode = "light" if current.mode == "dark" else "dark"
    if mode not in theme.modes:
        raise UsageError(f"{theme.name} has no {mode} mode")
    return theme, mode


def _list(themes: dict[str, Theme]) -> None:
    current = resolve(themes, read_choice())
    width = max(len(key) for key in themes) + 2
    for key, theme in sorted(themes.items()):
        mark = "*" if key == current.theme.key else " "
        print(f"{mark} {key:<{width}}{theme.name} ({', '.join(theme.modes)})")


def _report_skipped(skipped: tuple[str, ...]) -> None:
    if skipped:
        print(f"not installed, left as it was: {', '.join(skipped)}")


def _apply(theme: Theme, mode: str, *, dry_run: bool, run: Run) -> int:
    plan = desktop_theme.plan(
        theme.palettes[mode],
        theme.desktops.get(mode),
        mode,
        desktop_theme.config_home(),
    )
    reloads = reload_commands()
    if dry_run:
        print(f"would choose {theme.name}, {mode}")
        for generated in plan.files:
            print(f"would write {generated.path}")
        for argv in plan.commands:
            print(f"would run {' '.join(argv)}")
        print(f"would reload {', '.join(reloads)}")
        _report_skipped(plan.skipped)
        return 0

    failures = []
    try:
        save_choice(Choice(theme.key, mode))
    except OSError as error:
        failures.append(f"cannot save the choice: {error}")
    failures += desktop_theme.apply(plan, run)
    not_reloaded = [app for app, argv in reloads.items() if not run(argv)]
    if "qtile" in not_reloaded:
        # The bar and borders only change when Qtile rereads its config.
        not_reloaded.remove("qtile")
        failures.append("Qtile did not reload; reload it with mod+shift+r")
    print(f"{theme.name}, {mode}")
    _report_skipped(plan.skipped)
    if not_reloaded:
        print(f"not reloaded (not running?): {', '.join(not_reloaded)}")
    for failure in failures:
        print(failure, file=sys.stderr)
    return 1 if failures else 0


def main(argv: list[str] | None = None, run: Run = desktop_theme.run_command) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="change nothing")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="the themes and their modes")
    commands.add_parser("show", help="the current theme and mode")
    set_parser = commands.add_parser("set", help="switch theme")
    set_parser.add_argument("theme")
    set_parser.add_argument("mode", nargs="?", choices=("light", "dark"))
    commands.add_parser("next", help="switch to the next theme in the list")
    mode_parser = commands.add_parser("mode", help="switch mode")
    mode_parser.add_argument("mode", choices=("light", "dark", "toggle"))
    args = parser.parse_args(argv)
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.WARNING)

    themes = load_themes(*theme_dirs())
    if args.command == "list":
        _list(themes)
        return 0
    if args.command == "show":
        current = resolve(themes, read_choice())
        print(f"{current.theme.key} {current.mode}")
        return 0
    try:
        theme, mode = _target(themes, args)
    except UsageError as error:
        print(f"theme: {error}", file=sys.stderr)
        return 2
    return _apply(theme, mode, dry_run=args.dry_run, run=run)


if __name__ == "__main__":
    sys.exit(main())
