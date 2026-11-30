#!/bin/sh
# Wayland screenshots: grim captures, slurp selects a region.
#
#   screenshot.sh region   select a region with slurp
#   screenshot.sh full     capture every output
#
# With satty installed (optional, see docs/setup/ubuntu.md) the capture opens
# in its editor, which saves to the file below and copies with wl-copy on
# request. Without it, the capture is saved and copied to the clipboard.
# Errors also go to notify-send, as nobody reads stderr from a key binding.

usage() {
    echo "usage: screenshot.sh region|full" >&2
    exit 2
}

fail() {
    echo "screenshot: $1" >&2
    if command -v notify-send >/dev/null 2>&1; then
        notify-send "Screenshot" "$1"
    fi
    exit 1
}

require() {
    for program; do
        command -v "$program" >/dev/null 2>&1 || fail "$program not found"
    done
}

[ "$#" -eq 1 ] || usage
case $1 in
    region) mode=region ;;
    full) mode=full ;;
    *) usage ;;
esac

if command -v satty >/dev/null 2>&1; then
    editor=satty
    require grim
else
    editor=
    require grim wl-copy
fi
[ "$mode" = region ] && require slurp

geometry=
if [ "$mode" = region ]; then
    # Escape in slurp cancels the selection: nothing to capture.
    geometry=$(slurp) || exit 0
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
    if ! capture -t ppm "$capture_file"; then
        rm -f "$capture_file"
        fail "grim could not capture the screen"
    fi
    satty --filename "$capture_file" --output-filename "$file" --copy-command wl-copy
    status=$?
    rm -f "$capture_file"
    exit "$status"
fi

if ! capture "$file"; then
    rm -f "$file"
    fail "grim could not capture the screen"
fi
wl-copy --type image/png <"$file"
