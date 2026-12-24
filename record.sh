#!/bin/sh
# Wayland screen recording of a selected region: slurp selects, wf-recorder
# records without sound.
#
#   record.sh [COLOUR]   start a recording, or stop the running one
#
# COLOUR is the #RRGGBB of the selection; the key gives the theme's accent.
# The video goes to Recordings in the XDG Videos folder and its path is copied to
# the clipboard. The NVIDIA encoder is tried first; it refuses very small regions
# and other GPUs do not have it, so libx264 takes over when it cannot start.
# Errors also go to notify-send, as nobody reads stderr from a key binding.

notify() {
    if command -v notify-send >/dev/null 2>&1; then
        notify-send "$@"
    fi
}

fail() {
    echo "record: $1" >&2
    notify "Recording" "$1"
    exit 1
}

usage() {
    echo "usage: record.sh [#RRGGBB]" >&2
    exit 2
}

[ "$#" -le 1 ] || usage
colour=${1:-}
case $colour in
    "" | \#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]) ;;
    *) usage ;;
esac
for program in wf-recorder slurp wl-copy flock; do
    command -v "$program" >/dev/null 2>&1 || fail "$program not found"
done
[ -n "${XDG_RUNTIME_DIR:-}" ] || fail "XDG_RUNTIME_DIR is not set"

# The lock is held from the selection to the end of the recording. wf-recorder
# inherits it, so the key still stops a recorder whose script was killed, and the
# kernel drops it once both are gone, so a stale pid is never signalled.
pid_file=$XDG_RUNTIME_DIR/qtile-record.pid
exec 9>"$XDG_RUNTIME_DIR/qtile-record.lock"
if ! flock -n 9; then
    # No pid yet means the region is still being selected: nothing to stop.
    if [ -s "$pid_file" ]; then
        kill -INT "$(cat "$pid_file")"
    fi
    exit 0
fi
rm -f "$pid_file"

# Shown during the selection, so that it is gone from the video.
# -e: nothing to act on later, so the island does not keep it as pending.
notify -e -t 2000 "Recording" "Select a region. Press the same keys again to stop."
# Escape in slurp cancels the selection: nothing to record.
geometry=$(slurp ${colour:+-c "${colour}ff" -s "${colour}33"}) || exit 0

videos=
if command -v xdg-user-dir >/dev/null 2>&1; then
    videos=$(xdg-user-dir VIDEOS)
fi
[ -n "$videos" ] || videos=$HOME/Videos
dir=$videos/Recordings
mkdir -p "$dir" || fail "cannot create $dir"
file=$dir/recording-$(date +%Y-%m-%d_%H-%M-%S).mp4

record() {
    wf-recorder -g "$geometry" -c "$1" -x yuv420p -f "$file" &
    echo "$!" >"$pid_file"
    wait "$!"
    status=$?
    rm -f "$pid_file"
    return "$status"
}

title="Recording saved"
if ! record h264_nvenc; then
    # A file means the encoder did start: keep it instead of recording again.
    if [ -s "$file" ] || ! record libx264; then
        title="Recording ended with an error, it may not play"
    fi
fi
[ -s "$file" ] || fail "wf-recorder could not record the region"

exec 9>&-
if printf '%s' "$file" | wl-copy; then
    if [ "$title" = "Recording saved" ]; then
        notify -e "$title" "$file (path copied)"
    else
        notify "$title" "$file (path copied)"
    fi
else
    notify "$title" "$file (path not copied)"
fi
