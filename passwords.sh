#!/bin/sh
# Bitwarden passwords: pick an rbw profile, then open rofi-rbw on its vault.
#
# Each rbw profile has its own config, vault and agent: the default one lives
# in $XDG_CONFIG_HOME/rbw, a profile named NAME in $XDG_CONFIG_HOME/rbw-NAME
# (RBW_PROFILE=NAME selects it). With one profile it opens straight away;
# with several, a rofi menu lists them with their email first.
# Setup: docs/setup/ubuntu.md > Passwords.

# rbw ignores a relative XDG_CONFIG_HOME, as the XDG spec says.
case "${XDG_CONFIG_HOME:-}" in
/*) config_home=$XDG_CONFIG_HOME ;;
*) config_home=$HOME/.config ;;
esac

# Profile names, one per line; the default profile is an empty name.
names=
labels=
count=0
add_profile() {
	email=$(sed -n 's/.*"email" *: *"\([^"]*\)".*/\1/p' "$2")
	names="$names$1
"
	labels="$labels${1:-default}  $email
"
	count=$((count + 1))
}

if [ -f "$config_home/rbw/config.json" ]; then
	add_profile "" "$config_home/rbw/config.json"
fi
for config in "$config_home"/rbw-*/config.json; do
	[ -f "$config" ] || continue
	name=${config%/config.json}
	add_profile "${name##*/rbw-}" "$config"
done

if [ "$count" -eq 0 ]; then
	notify-send "Bitwarden" "No rbw profile found: run rbw config set email and rbw login first."
	exit 1
fi

if ! command -v rofi-rbw >/dev/null 2>&1; then
	notify-send "Bitwarden" "rofi-rbw is not installed: run uv tool install rofi-rbw."
	exit 1
fi

choice=0
if [ "$count" -gt 1 ]; then
	# -format i prints the line number, so the email never has to be parsed back.
	choice=$(printf '%s' "$labels" | rofi -dmenu -i -p "Bitwarden" -format i) || exit 0
	case "$choice" in
	'' | *[!0-9]*) exit 0 ;;
	esac
	[ "$choice" -lt "$count" ] || exit 0
fi

profile=$(printf '%s' "$names" | sed -n "$((choice + 1))p")
if [ -n "$profile" ]; then
	RBW_PROFILE=$profile
	export RBW_PROFILE
else
	unset RBW_PROFILE
fi
exec rofi-rbw
