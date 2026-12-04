#!/usr/bin/env bash
# Removes menu entry, autostart, icon and (on GNOME) the hotkey; on macOS the app in
# ~/Applications and the login item. Keeps your data and the system packages.
# --from-app: run by Settings → Uninstall. The instance is the caller and quits itself, so
# don't stop it (on a Mac, unloading the login item would kill it mid-way).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
FROM_APP=""
[[ "${1:-}" == --from-app ]] && FROM_APP=1

[[ -n $FROM_APP ]] || "$DIR/.venv/bin/twomin" --quit 2>/dev/null || true

if [[ "$(uname -s)" == Darwin ]]; then
  label="io.github.colonelkablam.twomins"
  # Not KeepAlive: with the file gone, it doesn't come back once the app quits.
  [[ -n $FROM_APP ]] || launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/$label.plist"
  rm -rf "$HOME/Applications/twomins.app"
  echo "Delete the twomins shortcut in the Shortcuts app, if you made one."
  echo "Uninstalled. Delete $DIR and ~/Library/Application Support/twomin to remove everything."
  exit 0
fi

rm -f "$HOME/.local/share/applications/twomin.desktop" \
      "$HOME/.config/autostart/twomin.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/twomin.svg"

if [[ ":${XDG_CURRENT_DESKTOP:-}:" == *:GNOME:* ]]; then
  schema="org.gnome.settings-daemon.plugins.media-keys"
  path="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/twomin/"
  current="$(gsettings get "$schema" custom-keybindings)"
  updated="$(python3 - "$current" "$path" <<'PY'
import ast, sys
paths = [p for p in ast.literal_eval(sys.argv[1].replace("@as ", "")) if p != sys.argv[2]]
print(str(paths))
PY
)"
  gsettings set "$schema" custom-keybindings "$updated"
  gsettings reset-recursively "$schema.custom-keybinding:$path" 2>/dev/null || true
else
  echo "Remove the twomins keyboard shortcut in your desktop's settings, if you added one."
fi
echo "Uninstalled. Delete $DIR/.venv and ~/.local/share/twomin to remove everything."
