#!/bin/sh
# Wayland screenshots: grim captures, slurp selects a region.
#
#   screenshot.sh region   select a region with slurp
#   screenshot.sh full     capture every output
#
# With satty installed (optional, see docs/setup/ubuntu.md) the capture opens
# in its editor, which saves to the file below and copies with wl-copy on
# request. Without it, the capture is saved and copied to the clipboard.

usage() {
    echo "usage: screenshot.sh region|full" >&2
    exit 2
}

require() {
    for program; do
        if ! command -v "$program" >/dev/null 2>&1; then
            echo "screenshot: $program not found" >&2
            exit 1
        fi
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
file=$dir/screenshot-$(date +%Y-%m-%d_%H-%M-%S).png
mkdir -p "$dir" || exit 1

capture() {
    if [ -n "$geometry" ]; then
        grim -g "$geometry" "$@"
    else
        grim "$@"
    fi
}

if [ -n "$editor" ]; then
    capture -t ppm - | satty --filename - --output-filename "$file" --copy-command wl-copy
else
    capture "$file" && wl-copy --type image/png <"$file"
fi
