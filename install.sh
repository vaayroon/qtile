#!/usr/bin/env bash
#
# install.sh — Bootstrap this Qtile configuration.
#
# Syncs the virtual environment from uv.lock (it installs exactly what the lock
# pins and prunes unlocked packages, except the seed tools uv leaves in place),
# compiles Qtile's Wayland backend into it against the wlroots 0.20 headers,
# sets up the .env file, registers a Wayland session entry so your display
# manager can launch Qtile from this repo's venv, and installs the portal config
# apps need for screen sharing and the notification timeouts. With --system-packages it
# first installs the apt packages listed in packages/apt.txt. For the current
# user, --nerd-font installs the Nerd Font TreeTab and the scratchpad terminal
# use, --fonts the bar's Inter and JetBrains Mono, and --desktop-themes the
# MacTahoe themes the theme files name.
#
# Requires uv (https://docs.astral.sh/uv/). It is never installed from here.
# Re-runnable: .env is preserved and the venv is converged to uv.lock on every
# run. --force rebuilds the venv: the old one is moved to .venv.bak first and
# restored if the new sync fails, so you are never left without a venv.

set -euo pipefail

# --- Paths --------------------------------------------------------------------
# Resolve the repo root from this script's location so the generated paths are
# always absolute and correct, regardless of where the script is invoked from.
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${REPO_DIR}/.venv"
CONFIG_PY="${REPO_DIR}/src/config.py"
QTILE_BIN="${VENV_DIR}/bin/qtile"
BACKUP_DIR="${VENV_DIR}.bak"
APT_PACKAGES_FILE="${REPO_DIR}/packages/apt.txt"

# The bar, the layouts and the scratchpad terminal use this font. Bumping the
# release means updating the URL and its SHA-256 together (the GitHub release
# API lists each asset's digest).
NERD_FONT_NAME="CaskaydiaCove Nerd Font"
NERD_FONT_URL="https://github.com/ryanoasis/nerd-fonts/releases/download/v3.5.1/CascadiaCode.tar.xz"
NERD_FONT_SHA256="ae598e9401e2846aa3ee364513715de0490b844a4b54f0768991f45f23aa8369"
FONTS_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}/fonts"
NERD_FONT_DIR="${FONTS_HOME}/CaskaydiaCove-NerdFont"
# The bar and the desktop themes use Inter; terminals can use JetBrains Mono.
# Both ship their releases as zips. Each URL and its SHA-256 change together.
INTER_URL="https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip"
INTER_SHA256="9883fdd4a49d4fb66bd8177ba6625ef9a64aa45899767dde3d36aa425756b11e"
JETBRAINS_MONO_URL="https://github.com/JetBrains/JetBrainsMono/releases/download/v2.304/JetBrainsMono-2.304.zip"
JETBRAINS_MONO_SHA256="6f6376c6ed2960ea8a963cd7387ec9d76e3f629125bc33d1fdcd7eb7012f7bbf"
# The MacTahoe GTK, icon, cursor and Kvantum themes the themes/*.toml files
# name, by vinceliuice. No release ships the blue-nord and purple GTK variants,
# so these are the source archives of pinned commits. GitHub generates them
# and does not promise stable bytes: on a checksum mismatch, download the same
# URL, check the commit is unchanged and update the SHA-256.
MACTAHOE_GTK_URL="https://github.com/vinceliuice/MacTahoe-gtk-theme/archive/1e45e19f510edb8cde18fa84d6cd5319f60b086b.tar.gz"
MACTAHOE_GTK_SHA256="8cc38bb4e19a9dcf6246f43e1210c949c691e00f692ff162a1cff743e409f589"
MACTAHOE_ICONS_URL="https://github.com/vinceliuice/MacTahoe-icon-theme/archive/839848b9a8a38a92a6936e30c4abe35cc6f2546d.tar.gz"
MACTAHOE_ICONS_SHA256="00cb36a3883e40687ade9f57a0c1dd3e14fda84b73efc69aa86e2be67f32ab0a"
MACTAHOE_KDE_URL="https://github.com/vinceliuice/MacTahoe-kde/archive/cbf6a1f71b591d143184855d62f6272ce533e7c3.tar.gz"
MACTAHOE_KDE_SHA256="b8b427a036438100faeaf2204cde3e5b4e09efc1a06e7b620a072167bd6b4256"
# Where the Wayland session entry is written. QTILE_SESSION_FILE overrides it
# (an empty value keeps the default); the tests use it to write to a temp dir.
DEFAULT_SESSION_FILE="/usr/share/wayland-sessions/qtile-venv.desktop"
SESSION_FILE="${QTILE_SESSION_FILE:-$DEFAULT_SESSION_FILE}"
# Earlier installs registered an X11 entry, qtile-venv.desktop, in the xsessions
# directory that sits next to wayland-sessions (/usr/share/xsessions by
# default). This config no longer runs on X11, so the run reports that entry if
# it is still there. Only an entry inside a wayland-sessions directory has such
# a sibling; for any other custom path there is nothing to look for.
LEGACY_XSESSION_FILE=""
session_dir="$(dirname "$SESSION_FILE")"
if [[ "${session_dir##*/}" == wayland-sessions ]]; then
    LEGACY_XSESSION_FILE="$(dirname "$session_dir")/xsessions/qtile-venv.desktop"
fi

# The login session runs from this venv, so it must be built on the distro
# interpreter. uv's python-preference = "only-system" still accepts ANY non-uv
# Python found on PATH (Homebrew, pyenv shims...), so name the interpreter
# explicitly instead of relying on PATH.
DEFAULT_PYTHON="/usr/bin/python3.14"
PYTHON="${PYTHON:-$DEFAULT_PYTHON}"

# Qtile 0.37 needs wlroots 0.20, which Ubuntu 26.04 does not package: it is
# built from source into /usr/local (docs/setup/ubuntu.md). Qtile's ffi build
# reads the headers from QTILE_WLROOTS_PATH; an empty value keeps the default.
DEFAULT_WLROOTS_PATH="/usr/local/include/wlroots-0.20"
export QTILE_WLROOTS_PATH="${QTILE_WLROOTS_PATH:-$DEFAULT_WLROOTS_PATH}"
FFI_BUILDER="${REPO_DIR}/tools/build_wayland_ffi.py"

# --- Options ------------------------------------------------------------------
INSTALL_DEV=false
FORCE=false
SKIP_SESSION=false
SYSTEM_PACKAGES=false
NERD_FONT=false
FONTS=false
DESKTOP_THEMES=false

usage() {
    cat <<EOF
Usage: ./install.sh [options]

Options:
  --system-packages  First install the apt packages in packages/apt.txt (needs sudo,
                     apt only; the names target Ubuntu 26.04)
  --nerd-font        Also install ${NERD_FONT_NAME} into ~/.local/share/fonts
                     (pinned release, checksum verified; skipped if already installed)
  --fonts            Also install Inter and JetBrains Mono into ~/.local/share/fonts
                     (pinned releases, checksums verified; each skipped if already installed)
  --desktop-themes   Also install the MacTahoe GTK, icon, cursor and Kvantum themes the
                     themes use, for your user (pinned, checksums verified; never sudo:
                     stops first when a build tool from packages/apt.txt is missing)
  --dev              Also install dev tools (ruff, mypy, pytest, pre-commit); without it they are removed
  --force            Recreate the virtual environment (the old one is kept as .venv.bak
                     during the sync and restored if it fails)
  --skip-session     Do not write the Wayland session entry (writing it may need sudo)
  -h, --help         Show this help

Environment:
  PYTHON               Python interpreter uv uses for the venv (default: ${DEFAULT_PYTHON})
  QTILE_WLROOTS_PATH   wlroots 0.20 headers the Wayland backend is compiled against;
                       empty uses the default (default: ${DEFAULT_WLROOTS_PATH})
  QTILE_SESSION_FILE   Path of the Wayland session entry; empty uses the default
                       (default: ${DEFAULT_SESSION_FILE}).
                       Its directory must already exist (the run fails otherwise);
                       sudo writes the entry when the existing file (or, for a
                       new entry, that directory) is not writable
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --system-packages) SYSTEM_PACKAGES=true ;;
        --nerd-font) NERD_FONT=true ;;
        --fonts) FONTS=true ;;
        --desktop-themes) DESKTOP_THEMES=true ;;
        --dev) INSTALL_DEV=true ;;
        --force) FORCE=true ;;
        --skip-session) SKIP_SESSION=true ;;
        --skip-xsession)
            echo "--skip-xsession was renamed to --skip-session: the session entry is a Wayland one now." >&2
            exit 1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
    esac
    shift
done

# Like --skip-xsession: the caller chose that destination on purpose (often to
# avoid a system file), so stop instead of writing to the default one.
if [[ -n "${QTILE_XSESSION_FILE:-}" ]]; then
    echo "QTILE_XSESSION_FILE was renamed to QTILE_SESSION_FILE: the session entry is a Wayland one now." >&2
    exit 1
fi

# --- Helpers ------------------------------------------------------------------
log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

BACKUP_MADE=false

# Abort the venv step. When --force moved the old venv aside, put it back first
# so a failed sync never leaves the login session without a working venv.
rollback_and_die() {
    local msg="$1"
    if [[ "$BACKUP_MADE" == true ]]; then
        rm -rf "$VENV_DIR"
        mv "$BACKUP_DIR" "$VENV_DIR"
        BACKUP_MADE=false
        msg+=$'\nThe previous virtual environment was restored.'
    fi
    die "$msg"
}

# Fail unless the venv was built from the interpreter we asked for: pyvenv.cfg
# records the directory of the interpreter as "home = <dir>". A symlinked
# interpreter (Homebrew, pyenv) may be recorded as its resolved directory.
verify_venv_interpreter() {
    local cfg="${VENV_DIR}/pyvenv.cfg" line home="" python_path
    [[ -f "$cfg" ]] || rollback_and_die "uv sync finished but ${cfg} is missing."
    while IFS= read -r line; do
        if [[ "$line" =~ ^home[[:space:]]*=[[:space:]]*(.*)$ ]]; then
            home="${BASH_REMATCH[1]}"
            break
        fi
    done < "$cfg"
    python_path="$(command -v "$PYTHON")"
    if [[ "$home" != "$(dirname "$python_path")" \
        && "$home" != "$(dirname "$(readlink -f "$python_path")")" ]]; then
        rollback_and_die "${cfg} says the venv was built from '${home}', not from ${PYTHON} (${python_path}). Fix PYTHON= or your PATH, then re-run with --force."
    fi
}

# Print the package names in packages/apt.txt, one per line: everything after
# a `#` is a comment and blank lines are skipped.
read_package_list() {
    local line words
    while IFS= read -r line || [[ -n "$line" ]]; do
        read -ra words <<< "${line%%#*}"
        if (( ${#words[@]} )); then
            printf '%s\n' "${words[@]}"
        fi
    done < "$APT_PACKAGES_FILE"
}

# --- 0. System packages (opt-in) ----------------------------------------------
# Runs before the preconditions so it can provide the interpreter they check.
# Without --system-packages, apt is never touched.
if [[ "$SYSTEM_PACKAGES" == true ]]; then
    command -v apt-get >/dev/null 2>&1 \
        || die "--system-packages needs apt-get (the list targets Ubuntu 26.04). Install the packages in ${APT_PACKAGES_FILE} with your package manager, then re-run without it."
    [[ -f "$APT_PACKAGES_FILE" ]] \
        || die "${APT_PACKAGES_FILE} not found. Restore it with: git checkout -- packages/apt.txt"
    mapfile -t packages < <(read_package_list)
    (( ${#packages[@]} )) || die "${APT_PACKAGES_FILE} lists no packages."

    log "Installing ${#packages[@]} system packages from packages/apt.txt (needs sudo)"
    sudo apt-get update \
        || die "apt-get update failed; nothing else was changed."
    # No -y: apt shows what it will install and asks first.
    sudo apt-get install -- "${packages[@]}" \
        || die "apt-get install failed; the venv, .env and session entries were not touched."
fi

# --- Preconditions ------------------------------------------------------------
command -v uv >/dev/null 2>&1 \
    || die "uv not found. Install it, open a new shell, then re-run ./install.sh:
    curl -LsSf https://astral.sh/uv/install.sh | sh
Other methods: https://docs.astral.sh/uv/getting-started/installation/"

command -v "$PYTHON" >/dev/null 2>&1 \
    || die "$PYTHON not found. Install Python 3.14+ or set PYTHON=<interpreter>."

[[ -f "${REPO_DIR}/uv.lock" ]] \
    || die "uv.lock not found in ${REPO_DIR}. Restore it with: git checkout -- uv.lock"

# --- 1. Virtual environment and dependencies ----------------------------------
# uv sync is exact for the lock: it installs what uv.lock pins and prunes other
# packages (dev tools included, unless --dev is passed). It leaves the seed
# tools of the venv (pip, setuptools) alone.
#
# --force moves the old venv aside instead of deleting it. Do NOT sync into a
# temp dir and rename it afterwards: venv scripts embed absolute shebangs.
if [[ "$FORCE" == true && -d "$VENV_DIR" ]]; then
    [[ ! -e "$BACKUP_DIR" ]] \
        || die "${BACKUP_DIR} already exists (left over from an interrupted --force?). Inspect or remove it, then re-run."
    log "Moving the existing virtual environment to ${BACKUP_DIR} (--force)"
    mv "$VENV_DIR" "$BACKUP_DIR"
    BACKUP_MADE=true
    trap 'rollback_and_die "Interrupted."' INT TERM
fi

sync_args=(sync --locked)
if [[ "$INSTALL_DEV" == true ]]; then
    log "Syncing ${VENV_DIR} from uv.lock (runtime + dev)"
else
    sync_args+=(--no-dev)
    log "Syncing ${VENV_DIR} from uv.lock (runtime only)"
fi
sync_args+=(--project "$REPO_DIR" --python "$PYTHON")
if ! UV_PROJECT_ENVIRONMENT="$VENV_DIR" uv "${sync_args[@]}"; then
    rollback_and_die "uv sync failed; .env and the session entries were not touched."
fi

[[ -x "$QTILE_BIN" ]] || rollback_and_die "uv sync finished but ${QTILE_BIN} is missing."
verify_venv_interpreter

# The wheel ships the Wayland backend uncompiled, and a sync that reinstalls
# Qtile drops the compiled one, so build it on every run. Still part of the venv
# step: with --force, a failure here restores the old venv too.
# The builder checks the headers itself and says what is missing.
log "Compiling Qtile's Wayland backend against ${QTILE_WLROOTS_PATH}"
"${VENV_DIR}/bin/python" "$FFI_BUILDER" \
    || rollback_and_die "Could not compile the Wayland backend; .env and the session entries were not touched. Check the wlroots build in docs/setup/ubuntu.md and the packages in packages/apt.txt, then re-run: QTILE_WLROOTS_PATH=${QTILE_WLROOTS_PATH} ${VENV_DIR}/bin/python ${FFI_BUILDER}"

if [[ "$BACKUP_MADE" == true ]]; then
    trap - INT TERM
    rm -rf "$BACKUP_DIR"
    BACKUP_MADE=false
fi

# --- 2. Environment file ------------------------------------------------------
if [[ -f "${REPO_DIR}/.env" ]]; then
    log ".env already exists — leaving it untouched"
else
    log "Creating .env from .env.example"
    cp "${REPO_DIR}/.env.example" "${REPO_DIR}/.env"
    warn "Edit .env to set your monitor order and phone mirror paths."
fi

# --- 3. Wayland session entry -------------------------------------------------
if [[ "$SKIP_SESSION" == true ]]; then
    log "Skipping Wayland session entry (--skip-session)"
else
    log "Registering Wayland session entry at ${SESSION_FILE}"

    # Path= sets a sane working directory for the session (the display manager
    # would otherwise launch from $HOME). settings.py resolves .env from its own
    # location, so the working directory does not affect configuration loading.
    # DesktopNames must not include GNOME: xdg-desktop-portal would then try
    # xdg-desktop-portal-gnome, which cannot start outside GNOME Shell, and
    # GTK apps and browsers wait about 25 s for it at every launch.
    desktop_entry="$(cat <<EOF
[Desktop Entry]
Name=Qtile (Wayland)
Comment=Qtile Wayland Session
Type=Application
Keywords=wm;tiling
DesktopNames=qtile
Path=${REPO_DIR}
Exec=${QTILE_BIN} start -b wayland -c ${CONFIG_PY}
EOF
)"

    # Overwriting an existing entry truncates it in place, which needs write
    # access to the file (an earlier sudo run may have left it owned by root);
    # only a new entry needs write access to the directory.
    session_target="$SESSION_FILE"
    [[ -e "$SESSION_FILE" ]] || session_target="$(dirname "$SESSION_FILE")"
    if [[ -w "$session_target" ]]; then
        printf '%s\n' "$desktop_entry" > "$SESSION_FILE"
    else
        warn "Writing ${SESSION_FILE} requires sudo."
        printf '%s\n' "$desktop_entry" | sudo tee "$SESSION_FILE" >/dev/null
    fi
fi
# Reported, never removed: it is a system file, and deleting it needs sudo.
# %q quotes the path so the printed command is safe to paste as is.
if [[ -n "$LEGACY_XSESSION_FILE" && -e "$LEGACY_XSESSION_FILE" ]]; then
    warn "An X session entry from an earlier install is still at ${LEGACY_XSESSION_FILE}; this config no longer runs on X11. Remove it: sudo rm $(printf '%q' "$LEGACY_XSESSION_FILE")"
fi

# --- 3b. Per-user config files -----------------------------------------------
# Copies a config file from the repo to the user's config directory. Per user,
# so no sudo, and a failure only warns: the session works without it, and the
# copy can be redone. Whatever already sits at the target (the user's own edit,
# a symlink, a directory) is kept.
#   $1 source file   $2 target path   $3 what it is (for the log)
#   $4 who needs it, as the start of a sentence ("Screen sharing needs")
install_user_config() {
    local source="$1" target="$2" what="$3" need="$4" tmp
    local relative="${source#"${REPO_DIR}/"}"
    # %q: the printed commands stay safe to paste when a path has spaces.
    local copy_hint
    copy_hint="cp $(printf '%q' "$source") $(printf '%q' "$target")"
    if [[ ! -e "$target" && ! -L "$target" ]]; then
        log "Installing the ${what} at ${target}"
        # Copied under a temporary name and renamed, so a failed copy never
        # leaves a partial file that the next run would take for the user's
        # own edit. The tools' own errors stay on stderr, so the reason shows
        # next to the warning. mv -T: never move into a directory that
        # appeared there meanwhile.
        tmp="${target}.new.$$"
        if ! { mkdir -p "$(dirname "$target")" \
                && cp "$source" "$tmp" \
                && mv -T "$tmp" "$target"; }; then
            rm -f "$tmp" 2>/dev/null || true
            warn "Could not write ${target}; ${need,} it. Copy it yourself: ${copy_hint}"
        fi
    elif [[ ! -f "$target" || ! -r "$target" ]]; then
        warn "${target} exists but is not a readable file; kept it. ${need} a readable file there: move it away, then re-run ./install.sh."
    elif [[ "$(<"$target")" != "$(<"$source")" ]]; then
        warn "${target} differs from ${relative}; kept it. Compare them: diff $(printf '%q' "$source") $(printf '%q' "$target")"
    fi
}

CONFIG_HOME="${XDG_CONFIG_HOME:-${HOME}/.config}"

# xdg-desktop-portal picks its backends from <desktop>-portals.conf, and the
# wlr backend does not declare itself for qtile, so without this file apps get
# no screen sharing.
install_user_config "${REPO_DIR}/src/assets/portals/qtile-portals.conf" \
    "${CONFIG_HOME}/xdg-desktop-portal/qtile-portals.conf" \
    "screen-sharing portal config" "Screen sharing needs"

# The shipped mako config includes the colours tools/theme.py writes, and mako
# does not start when a file it includes is missing: start with an empty one.
# A file a theme switch already wrote is kept. mako's include takes only ~/ or
# absolute paths, so this file stays in ~/.config even with XDG_CONFIG_HOME.
MAKO_THEME="${HOME}/.config/mako/qtile-theme"
if [[ ! -e "$MAKO_THEME" && ! -L "$MAKO_THEME" ]]; then
    { mkdir -p "$(dirname "$MAKO_THEME")" && : > "$MAKO_THEME"; } \
        || warn "Could not write ${MAKO_THEME}; mako does not start until it exists. Create it: touch $(printf '%q' "$MAKO_THEME")"
fi

# mako, started by autostart.sh, keeps every notification until it is clicked
# unless this file gives it a timeout.
install_user_config "${REPO_DIR}/src/assets/mako/config" \
    "${CONFIG_HOME}/mako/config" \
    "notification config" "Notification timeouts need"

# --- 4. Rofi launcher entries -------------------------------------------------
# One .desktop file per scratchpad entry with desktop_entry = true, so each can
# be toggled from `rofi -show drun`. The generator also removes the launchers
# it wrote for entries that are gone. A failure only warns: the window manager
# works without them, and the command can be re-run on its own.
SCRATCHPAD_TOGGLE="${REPO_DIR}/src/assets/scratchpad/scratchpad-toggle.sh"
DESKTOP_GENERATOR="${REPO_DIR}/tools/generate_scratchpad_desktops.py"

log "Registering rofi launcher entries for the scratchpads"
chmod +x "$SCRATCHPAD_TOGGLE" 2>/dev/null || true
"${VENV_DIR}/bin/python" "$DESKTOP_GENERATOR" \
    || warn "Could not write the rofi launchers. Re-run: ${VENV_DIR}/bin/python ${DESKTOP_GENERATOR}"

# --- 5. Fonts (opt-in) --------------------------------------------------------
# Each font: download the pinned archive, refuse it unless the checksum
# matches, and unpack it into a temp dir next to the target first, so a failed
# download or extraction never leaves a half-installed font behind and the
# final mv is an atomic rename on the same filesystem. No sudo: fonts are per
# user. A font fontconfig already knows is skipped.
CLEANUP=()
# Set while MacTahoe's GTK installer may have replaced the switcher app (see
# step 6): the folder where the copies you had are saved.
SWITCHER_SAVED=""
on_exit() {
    [[ -z "$SWITCHER_SAVED" ]] || restore_switcher
    rm -rf "${CLEANUP[@]}"
}
trap on_exit EXIT
# Without these, a Ctrl-C or kill could end bash without running on_exit.
trap 'exit 130' INT
trap 'exit 143' TERM

# Dies naming the first tool the option needs that is missing.
#   $1 option   $2... tools
need_tools() {
    local option="$1" tool
    shift
    for tool in "$@"; do
        command -v "$tool" >/dev/null 2>&1 \
            || die "${option} needs ${tool} (see packages/apt.txt)."
    done
}

# Downloads over https only and dies unless the SHA-256 matches.
#   $1 what it is (for messages)   $2 URL   $3 SHA-256   $4 output file
#   $5 what a failure leaves, for its message (default: "<what> was not installed")
download_verified() {
    local name="$1" url="$2" sha="$3" out="$4" outcome="${5:-$1 was not installed}"
    log "Downloading ${name} from ${url}"
    curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 30 \
        --max-time 600 -o "$out" "$url" \
        || die "Could not download ${url}; ${outcome}."
    printf '%s  %s\n' "$sha" "$out" | sha256sum --check --status \
        || die "Checksum mismatch for ${url}; ${outcome}."
}

#   $1 option   $2 family name (as fc-list knows it)   $3 URL   $4 SHA-256
#   $5 target directory   $6 font files to keep, as a find -path pattern
#      inside the archive; empty keeps the whole archive
#   $7 what a failure leaves, for its messages (default: "<name> was not installed")
install_font() {
    local option="$1" name="$2" url="$3" sha="$4" dir="$5" files="$6" tmp
    local outcome="${7:-$2 was not installed}"
    if [[ -n "$(fc-list "$name" family)" ]]; then
        log "${name} is already installed — skipping (${option})"
        return 0
    fi
    mkdir -p "$(dirname "$dir")"
    tmp="$(mktemp -d "$(dirname "$dir")/.font.XXXXXX")"
    CLEANUP+=("$tmp")

    download_verified "$name" "$url" "$sha" "${tmp}/archive" "$outcome"
    mkdir "${tmp}/unpacked" "${tmp}/font"
    case "$url" in
        *.zip) unzip -q "${tmp}/archive" -d "${tmp}/unpacked" ;;
        *) tar -xf "${tmp}/archive" -C "${tmp}/unpacked" ;;
    esac || die "Could not unpack the ${name} archive; ${outcome}."
    if [[ -z "$files" ]]; then
        rm -rf "${tmp}/font"
        mv "${tmp}/unpacked" "${tmp}/font"
    else
        find "${tmp}/unpacked" -type f -path "$files" -exec cp -t "${tmp}/font" {} + \
            || die "Could not copy the ${name} files; ${outcome}."
        compgen -G "${tmp}/font/*" >/dev/null \
            || die "The ${name} archive holds no ${files##*/} files; ${outcome}."
    fi

    log "Installing ${name} into ${dir}"
    rm -rf "$dir"
    mv "${tmp}/font" "$dir"
    fc-cache -f "$dir" || warn "fc-cache failed. Run it yourself: fc-cache -f ${dir}"
}

if [[ "$NERD_FONT" == true ]]; then
    command -v fc-list >/dev/null 2>&1 \
        || die "--nerd-font needs fc-list (fontconfig, listed in packages/apt.txt)."
    if [[ -n "$(fc-list "$NERD_FONT_NAME" family)" ]]; then
        log "${NERD_FONT_NAME} is already installed — skipping (--nerd-font)"
    else
        need_tools --nerd-font curl tar xz sha256sum mktemp fc-cache
        install_font --nerd-font "$NERD_FONT_NAME" "$NERD_FONT_URL" \
            "$NERD_FONT_SHA256" "$NERD_FONT_DIR" "" "no font was installed"
    fi
fi

if [[ "$FONTS" == true ]]; then
    need_tools --fonts fc-list
    # The download tools matter only for a font fontconfig does not know yet.
    if [[ -z "$(fc-list "Inter" family)" || -z "$(fc-list "JetBrains Mono" family)" ]]; then
        need_tools --fonts curl unzip find sha256sum mktemp fc-cache
    fi
    # The folders carry a qtile- prefix, so a font folder of your own is never
    # replaced. Inter: the static files; the variable font is a family of its
    # own ("Inter Variable"), so "Inter Medium" would not match it.
    install_font --fonts "Inter" "$INTER_URL" "$INTER_SHA256" \
        "${FONTS_HOME}/qtile-Inter" "*/extras/ttf/Inter-*.ttf"
    install_font --fonts "JetBrains Mono" "$JETBRAINS_MONO_URL" \
        "$JETBRAINS_MONO_SHA256" "${FONTS_HOME}/qtile-JetBrainsMono" \
        "*/fonts/ttf/JetBrainsMono-*.ttf"
fi

# --- 6. MacTahoe desktop themes (opt-in) ---------------------------------------
# The GTK, icon, cursor and Kvantum themes tools/theme.py switches between,
# installed for this user only. MacTahoe's own GTK installer compiles its CSS
# and, when sassc, glib-compile-resources or xmllint is missing, installs them
# with sudo; so this step stops first when one is missing, and runs the
# installers with a sudo that always refuses. That GTK installer also drops a
# gnome-theme-switcher app; it is removed unless it was there before.
THEMES_HOME="${HOME}/.themes"
ICONS_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}/icons"
KVANTUM_HOME="${CONFIG_HOME}/Kvantum"
MACTAHOE_GTK=(MacTahoe-Dark MacTahoe-Light MacTahoe-Dark-purple MacTahoe-Light-purple
    MacTahoe-Dark-blue-nord MacTahoe-Light-blue-nord)
MACTAHOE_ICONS=(MacTahoe-light MacTahoe-dark MacTahoe-purple-light
    MacTahoe-purple-dark MacTahoe-nord-light MacTahoe-nord-dark)

SWITCHER_FILES=("${HOME}/.local/bin/gnome-theme-switcher"
    "${HOME}/.local/share/applications/org.gnome.GTK4ThemeSwitcher.desktop")

# Puts back the switcher files saved in SWITCHER_SAVED and removes the ones
# that were not there. Each is replaced in one rename, so a failed copy never
# leaves you without your file.
restore_switcher() {
    local file saved next
    for file in "${SWITCHER_FILES[@]}"; do
        saved="${SWITCHER_SAVED}/${file##*/}"
        if [[ -e "$saved" || -L "$saved" ]]; then
            next="${file}.saved.$$"
            if cp -a "$saved" "$next" && mv -fT "$next" "$file"; then
                :
            else
                rm -f "$next"
                # Keep the temp dirs, so the saved copy is not deleted on exit.
                CLEANUP=()
                warn "Could not put back ${file}; MacTahoe's version is in its place. Your copy is at ${saved}."
            fi
        else
            rm -f "$file"
        fi
    done
    SWITCHER_SAVED=""
}

# Prints each MacTahoe theme that is not installed yet, one per line.
missing_desktop_themes() {
    local name
    for name in "${MACTAHOE_GTK[@]}"; do
        [[ -d "${THEMES_HOME}/${name}/gtk-3.0" ]] || echo "GTK theme ${name}"
    done
    for name in "${MACTAHOE_ICONS[@]}"; do
        [[ -f "${ICONS_HOME}/${name}/index.theme" ]] || echo "icon theme ${name}"
    done
    [[ -f "${ICONS_HOME}/MacTahoe-cursors/index.theme" ]] || echo "cursor theme MacTahoe-cursors"
    [[ -f "${KVANTUM_HOME}/MacTahoe/MacTahoeDark.kvconfig" ]] || echo "Kvantum theme MacTahoe"
}

# Unpacks a source archive and prints its one top-level directory.
#   $1 archive   $2 directory to unpack into
unpack_source() {
    local top
    mkdir -p "$2"
    tar -xzf "$1" -C "$2" || die "Could not unpack ${1##*/}; no theme was installed."
    top=("$2"/*/)
    [[ ${#top[@]} -eq 1 && -d "${top[0]}" ]] || die "Unexpected layout in ${1##*/}; no theme was installed."
    printf '%s\n' "${top[0]%/}"
}

# Replaces a directory in one rename, from a copy next to it.
#   $1 source directory   $2 target directory
replace_dir() {
    local next="${2}.new.$$"
    rm -rf "$next"
    mkdir -p "$(dirname "$2")"
    cp -a "$1" "$next" || { rm -rf "$next"; die "Could not copy ${1} to ${2}."; }
    rm -rf "$2"
    mv -T "$next" "$2"
}

if [[ "$DESKTOP_THEMES" == true ]]; then
    if [[ -z "$(missing_desktop_themes)" ]]; then
        log "MacTahoe themes are already installed — skipping (--desktop-themes)"
    else
        need_tools --desktop-themes curl tar gzip sha256sum mktemp \
            sassc glib-compile-resources xmllint gtk-update-icon-cache
        [[ "$ICONS_HOME" != *[[:space:]]* ]] \
            || die "--desktop-themes cannot install icons into a path with spaces: ${ICONS_HOME}"
        themes_tmp="$(mktemp -d)"
        CLEANUP+=("$themes_tmp")
        download_verified "MacTahoe GTK theme" "$MACTAHOE_GTK_URL" "$MACTAHOE_GTK_SHA256" \
            "${themes_tmp}/gtk.tar.gz"
        download_verified "MacTahoe icon theme" "$MACTAHOE_ICONS_URL" "$MACTAHOE_ICONS_SHA256" \
            "${themes_tmp}/icons.tar.gz"
        download_verified "MacTahoe Kvantum theme" "$MACTAHOE_KDE_URL" "$MACTAHOE_KDE_SHA256" \
            "${themes_tmp}/kde.tar.gz"
        gtk_src="$(unpack_source "${themes_tmp}/gtk.tar.gz" "${themes_tmp}/gtk")"
        icons_src="$(unpack_source "${themes_tmp}/icons.tar.gz" "${themes_tmp}/icons")"
        kde_src="$(unpack_source "${themes_tmp}/kde.tar.gz" "${themes_tmp}/kde")"

        # A sudo that always refuses, first on PATH for the installers.
        mkdir "${themes_tmp}/no-sudo"
        printf '#!%s\necho "install.sh: MacTahoe installer asked for sudo; refused" >&2\nexit 1\n' \
            "$BASH" > "${themes_tmp}/no-sudo/sudo"
        chmod +x "${themes_tmp}/no-sudo/sudo"
        guarded_path="${themes_tmp}/no-sudo:${PATH}"

        # The switcher app the GTK installer copies before it builds anything:
        # a copy you already had is saved and put back, a new one is removed,
        # whether the installer succeeds, fails or is interrupted (on_exit).
        mkdir "${themes_tmp}/switcher"
        for file in "${SWITCHER_FILES[@]}"; do
            if [[ -e "$file" || -L "$file" ]]; then
                cp -a "$file" "${themes_tmp}/switcher/${file##*/}" \
                    || die "Could not save ${file}; no theme was installed."
            fi
        done
        SWITCHER_SAVED="${themes_tmp}/switcher"

        log "Installing the MacTahoe GTK themes into ${THEMES_HOME}"
        # Two runs: one run installs every combination of its options. -o normal
        # leaves out the solid variants. Upstream runs `setterm`, which fails
        # without TERM, and keeps its errors in a log it deletes on exit.
        gtk_status=0
        ( cd "$gtk_src" && export TERM="${TERM:-dumb}" \
          && PATH="$guarded_path" "$BASH" ./install.sh \
              -d "$THEMES_HOME" -o normal -t default -t purple </dev/null \
          && PATH="$guarded_path" "$BASH" ./install.sh \
              -d "$THEMES_HOME" -o normal -t blue -s nord </dev/null ) \
            || gtk_status=$?
        restore_switcher
        [[ "$gtk_status" -eq 0 ]] \
            || die "MacTahoe's GTK installer failed (exit ${gtk_status}). It sends its errors to a log it deletes on exit, so the reason is not shown here; check that sassc, glib-compile-resources and xmllint run."

        log "Installing the MacTahoe icon themes into ${ICONS_HOME}"
        ( cd "$icons_src" && export TERM="${TERM:-dumb}" \
          && PATH="$guarded_path" "$BASH" ./install.sh \
              -d "$ICONS_HOME" -t default purple nord </dev/null ) \
            || die "MacTahoe's icon installer failed; see its output above."

        log "Installing the MacTahoe cursors and Kvantum theme"
        replace_dir "${icons_src}/cursors/dist" "${ICONS_HOME}/MacTahoe-cursors"
        replace_dir "${kde_src}/Kvantum/MacTahoe" "${KVANTUM_HOME}/MacTahoe"

        still_missing="$(missing_desktop_themes)"
        [[ -z "$still_missing" ]] \
            || warn "The MacTahoe installers did not create: ${still_missing//$'\n'/, }"
        log "MacTahoe installed. Apply it with: ${VENV_DIR}/bin/python ${REPO_DIR}/tools/theme.py set nord"
    fi
fi

# --- Done ---------------------------------------------------------------------
log "Done."
echo
echo "Next steps:"
echo "  1. Review your settings:  \$EDITOR ${REPO_DIR}/.env"
echo "  2. Log out and pick 'Qtile (Wayland)' from your display manager."
echo
echo "Or test it now in a window of an X11 session (wlroots is built with its x11 backend):"
echo "  ${QTILE_BIN} start -b wayland -c ${CONFIG_PY}"
