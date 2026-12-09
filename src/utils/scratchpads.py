"""Data-driven scratchpad app registry loader.

This module discovers, parses, merges, validates, normalizes and derives a
list of :class:`ScratchpadApp` entries from ``scratchpads.toml`` (base,
committed) and an optional ``scratchpads.local.toml`` (gitignored override).

This module MUST NOT import ``libqtile`` (directly or transitively) and MUST
only return plain stdlib dataclasses, so it stays unit-testable without a
running window manager. Consumers (``modules.groups``, ``modules.keys``)
translate the returned dataclasses into ``libqtile`` objects.

Never-crash contract: nothing in this module may raise during qtile config
load. Every degradation (missing file, malformed TOML, an invalid entry, or
even an exception type nobody anticipated) is caught, logged via
``logger.warning``/``logger.exception``, and degrades gracefully. Zero valid
entries after the full pipeline falls back to :data:`BUILTIN_TERM`, so the
shipped terminal dropdown can never disappear.
"""

import functools
import logging
import math
import os
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .toml_registry import load_raw_entries

# Use the "libqtile" logger by name rather than importing
# `libqtile.log_utils.logger` directly. `logging.getLogger` returns the same
# singleton object regardless of who created it first, so once qtile's own
# `init_log()` attaches handlers to it, our warnings land in the same
# ~/.local/share/qtile/qtile.log target — without this module ever importing
# libqtile.
logger = logging.getLogger("libqtile")

# ---------------------------------------------------------------------------
# Public data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MatchSpec:
    """Plain-data stand-in for a libqtile `Match`.

    `title_regex` is stored as the raw source STRING, never as a compiled
    `re.Pattern`: `re.Pattern` equality is identity-based and only
    accidentally `True` via CPython's internal compile cache, which would
    make dataclass equality assertions flaky in tests. The loader validates
    that the regex compiles, then discards the compiled object.
    """

    wm_class: str | None = None
    title_regex: str | None = None


@dataclass(frozen=True, slots=True)
class ScratchpadApp:
    """A fully-validated, ready-to-use scratchpad app entry."""

    name: str
    command: str
    key: str | None = None
    label: str = ""
    icon: str = "utilities-terminal"
    x: float = 0.25
    y: float = 0.15
    width: float = 0.5
    height: float = 0.6
    opacity: float = 1.0
    on_focus_lost_hide: bool = True
    warp_pointer: bool = True
    desktop_entry: bool = True
    match: MatchSpec | None = None
    # Optional size-preset overrides (fractions of the screen, 0 < v <= 1).
    # None means "derive this dimension" (see `scratchpad_size.derive_presets`).
    medium_width: float | None = None
    medium_height: float | None = None
    small_width: float | None = None
    small_height: float | None = None


# The config package's `src/` directory, resolved relative to this file so
# it works regardless of Qtile's working directory or where the repo is
# checked out. This is also what the `{repo}` token (see
# `_expand_repo_token`) expands to in a `command` field, so a TOML entry can
# reference shipped assets (e.g. the scratchpad kitty.conf) portably.
_SRC_DIR = Path(__file__).resolve().parent.parent


def _builtin_kitty_conf_path() -> str:
    """Path to the shipped scratchpad kitty config, resolved relative to this
    file so it works regardless of Qtile's working directory."""
    return str(_SRC_DIR / "assets" / "scratchpad" / "kitty.conf")


_REPO_TOKEN = "{repo}"


def _expand_repo_token(command: str) -> str:
    """Expand the `{repo}` token in a `command` field to the absolute `src/`
    directory path, so a committed TOML entry can reference a shipped asset
    (e.g. a `--config <path>` flag) without hardcoding a machine-specific
    absolute path. Entries with no `{repo}` token are returned unchanged.

    Deliberately minimal: only `{repo}` is supported (no `{home}`, no
    `os.path.expandvars`) because exactly one real case exists today (the
    `term` entry's kitty config path). A private one-line substitution is
    cheaper to extend later than a general templating engine is to maintain
    now — the same rationale the Chromium `profile_dir` derivation follows.
    """
    return command.replace(_REPO_TOKEN, str(_SRC_DIR))


# The built-in fallback entry, intentionally duplicated from
# `scratchpads.toml` rather than depending on it: the fallback must not
# depend on the artifact it protects against.
BUILTIN_TERM = ScratchpadApp(
    name="term",
    command=f"kitty --class scratchpad-term --config {_builtin_kitty_conf_path()}",
    key=None,
    label="Scratchpad Terminal",
    icon="utilities-terminal",
    x=0.25,
    y=0.15,
    width=0.5,
    height=0.6,
    opacity=1.0,
    on_focus_lost_hide=True,
    warp_pointer=True,
    desktop_entry=True,
    match=MatchSpec(wm_class="scratchpad-term"),
)


# ---------------------------------------------------------------------------
# Internal: control flow + known schema
# ---------------------------------------------------------------------------


class _SkipEntry(Exception):
    """Internal control-flow signal: the current entry failed validation and
    must be skipped. Always caught within this module; never escapes it."""


_KNOWN_FIELDS = {
    "name",
    "command",
    "key",
    "label",
    "icon",
    "x",
    "y",
    "width",
    "height",
    "opacity",
    "on_focus_lost_hide",
    "warp_pointer",
    "match_wm_class",
    "match_title_regex",
    "profile_dir",
    "desktop_entry",
    "enabled",
    "medium_width",
    "medium_height",
    "small_width",
    "small_height",
}

_RESERVED_VALIDATE_KEYS = {"Escape"}
_RESERVED_CHORD_KEY = "masculine"

_CHROMIUM_BINARY_MARKERS = ("brave", "chrom", "vivaldi", "opera", "microsoft-edge")


def _entry_identity(raw_entry: dict[str, Any], index: int, source: str) -> str:
    name = raw_entry.get("name")
    if isinstance(name, str) and name.strip():
        return f"{name!r} ({source})"
    return f"#{index} ({source})"


# ---------------------------------------------------------------------------
# Validate + normalize + derive stage
# ---------------------------------------------------------------------------


def _require_str(raw_entry: dict[str, Any], field: str, identity: str) -> str:
    value = raw_entry.get(field)
    if not isinstance(value, str) or not value.strip():
        logger.warning(
            "scratchpad registry: entry %s missing required field %r",
            identity,
            field,
        )
        raise _SkipEntry
    return value


def _optional_str(raw_entry: dict[str, Any], field: str, identity: str) -> str | None:
    if field not in raw_entry or raw_entry[field] is None:
        return None
    value = raw_entry[field]
    if not isinstance(value, str):
        logger.warning(
            "scratchpad registry: entry %s field %r expected a string, got %r",
            identity,
            field,
            value,
        )
        raise _SkipEntry
    return value


def _optional_key(raw_entry: dict[str, Any], identity: str) -> str | None:
    if "key" not in raw_entry or raw_entry["key"] is None:
        return None
    value = raw_entry["key"]
    if not isinstance(value, str):
        logger.warning(
            "scratchpad registry: entry %s field 'key' expected a string, got %r",
            identity,
            value,
        )
        raise _SkipEntry
    if not value.strip() or any(character.isspace() for character in value):
        logger.warning(
            "scratchpad registry: entry %s has an invalid 'key' %r (blank "
            "or contains whitespace)",
            identity,
            value,
        )
        raise _SkipEntry
    if value in _RESERVED_VALIDATE_KEYS:
        logger.warning(
            "scratchpad registry: entry %s uses reserved key %r", identity, value
        )
        raise _SkipEntry
    return value


def _coerce_geometry(
    raw_entry: dict[str, Any],
    field: str,
    identity: str,
    default: float,
    *,
    minimum: float,
    maximum: float,
    exclusive_min: bool = False,
) -> float:
    if field not in raw_entry:
        return default
    value = raw_entry[field]
    # TOML `true`/`false` are `bool`, which is an `int` subclass in Python —
    # reject explicitly so `x = true` is not silently coerced to `1.0`.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        logger.warning(
            "scratchpad registry: entry %s field %r expected a number, got %r",
            identity,
            field,
            value,
        )
        raise _SkipEntry

    try:
        numeric_value = float(value)
    except OverflowError:
        # TOML ints are unbounded; one too large for a float is not finite.
        numeric_value = math.inf
    if math.isnan(numeric_value) or math.isinf(numeric_value):
        logger.warning(
            "scratchpad registry: entry %s field %r has a non-finite value %r",
            identity,
            field,
            numeric_value,
        )
        raise _SkipEntry

    below_range = numeric_value <= minimum if exclusive_min else numeric_value < minimum
    if below_range or numeric_value > maximum:
        logger.warning(
            "scratchpad registry: entry %s field %r out of range: %r",
            identity,
            field,
            numeric_value,
        )
        raise _SkipEntry

    return numeric_value


def _optional_fraction(
    raw_entry: dict[str, Any], field: str, identity: str
) -> float | None:
    """Lenient 0 < v <= 1 fraction for an optional preset override.

    Reuses `_coerce_geometry` for the rules, but an invalid value only drops
    this one override (warning + None); the entry itself is never skipped.
    """
    if field not in raw_entry:
        return None
    try:
        return _coerce_geometry(
            raw_entry,
            field,
            identity,
            0.0,
            minimum=0.0,
            maximum=1.0,
            exclusive_min=True,
        )
    except _SkipEntry:
        logger.warning(
            "scratchpad registry: entry %s override %r ignored, using the "
            "derived value",
            identity,
            field,
        )
        return None


def _warn_out_of_order_overrides(
    identity: str, default: float, axis: str, medium: float | None, small: float | None
) -> None:
    """Warn (never reject) when a preset override breaks full > medium >
    default > small ordering on one axis; the cycle may then be
    non-monotonic."""
    if medium is not None and medium < default:
        logger.warning(
            "scratchpad registry: entry %s medium_%s=%r is smaller than the "
            "default %r; the size cycle may be non-monotonic",
            identity,
            axis,
            medium,
            default,
        )
    if small is not None and small > default:
        logger.warning(
            "scratchpad registry: entry %s small_%s=%r is larger than the "
            "default %r; the size cycle may be non-monotonic",
            identity,
            axis,
            small,
            default,
        )


def _coerce_bool(
    raw_entry: dict[str, Any], field: str, identity: str, default: bool
) -> bool:
    if field not in raw_entry:
        return default
    value = raw_entry[field]
    if not isinstance(value, bool):
        logger.warning(
            "scratchpad registry: entry %s field %r expected a boolean, got %r",
            identity,
            field,
            value,
        )
        raise _SkipEntry
    return value


def _apply_chromium_profile(
    command: str, profile_dir: str, name: str, identity: str
) -> tuple[str, str]:
    """Derive the final spawn command and match wm_class for a
    Chromium-family `profile_dir` entry.

    The command gets `--user-data-dir=<profile_dir>` and
    `--class=qtile-scratchpad-<name>`, and the entry matches that class.
    Under Wayland a Chromium browser keeps its plain app_id (`brave-browser`)
    with any `--user-data-dir`, the same as the main browser, so only
    `--class` tells the scratchpad window apart. Measured with Brave on Qtile
    Wayland: `--class=X` sets the app_id to `X`; `--wayland-app-id` has no
    effect. Under X11 `--class` sets WM_CLASS too. `name` only holds letters,
    digits, `.`, `_` and `-`, so the class needs no quoting.

    IMPORTANT: `profile_dir` is expanded with `os.path.expanduser` ONLY, never
    resolved: the profile path stays what the user wrote, symlinks included.

    No filesystem write happens here either: Chromium creates the profile
    directory itself on first launch.
    """
    argv0 = command.split()[0] if command.split() else ""
    binary_name = os.path.basename(argv0).lower()
    if not any(marker in binary_name for marker in _CHROMIUM_BINARY_MARKERS):
        logger.warning(
            "scratchpad registry: entry %s sets profile_dir but command %r "
            "is not a recognized Chromium-family binary, skipping",
            identity,
            command,
        )
        raise _SkipEntry

    # Whole arguments only: a URL that merely contains "--class" is fine.
    try:
        arguments = shlex.split(command)
    except ValueError as error:
        logger.warning(
            "scratchpad registry: entry %s has a command that cannot be split "
            "into arguments (unbalanced quotes?): %r; skipping",
            identity,
            command,
        )
        raise _SkipEntry from error
    for flag in ("--user-data-dir", "--class"):
        if any(arg == flag or arg.startswith(f"{flag}=") for arg in arguments):
            logger.warning(
                "scratchpad registry: entry %s sets profile_dir but command %r "
                "already contains %s, skipping",
                identity,
                command,
                flag,
            )
            raise _SkipEntry

    expanded = os.path.expanduser(profile_dir)
    wm_class = f"qtile-scratchpad-{name}"
    final_command = f"{command} --user-data-dir={expanded} --class={wm_class}"
    return final_command, wm_class


def _build_entry(
    raw_entry: dict[str, Any], source: str, index: int
) -> ScratchpadApp | None:
    """Validate, normalize and derive a single raw entry into a
    `ScratchpadApp`, or `None` if it must be skipped.

    Never raises: any failure (anticipated via `_SkipEntry`, or an
    unanticipated exception) is caught here and logged as a warning.
    """
    identity = _entry_identity(raw_entry, index, source)
    try:
        for field in raw_entry:
            if field not in _KNOWN_FIELDS:
                logger.warning(
                    "scratchpad registry: entry %s has unknown field %r, ignoring",
                    identity,
                    field,
                )

        name = _require_str(raw_entry, "name", identity)
        command = _expand_repo_token(_require_str(raw_entry, "command", identity))
        key = _optional_key(raw_entry, identity)
        label = _optional_str(raw_entry, "label", identity) or name
        icon = _optional_str(raw_entry, "icon", identity) or "utilities-terminal"

        x = _coerce_geometry(raw_entry, "x", identity, 0.25, minimum=0.0, maximum=1.0)
        y = _coerce_geometry(raw_entry, "y", identity, 0.15, minimum=0.0, maximum=1.0)
        width = _coerce_geometry(
            raw_entry,
            "width",
            identity,
            0.5,
            minimum=0.0,
            maximum=1.0,
            exclusive_min=True,
        )
        height = _coerce_geometry(
            raw_entry,
            "height",
            identity,
            0.6,
            minimum=0.0,
            maximum=1.0,
            exclusive_min=True,
        )
        opacity = _coerce_geometry(
            raw_entry, "opacity", identity, 1.0, minimum=0.0, maximum=1.0
        )

        medium_width = _optional_fraction(raw_entry, "medium_width", identity)
        medium_height = _optional_fraction(raw_entry, "medium_height", identity)
        small_width = _optional_fraction(raw_entry, "small_width", identity)
        small_height = _optional_fraction(raw_entry, "small_height", identity)
        _warn_out_of_order_overrides(
            identity, width, "width", medium_width, small_width
        )
        _warn_out_of_order_overrides(
            identity, height, "height", medium_height, small_height
        )

        on_focus_lost_hide = _coerce_bool(
            raw_entry, "on_focus_lost_hide", identity, True
        )
        warp_pointer = _coerce_bool(raw_entry, "warp_pointer", identity, True)
        desktop_entry = _coerce_bool(raw_entry, "desktop_entry", identity, True)

        match_wm_class = _optional_str(raw_entry, "match_wm_class", identity)
        match_title_regex = _optional_str(raw_entry, "match_title_regex", identity)
        profile_dir = _optional_str(raw_entry, "profile_dir", identity)

        if match_title_regex is not None:
            try:
                re.compile(match_title_regex)
            except re.error as error:
                logger.warning(
                    "scratchpad registry: entry %s has invalid "
                    "match_title_regex %r: %s",
                    identity,
                    match_title_regex,
                    error,
                )
                raise _SkipEntry from error

        if (
            match_title_regex is not None
            and match_wm_class is None
            and profile_dir is None
        ):
            logger.warning(
                "scratchpad registry: entry %s sets match_title_regex "
                "without match_wm_class or profile_dir; a bare title match "
                "is not permitted",
                identity,
            )
            raise _SkipEntry

        match: MatchSpec | None
        if profile_dir is not None:
            # The browser gets a class of its own; match_wm_class is ignored.
            if match_wm_class is not None:
                logger.warning(
                    "scratchpad registry: entry %s sets profile_dir, so its "
                    "match_wm_class %r is ignored; the window is matched by "
                    "qtile-scratchpad-%s",
                    identity,
                    match_wm_class,
                    name,
                )
            command, derived_wm_class = _apply_chromium_profile(
                command, profile_dir, name, identity
            )
            match = MatchSpec(wm_class=derived_wm_class, title_regex=match_title_regex)
        elif match_wm_class is not None or match_title_regex is not None:
            match = MatchSpec(wm_class=match_wm_class, title_regex=match_title_regex)
        else:
            match = None

        return ScratchpadApp(
            name=name,
            command=command,
            key=key,
            label=label,
            icon=icon,
            x=x,
            y=y,
            width=width,
            height=height,
            opacity=opacity,
            on_focus_lost_hide=on_focus_lost_hide,
            warp_pointer=warp_pointer,
            desktop_entry=desktop_entry,
            match=match,
            medium_width=medium_width,
            medium_height=medium_height,
            small_width=small_width,
            small_height=small_height,
        )
    except _SkipEntry:
        return None
    except Exception:
        logger.warning(
            "scratchpad registry: entry %s failed validation with an "
            "unexpected error, skipping",
            identity,
            exc_info=True,
        )
        return None


# ---------------------------------------------------------------------------
# Public loader entrypoint
# ---------------------------------------------------------------------------


def load_scratchpads_from(
    base_path: Path, local_path: Path | None = None
) -> list[ScratchpadApp]:
    """Discover, parse, merge, validate, normalize and derive the scratchpad
    registry from `base_path` (e.g. `scratchpads.toml`) and an optional
    `local_path` override file (e.g. `scratchpads.local.toml`).

    NEVER raises. Any failure degrades to skipping the offending file or
    entry; zero valid entries after the full pipeline falls back to a single
    `BUILTIN_TERM` entry so the shipped terminal dropdown can never
    disappear.
    """
    try:
        merged = load_raw_entries(
            base_path, local_path, table="scratchpad", label="scratchpad registry"
        )

        apps: list[ScratchpadApp] = []
        for index, (raw_entry, source) in enumerate(merged):
            app = _build_entry(raw_entry, source, index)
            if app is not None:
                apps.append(app)

        if not apps:
            logger.warning(
                "scratchpad registry: no valid entries found, falling back "
                "to the built-in terminal"
            )
            return [BUILTIN_TERM]

        return apps
    except Exception:
        # Absolute last-resort guard. Every stage above already catches
        # broadly, but a bug in the loader itself must never take qtile
        # down with it.
        logger.exception("scratchpad registry: unexpected loader failure")
        return [BUILTIN_TERM]


@functools.lru_cache(maxsize=1)
def load_scratchpads() -> list[ScratchpadApp]:
    """Memoized public entrypoint consumers (`modules.groups`,
    `modules.keys`) call to get the scratchpad registry.

    Reads `scratchpads.toml` (committed) and `scratchpads.local.toml`
    (gitignored override) from the repo root, resolved relative to this
    file. `functools.lru_cache(maxsize=1)` ensures the files are read once
    per qtile config load and every consumer sees the identical list.
    Tests target the uncached `load_scratchpads_from(base, local)` instead,
    so this wrapper carries no independently-testable logic of its own.
    """
    repo_root = _SRC_DIR.parent
    base_path = repo_root / "scratchpads.toml"
    local_path = repo_root / "scratchpads.local.toml"
    return load_scratchpads_from(base_path, local_path)


# ---------------------------------------------------------------------------
# Keybind collision helpers (no libqtile import — pure data)
# ---------------------------------------------------------------------------


def leader_is_free(
    taken: set[tuple[frozenset[str], str]], modifiers: list[str], key: str
) -> bool:
    """Whether the `(modifiers, key)` combo is free among already-bound
    top-level keys. Compares `(frozenset(modifiers), key)` tuples so
    modifier order never matters, and a superset/subset of modifiers is
    correctly treated as a different combo (e.g. `[mod] "s"` does not
    collide with `["shift", mod] "s"`)."""
    return (frozenset(modifiers), key) not in taken


def has_entry(entries: list[ScratchpadApp], name: str, binding: str) -> bool:
    """Whether the registry holds an entry called `name`, for a hard-coded
    top-level `binding` (e.g. `mod4+masculine`) that toggles it by name.

    libqtile's `dropdown_toggle` silently does nothing for an unknown name,
    so a local override that disables or renames the entry would leave the
    key dead with nothing in the log. Logs a warning naming the binding when
    the entry is missing, so the caller can skip it diagnosably."""
    if any(entry.name == name for entry in entries):
        return True
    logger.warning(
        "scratchpad registry: %s toggles entry %r, which is not in the "
        "registry; binding skipped",
        binding,
        name,
    )
    return False


def dedupe_chord_keys(entries: list[ScratchpadApp]) -> list[ScratchpadApp]:
    """Drop the chord submapping (`key`) of any entry whose `key` collides
    with an earlier entry's, or whose `key` is the reserved top-level term
    binding (`masculine`). The first-processed entry with a given key wins;
    losers lose only their chord submapping: they keep their `DropDown`, so
    IPC (`qtile cmd-obj ... dropdown_toggle -a <name>`) still toggles them,
    and so does their rofi launcher when `desktop_entry` is true and
    `tools/generate_scratchpad_desktops.py` has written it."""
    seen_keys: set[str] = set()
    result: list[ScratchpadApp] = []
    for entry in entries:
        if entry.key is None:
            result.append(entry)
            continue
        if entry.key == _RESERVED_CHORD_KEY or entry.key in seen_keys:
            logger.warning(
                "scratchpad registry: dropping chord key %r for entry %r "
                "(reserved or already used by another entry)",
                entry.key,
                entry.name,
            )
            result.append(replace(entry, key=None))
            continue
        seen_keys.add(entry.key)
        result.append(entry)
    return result


def build_scratchpad_chord[K, C](
    apps: list[ScratchpadApp],
    taken: set[tuple[frozenset[str], str]],
    modifiers: list[str],
    leader: str,
    *,
    make_key: Callable[..., K],
    make_chord: Callable[..., C],
    make_action: Callable[[str], Any],
) -> C | None:
    """Build the scratchpad leader chord from registry entries.

    Reconciled collision rule: first `leader_is_free` against the already
    bound top-level combos (if taken, no chord is built and the error names
    the leader), then `dedupe_chord_keys` for entry-vs-entry collisions.
    Entries without a `key` get no submapping. Returns `None` when no chord
    should be bound. Key/KeyChord/action factories are injected so this
    stays free of any `libqtile` import."""
    if not leader_is_free(taken, modifiers, leader):
        logger.error(
            "scratchpad registry: chord leader %s+%s is already bound; "
            "scratchpad chord not created (toggle entries from their rofi "
            "launcher or with `qtile cmd-obj -o group scratchpad "
            "-f dropdown_toggle -a <name>`)",
            "+".join(modifiers),
            leader,
        )
        return None
    submappings = [
        make_key(
            [],
            app.key,
            make_action(app.name),
            desc=f"Toggle {app.label or app.name}",
        )
        for app in dedupe_chord_keys(apps)
        if app.key is not None
    ]
    if not submappings:
        return None
    return make_chord(
        modifiers,
        leader,
        submappings,
        name="scratchpad",
        desc="Scratchpad chord: press a sub-key to toggle a dropdown",
    )
