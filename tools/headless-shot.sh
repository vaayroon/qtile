#!/usr/bin/env bash
#
# Run this config in an isolated headless Qtile and save a screenshot of it.
#
# Qtile runs on wlroots' headless backend from a copy of the repo, with its own
# HOME, XDG directories and D-Bus session, so it never touches your session,
# your files or your .env. Widgets that need the network, a sensor or a phone
# are off; turn one on with -e.
#
# Usage: tools/headless-shot.sh [options] OUT.png
#   -r REF        run this git ref instead of the working tree
#   -n OUTPUTS    number of 1920x1080 monitors, HEADLESS-1 and up (default 1)
#   -t THEME      theme to start with; -m picks its mode
#   -m MODE       light or dark (default dark); needs -t
#   -e KEY=VALUE  a .env setting; repeat for more
#   -E KEY=VALUE  a .env setting to add before reloading the config; saves
#                 OUT-before.png first
#   -s TITLE/ARTIST  a fake player with this song playing
#   -a            a sound output at 100% that plays nowhere, for pamixer
#   -c COMMAND    a command to run in the session before the (last) screenshot,
#                 with $QTILE set to the qtile command
#
# SETTLE is the seconds to wait for the bar to draw (default 2).
# HEADLESS_PLAYER is the fake player's name on the bus, such as brave (default fake);
# HEADLESS_LENGTH is the length of its song in seconds (default 258, 0: none);
# HEADLESS_COVER is its cover, the full path of a file or a URL.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HELPERS="$ROOT/tools/headless"
QTILE="$ROOT/.venv/bin/qtile"
SETTLE="${SETTLE:-2}"

usage() {
    sed -n 's/^# \{0,1\}//; /^Usage:/,/^HEADLESS_COVER/p' "${BASH_SOURCE[0]}" >&2
    exit 2
}

REF="" OUTPUTS=1 THEME="" MODE="" SONG="" COMMAND="" AUDIO=""
SETTINGS=() RELOAD_SETTINGS=()
while getopts ":r:n:t:m:e:E:s:ac:" option; do
    case "$option" in
        r) REF="$OPTARG" ;;
        n) OUTPUTS="$OPTARG" ;;
        t) THEME="$OPTARG" ;;
        m) MODE="$OPTARG" ;;
        e) SETTINGS+=("$OPTARG") ;;
        E) RELOAD_SETTINGS+=("$OPTARG") ;;
        s) SONG="$OPTARG" ;;
        a) AUDIO=1 ;;
        c) COMMAND="$OPTARG" ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $# -eq 1 && "$OUTPUTS" =~ ^[1-9][0-9]*$ && "$MODE" =~ ^(light|dark)?$ ]] || usage
[[ -z "$MODE" || -n "$THEME" ]] || usage
OUT="$1"

[[ -x "$QTILE" ]] || { echo "✗ qtile not found at $QTILE: run ./install.sh first" >&2; exit 1; }
for tool in dbus-daemon grim wlr-randr; do
    command -v "$tool" >/dev/null || { echo "✗ $tool is not installed" >&2; exit 1; }
done

TMP="$(mktemp -d)"
PIDS=()
cleanup() {
    local status=$? pid
    trap - EXIT
    if [[ $status -ne 0 && -s "$TMP/qtile.log" ]]; then
        echo "✗ Failed; the end of Qtile's log:" >&2
        tail -30 "$TMP/qtile.log" >&2
    fi
    for pid in "${PIDS[@]}"; do
        kill "$pid" 2>/dev/null || continue
        # A Qtile whose event loop is stuck never handles the signal.
        wait_for 3 exited "$pid" || kill -KILL "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    done
    rm -rf "$TMP"
    exit "$status"
}
exited() { ! kill -0 "$1"; }
# wait_for SECONDS COMMAND...: retry until the command succeeds.
wait_for() {
    local deadline=$((SECONDS + $1))
    shift
    until "$@" >/dev/null 2>&1; do
        ((SECONDS <= deadline)) || return 1
        sleep 0.1
    done
}
trap cleanup EXIT

# --- the copy of the config -----------------------------------------------
COPY="$TMP/repo"
mkdir -p "$COPY" "$TMP"/{home,config,data,cache,state/qtile}
mkdir -m 700 "$TMP/run"
cd "$ROOT"
if [[ -n "$REF" ]]; then
    git archive "$REF" | tar -x -C "$COPY"
else
    # Tracked and new files; a deleted one is still listed. .env is ignored.
    git ls-files -co --exclude-standard -z | while IFS= read -r -d '' path; do
        if [[ -e "$path" ]]; then printf '%s\0' "$path"; fi
    done | tar -c --null -T - | tar -x -C "$COPY"
fi
cd "$OLDPWD"
printf '%s\n' "${SETTINGS[@]}" > "$COPY/.env"
if [[ -n "$THEME" ]]; then
    # Qtile would fall back to its default theme and the shot would mislead.
    THEME_FILE="$COPY/themes/$THEME.toml"
    MODE="${MODE:-dark}"
    [[ -f "$THEME_FILE" ]] || { echo "✗ no theme $THEME in themes/" >&2; exit 1; }
    grep -q "^\[$MODE\]" "$THEME_FILE" || { echo "✗ $THEME has no $MODE mode" >&2; exit 1; }
    printf '{"theme": "%s", "mode": "%s"}' "$THEME" "$MODE" > "$TMP/state/qtile/theme.json"
fi

# --- the isolated session -------------------------------------------------
# The installed fonts and icon themes, which Qtile only reads.
for shared in fonts icons; do
    source_dir="${XDG_DATA_HOME:-$HOME/.local/share}/$shared"
    if [[ -d "$source_dir" ]]; then ln -s "$source_dir" "$TMP/data/$shared"; fi
done
# A running Qtile exports its .env to every program it starts, this one too.
for name in $(compgen -v QTILE_); do unset "$name"; done
export QTILE
unset WAYLAND_DISPLAY DISPLAY PULSE_SERVER PIPEWIRE_REMOTE PIPEWIRE_RUNTIME_DIR
export HOME="$TMP/home" XDG_RUNTIME_DIR="$TMP/run"
export XDG_CONFIG_HOME="$TMP/config" XDG_DATA_HOME="$TMP/data"
export XDG_CACHE_HOME="$TMP/cache" XDG_STATE_HOME="$TMP/state"
export QTILE_AUTOSTART_PATH=/bin/true
export QTILE_WIDGET_UPDATES=0 QTILE_WIDGET_CRYPTO=0 QTILE_WIDGET_THERMAL=0
export QTILE_WIDGET_NVIDIA=0 QTILE_WIDGET_PHONE_MIRROR=0
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS="$OUTPUTS"
export WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1
export PATH="$HELPERS/bin:$PATH"

export DBUS_SESSION_BUS_ADDRESS="unix:path=$TMP/run/bus"
dbus-daemon --config-file="$HELPERS/session.conf" --nofork \
    --address="$DBUS_SESSION_BUS_ADDRESS" > "$TMP/dbus.log" 2>&1 &
PIDS+=($!)
wait_for 5 test -e "$TMP/run/bus" || { echo "✗ dbus-daemon did not start" >&2; cat "$TMP/dbus.log" >&2; exit 1; }

if [[ -n "$SONG" ]]; then
    "$ROOT/.venv/bin/python" "$HELPERS/player.py" "${SONG%%/*}" "${SONG#*/}" > "$TMP/player.log" 2>&1 &
    PIDS+=($!)
    wait_for 5 grep -q ready "$TMP/player.log" || { echo "✗ the fake player did not start" >&2; cat "$TMP/player.log" >&2; exit 1; }
fi

if [[ -n "$AUDIO" ]]; then
    pipewire -c "$HELPERS/audio.conf" > "$TMP/audio.log" 2>&1 &
    PIDS+=($!)
    wait_for 5 test -e "$TMP/run/pulse/native" || { echo "✗ the test sound output did not start" >&2; cat "$TMP/audio.log" >&2; exit 1; }
fi

PYTHONPATH="$HELPERS/site" "$QTILE" start -b wayland -c "$COPY/src/config.py" > "$TMP/qtile.log" 2>&1 &
PIDS=($! "${PIDS[@]}")
socket() { compgen -G "$TMP/run/wayland-*[0-9]"; }
started() { socket || ! kill -0 "${PIDS[0]}"; }
if ! wait_for 20 started || ! socket >/dev/null; then
    echo "✗ Qtile did not start" >&2
    exit 1
fi
WAYLAND_DISPLAY="$(basename "$(socket | head -1)")"
export WAYLAND_DISPLAY

shot() {
    sleep "$SETTLE"
    grim "$1"
    echo "→ $1"
}

wait_for 10 timeout 5 "$QTILE" cmd-obj -o root -f status || { echo "✗ Qtile does not answer" >&2; exit 1; }
# Side by side, in one call: a resized monitor keeps its position, so it would
# overlap the next one.
layout=() x=0
for output in $(wlr-randr | grep -oE '^HEADLESS-[0-9]+' | sort -V); do
    layout+=(--output "$output" --custom-mode 1920x1080 --pos "$x,0")
    x=$((x + 1920))
done
wlr-randr "${layout[@]}"
if [[ ${#RELOAD_SETTINGS[@]} -gt 0 ]]; then
    shot "${OUT%.png}-before.png"
    printf '%s\n' "${RELOAD_SETTINGS[@]}" >> "$COPY/.env"
    timeout 20 "$QTILE" cmd-obj -o root -f reload_config
fi
if [[ -n "$COMMAND" ]]; then
    sleep "$SETTLE"
    bash -c "$COMMAND"
fi
shot "$OUT"

# Qtile keeps running on most errors, so say what it logged, without the two
# lines every start prints.
grep -hE 'WARNING|ERROR|Traceback|^[A-Za-z.]+(Error|Exception):' \
    "$TMP/qtile.log" "$TMP/data/qtile/qtile.log" 2>/dev/null |
    grep -vE 'Starting Qtile|audible bell' | sort -u || true
