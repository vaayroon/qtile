#!/bin/sh
# Wayland screenshots: grim captures, slurp selects a region.
#
#   screenshot.sh region [COLOUR]   select a region with slurp
#   screenshot.sh full              capture every output
#
# COLOUR is the #RRGGBB of the selection; the key gives the theme's accent.
# Every capture is copied to the clipboard. With satty installed (optional, see
# docs/setup/ubuntu.md) it also opens in its editor, which copies it again after
# each annotation and saves on request. Without satty, or if satty fails, it is
# saved right away.
# Errors also go to notify-send, as nobody reads stderr from a key binding.

usage() {
    echo "usage: screenshot.sh region [#RRGGBB] | full" >&2
    exit 2
}

notify() {
    if command -v notify-send >/dev/null 2>&1; then
        notify-send "$@"
    fi
}

fail() {
    echo "screenshot: $1" >&2
    notify "Screenshot" "$1"
    exit 1
}

require() {
    for program; do
        command -v "$program" >/dev/null 2>&1 || fail "$program not found"
    done
}

colour=
case $#:$1 in
    1:region) mode=region ;;
    2:region)
        mode=region
        colour=$2
        ;;
    1:full) mode=full ;;
    *) usage ;;
esac
case $colour in
    "" | \#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]) ;;
    *) usage ;;
esac

require grim wl-copy
editor=
if command -v satty >/dev/null 2>&1; then
    editor=satty
fi
[ "$mode" = region ] && require slurp

geometry=
if [ "$mode" = region ]; then
    # Escape in slurp cancels the selection: nothing to capture.
    geometry=$(slurp ${colour:+-c "${colour}ff" -s "${colour}33"}) || exit 0
fi

pictures=
if command -v xdg-user-dir >/dev/null 2>&1; then
    pictures=$(xdg-user-dir PICTURES)
fi
[ -n "$pictures" ] || pictures=$HOME/Pictures
dir=$pictures/Screenshots
mkdir -p "$dir" || fail "cannot create $dir"
# Never overwrite: a second capture in the same second gets a suffix.
base=$dir/screenshot-$(date +%Y-%m-%d_%H-%M-%S)
file=$base.png
n=1
while [ -e "$file" ]; do
    file=$base-$n.png
    n=$((n + 1))
done

capture() {
    if [ -n "$geometry" ]; then
        grim -g "$geometry" "$@"
    else
        grim "$@"
    fi
}

if [ -n "$editor" ]; then
    # A file, not a pipe: sh has no pipefail, and satty must not open on a
    # failed capture.
    capture_file=$(mktemp) || fail "cannot create a temporary file"
    # PNG for the clipboard, at the fastest level: the file is temporary.
    if ! capture -l 1 "$capture_file"; then
        rm -f "$capture_file"
        fail "grim could not capture the screen"
    fi
    copied="copied"
    if ! wl-copy --type image/png <"$capture_file"; then
        copied="not copied"
        notify "Screenshot" "The capture could not be copied to the clipboard"
    fi
    satty --filename "$capture_file" --output-filename "$file" \
        --copy-command wl-copy --auto-copy
    status=$?
    # cat, not mv: the temporary file is private and the capture should not be.
    if [ "$status" -ne 0 ] && [ ! -e "$file" ] && ! cat "$capture_file" >"$file"; then
        rm -f "$capture_file" "$file"
        fail "satty failed and the capture could not be saved ($copied)"
    fi
    rm -f "$capture_file"
    [ "$status" -eq 0 ] || fail "satty failed; saved $file ($copied)"
    exit 0
fi

if ! capture "$file"; then
    rm -f "$file"
    fail "grim could not capture the screen"
fi
if wl-copy --type image/png <"$file"; then
    # -e: nothing to act on, so the island does not keep it as pending.
    notify -e "Screenshot saved" "$file (copied)"
else
    notify "Screenshot saved" "$file (not copied)"
    exit 1
fi
