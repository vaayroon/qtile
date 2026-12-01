#!/usr/bin/env bash
#
# Run this Qtile config as a nested Wayland compositor in a window of an X11
# session, for testing without logging out. Validates the config with
# `qtile check` BEFORE starting, so a typo never costs you a black screen.
#
# wlroots 0.20 is built with only its drm, libinput and x11 backends
# (docs/setup/ubuntu.md), so the nested compositor runs on the x11 backend and
# needs an X display. Each nested output opens as its own window.
#
# Usage:
#   ./test-nested.sh                 # one output
#   ./test-nested.sh 2               # two outputs, to test the multi-monitor bars
#   CHECK_ONLY=1 ./test-nested.sh    # only validate, do not launch (no X needed)
#
set -euo pipefail

# Anchor every path to the repo root (this script's directory), so it works
# regardless of the current working directory.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG="${ROOT}/src/config.py"
QTILE="${ROOT}/.venv/bin/qtile"

usage() {
    echo "Usage: ./test-nested.sh [outputs]   (outputs: a whole number from 1, default 1)" >&2
    exit 2
}

[[ $# -le 1 ]] || usage
OUTPUTS="${1-1}"
[[ "$OUTPUTS" =~ ^[1-9][0-9]*$ ]] || usage

# --- preconditions --------------------------------------------------------
[[ -x "${QTILE}" ]] || { echo "✗ qtile not found at ${QTILE}: run ./install.sh first" >&2; exit 1; }
[[ -f "${CONFIG}" ]] || { echo "✗ config not found at ${CONFIG}" >&2; exit 1; }

# --- 1. validate the config ----------------------------------------------
echo "→ Validating ${CONFIG} ..."
"${QTILE}" check -c "${CONFIG}"
echo "✓ Config is valid."

[[ "${CHECK_ONLY:-0}" == "1" ]] && { echo "CHECK_ONLY set — not launching."; exit 0; }

# --- 2. launch the nested compositor -------------------------------------
[[ -n "${DISPLAY:-}" ]] || {
    echo "✗ DISPLAY is not set: the nested compositor runs on the wlroots x11 backend, so start it from an X11 session." >&2
    exit 1
}

# Left set, WAYLAND_DISPLAY would make wlroots pick its wayland backend,
# which this wlroots build does not have.
unset WAYLAND_DISPLAY
export WLR_BACKENDS=x11
export WLR_X11_OUTPUTS="${OUTPUTS}"

echo "→ Starting qtile on Wayland, nested in ${DISPLAY} with ${OUTPUTS} output(s) (config: ${CONFIG}) ..."
exec "${QTILE}" start -b wayland -c "${CONFIG}"
