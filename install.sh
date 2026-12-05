#!/usr/bin/env bash
# twomins installer. Supported: Fedora and Ubuntu (24.04+) with GNOME (Wayland or X11), and
# macOS 12+. Other distros/desktops: it does what it safely can and prints the rest by hand.
#
#   ./install.sh                 full install (packages, venv, menu, autostart, hotkey, tray)
#   ./install.sh --release       the same, on the newest release (vX.Y.Z tag): for people
#                                using twomins rather than developing it. Settings can then
#                                update it with one click.
#   ./install.sh --no-desktop    packages + venv only (used by CI and scripts/test-distros.sh)
#   TWOMIN_KEY='<Super><Shift>t' ./install.sh    a different hotkey (GNOME)
#
# Re-run any time; it's idempotent. To add a distro: a case in detect_distro() and a
# pkgs_<family>/installed_<family>/install_<family> trio. To add a desktop: a case in setup_desktop().
# macOS runs this with bash 3.2: no associative arrays, no ${x,,}, no "${empty[@]}" under set -u.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
KEY="${TWOMIN_KEY:-<Super>t}"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
AUTOSTART="$HOME/.config/autostart"
BIN="$DIR/.venv/bin/twomin"
DESKTOP=1
RELEASE=0
while (($#)); do
  case "$1" in
    --no-desktop) DESKTOP=0 ;;
    --release)    RELEASE=1 ;;
    *) echo "Unknown option: $1 (see the top of install.sh)" >&2; exit 2 ;;
  esac
  shift
done

say()  { printf '\033[1;33m==>\033[0m %s\n' "$*"; }
note() { printf '\033[1;36m   ·\033[0m %s\n' "$*"; }
SUDO=""; [[ $EUID -ne 0 ]] && SUDO="sudo"
MANUAL=()   # steps we couldn't do automatically, printed at the end

# ---------------------------------------------------------------- distro: system packages
# What the app needs from the system (Qt itself comes from pip):
#   Qt's X11/XWayland plugin libraries (xcb-cursor is the one desktops usually lack; the rest
#   are normally there already, so listing them is a no-op on a desktop and fills gaps on a
#   minimal install), notify-send, an audio player for the chime, and Python's venv module.
pkgs_fedora()      { echo python3 xcb-util-cursor xcb-util-wm xcb-util-keysyms libxkbcommon-x11 \
                          mesa-libEGL fontconfig libnotify pipewire-utils; }
installed_fedora() { rpm -q "$1" &>/dev/null; }
install_fedora()   { $SUDO dnf install -y "$@"; }

pkgs_debian()      { echo python3-venv libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 \
                          libxcb-keysyms1 libxcb-shape0 libxcb-xkb1 libegl1 libfontconfig1 \
                          libnotify-bin pulseaudio-utils; }
installed_debian() { dpkg -s "$1" &>/dev/null; }
install_debian()   { $SUDO apt-get update -qq && $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"; }

detect_distro() {
  local id="" like=""
  if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release; id="${ID:-}"; like="${ID_LIKE:-}"
  fi
  case " $id $like " in
    *" fedora "*)                 echo fedora ;;
    *" ubuntu "*|*" debian "*)    echo debian ;;
    *)                            echo unknown ;;
  esac
}

install_packages() {
  local family; family="$(detect_distro)"
  if [[ $family == unknown ]]; then
    say "Unrecognised distro: skipping system packages"
    MANUAL+=("Install with your package manager: Python 3.11+ with venv, libxcb-cursor (Qt's xcb cursor library), notify-send, and pw-play or paplay.")
    return
  fi
  local need=() p
  for p in $("pkgs_$family"); do "installed_$family" "$p" || need+=("$p"); done
  # GNOME on Fedora needs the tray extension as a package; Ubuntu ships its own, enabled.
  if [[ $family == fedora && $DESKTOP == 1 ]] && is_gnome; then
    installed_fedora gnome-shell-extension-appindicator || need+=(gnome-shell-extension-appindicator)
  fi
  if ((${#need[@]})); then
    say "Installing ($family): ${need[*]}"
    "install_$family" "${need[@]}"
  fi
}

check_python() {
  python3 - <<'PY' || { echo "twomins needs Python 3.11 or newer (Ubuntu 24.04+, Fedora 38+)." >&2; exit 1; }
import sys; sys.exit(sys.version_info < (3, 11))
PY
}

# ---------------------------------------------------------------- release: newest vX.Y.Z tag
use_release() {
  local tag
  git -C "$DIR" fetch --quiet --tags origin 2>/dev/null || say "Couldn't reach GitHub: using the releases already here"
  tag="$(git -C "$DIR" tag -l --sort=-v:refname 'v*' | grep -E '^v[0-9]+[.][0-9]+[.][0-9]+$' | head -n 1 || true)"
  if [[ -z $tag ]]; then
    say "No release yet: installing the code as it is"
    return 0
  fi
  if [[ -n "$(git -C "$DIR" status --porcelain --untracked-files=no)" ]]; then
    echo "Files in $DIR were changed by hand; not switching to $tag. (git stash, then try again.)" >&2
    exit 1
  fi
  say "Using release $tag"
  git -C "$DIR" -c advice.detachedHead=false checkout --quiet "$tag"
}

# ---------------------------------------------------------------- app: venv (same everywhere)
setup_venv() {
  say "Setting up venv"
  [[ -d "$DIR/.venv" ]] || python3 -m venv "$DIR/.venv"
  "$DIR/.venv/bin/pip" install -q --upgrade pip
  "$DIR/.venv/bin/pip" install -q -e "$DIR"      # editable: code changes apply on next launch
}

# ---------------------------------------------------------------- freedesktop standards
# Menu entry and autostart are standard .desktop files: every desktop reads them.
setup_menu_and_autostart() {
  say "Adding app-menu entry and autostart"
  mkdir -p "$APPS" "$ICONS" "$AUTOSTART"
  cp "$DIR/twomin/assets/icon.svg" "$ICONS/twomin.svg"
  cat > "$APPS/twomin.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=twomins
Comment=Start the task you're avoiding — just two minutes
Exec=$BIN
Icon=twomin
Terminal=false
Categories=Utility;
Keywords=timer;adhd;focus;procrastination;
StartupWMClass=twomin
EOF
  update-desktop-database "$APPS" 2>/dev/null || true
  gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
  sed -e "s|^Exec=.*|Exec=$BIN --tray|" "$APPS/twomin.desktop" > "$AUTOSTART/twomin.desktop"
  echo "X-GNOME-Autostart-enabled=true" >> "$AUTOSTART/twomin.desktop"
}

# ---------------------------------------------------------------- desktop: hotkey + tray
is_gnome() { [[ ":${XDG_CURRENT_DESKTOP:-}:" == *:GNOME:* ]]; }   # Ubuntu reports ubuntu:GNOME

gnome_hotkey() {
  local schema="org.gnome.settings-daemon.plugins.media-keys"
  local path="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/twomin/"
  say "Binding $KEY"
  local current updated
  current="$(gsettings get "$schema" custom-keybindings)"
  updated="$(python3 - "$current" "$path" <<'PY'
import ast, sys
cur, path = sys.argv[1].replace("@as ", ""), sys.argv[2]
paths = ast.literal_eval(cur)
if path not in paths:
    paths.append(path)
print(str(paths))
PY
)"
  gsettings set "$schema" custom-keybindings "$updated"
  gsettings set "$schema.custom-keybinding:$path" name "twomins"
  gsettings set "$schema.custom-keybinding:$path" command "$BIN"
  gsettings set "$schema.custom-keybinding:$path" binding "$KEY"
}

gnome_tray() {
  # Fedora: the package installed above. Ubuntu: its own built-in copy, normally already on.
  local uuid
  for uuid in ubuntu-appindicators@ubuntu.com appindicatorsupport@rgcjonas.gmail.com; do
    if gnome-extensions info "$uuid" &>/dev/null; then
      gnome-extensions enable "$uuid" 2>/dev/null || true
      return
    fi
  done
  MANUAL+=("Log out and back in once so GNOME loads the tray extension, then run ./install.sh again.")
}

setup_desktop() {
  case ":${XDG_CURRENT_DESKTOP:-}:" in
    *:GNOME:*)
      gnome_hotkey
      gnome_tray ;;
    *)
      say "Desktop '${XDG_CURRENT_DESKTOP:-unknown}': hotkey not set automatically"
      MANUAL+=("Add a keyboard shortcut (e.g. Super+T) in your desktop's settings that runs: $BIN") ;;
  esac
}

# ---------------------------------------------------------------- macOS
# Python: a Homebrew/python.org 3.11+ if there is one, else uv fetches its own copy (macOS
# itself only has 3.9). Menu: a small twomins.app in ~/Applications (Spotlight, Launchpad).
# Login: a LaunchAgent. Hotkey: macOS has no command for it, so Shortcuts.app (printed below).
MAC_APP="$HOME/Applications/twomins.app"
MAC_LABEL="io.github.colonelkablam.twomins"
MAC_AGENT="$HOME/Library/LaunchAgents/$MAC_LABEL.plist"

mac_python() {   # prints a python3.11+ to build the venv with, or nothing
  local py
  [[ -n "${TWOMIN_USE_UV:-}" ]] && return 0
  for py in python3.13 python3.12 python3.11 python3; do
    if command -v "$py" >/dev/null && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      command -v "$py"; return 0
    fi
  done
}

mac_venv() {
  local py uv ok
  [[ -d "$DIR/.venv" ]] && return 0
  py="$(mac_python)"
  if [[ -n $py ]]; then
    say "Setting up venv with $py"
    "$py" -m venv "$DIR/.venv"
    return 0
  fi
  uv="$(command -v uv || echo "$HOME/.local/bin/uv")"
  if [[ ! -x $uv ]]; then
    say "twomins needs Python 3.11 or newer; this Mac has an older one."
    note "uv (from astral.sh) can fetch a private copy. It doesn't change the Mac's own Python."
    if [[ -t 0 ]]; then
      read -r -p "   Download it? [Y/n] " ok || ok=""
      case "$ok" in [nN]*) echo "Stopped. Install Python 3.11+ from python.org, then run ./install.sh again." >&2; exit 1 ;; esac
    fi
    curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh >/dev/null
    uv="$HOME/.local/bin/uv"
  fi
  say "Setting up venv (Python 3.12 via uv)"
  "$uv" venv --quiet --seed --python 3.12 "$DIR/.venv"     # --seed: pip, for updates
}

mac_icon() {     # icon.svg → twomins.icns, with Qt (already in the venv) and macOS's own tools
  local tmp="$1" res="$2" s
  "$DIR/.venv/bin/python" "$DIR/scripts/render_icon.py" "$DIR/twomin/assets/icon.svg" "$tmp/icon.png" || return 1
  mkdir -p "$tmp/twomins.iconset"
  for s in 16 32 128 256 512; do
    sips -z "$s" "$s" "$tmp/icon.png" --out "$tmp/twomins.iconset/icon_${s}x${s}.png" >/dev/null
    sips -z $((s * 2)) $((s * 2)) "$tmp/icon.png" --out "$tmp/twomins.iconset/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$tmp/twomins.iconset" -o "$res/twomins.icns"
}

mac_app() {
  say "Adding twomins to ~/Applications"
  local tmp
  rm -rf "$MAC_APP"
  mkdir -p "$MAC_APP/Contents/MacOS" "$MAC_APP/Contents/Resources"
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$BIN" > "$MAC_APP/Contents/MacOS/twomins"
  chmod +x "$MAC_APP/Contents/MacOS/twomins"
  printf '%s\n' \
    '<?xml version="1.0" encoding="UTF-8"?>' \
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
    '<plist version="1.0"><dict>' \
    '  <key>CFBundleName</key><string>twomins</string>' \
    '  <key>CFBundleDisplayName</key><string>twomins</string>' \
    "  <key>CFBundleIdentifier</key><string>$MAC_LABEL</string>" \
    '  <key>CFBundleExecutable</key><string>twomins</string>' \
    '  <key>CFBundleIconFile</key><string>twomins</string>' \
    '  <key>CFBundlePackageType</key><string>APPL</string>' \
    '  <key>LSUIElement</key><true/>' \
    '</dict></plist>' > "$MAC_APP/Contents/Info.plist"
  tmp="$(mktemp -d)"
  mac_icon "$tmp" "$MAC_APP/Contents/Resources" 2>/dev/null || note "(no icon: couldn't convert it; the app works without)"
  rm -rf "$tmp"
  touch "$MAC_APP"
  # Spotlight indexes new apps in its own time (it can lag, e.g. when ~/Applications is new):
  # ask for it now. Harmless if it's already indexed or indexing is off.
  mdimport "$MAC_APP" 2>/dev/null || true
}

mac_login() {
  say "Starting twomins at login (menu bar)"
  mkdir -p "$(dirname "$MAC_AGENT")"
  printf '%s\n' \
    '<?xml version="1.0" encoding="UTF-8"?>' \
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
    '<plist version="1.0"><dict>' \
    "  <key>Label</key><string>$MAC_LABEL</string>" \
    "  <key>ProgramArguments</key><array><string>$BIN</string><string>--tray</string></array>" \
    '  <key>RunAtLoad</key><true/>' \
    '  <key>AbandonProcessGroup</key><true/>' \
    '</dict></plist>' > "$MAC_AGENT"
  "$BIN" --quit 2>/dev/null || true
  launchctl bootout "gui/$(id -u)/$MAC_LABEL" 2>/dev/null || true
  if ! launchctl bootstrap "gui/$(id -u)" "$MAC_AGENT" 2>/dev/null; then
    nohup "$BIN" --tray >/dev/null 2>&1 &       # it still starts by itself at the next login
  fi
}

mac_hotkey_help() {
  MANUAL+=("Hotkey (once): open the Shortcuts app and make a new shortcut. Add the action \"Open App\" and choose twomins. Click ⓘ (top right), then \"Add Keyboard Shortcut\", and press Control+Option+T.")
  MANUAL+=("No hotkey needed to try it: click the twomins icon in the menu bar, or open twomins from Spotlight.")
}

# ---------------------------------------------------------------- run
if [[ "$(uname -s)" == Darwin ]]; then
  if [[ $RELEASE == 1 ]]; then use_release; fi
  mac_venv
  setup_venv
  if [[ $DESKTOP == 1 ]]; then
    mac_app
    mac_login
    mac_hotkey_help
    KEY="your Shortcuts hotkey (or click the menu-bar icon)"
  fi
else
  command -v python3 >/dev/null && check_python    # fail early, before installing anything
  if [[ $RELEASE == 1 ]]; then use_release; fi
  install_packages
  check_python
  setup_venv
  if [[ $DESKTOP == 1 ]]; then
    setup_menu_and_autostart
    setup_desktop
    "$BIN" --quit 2>/dev/null || true
    setsid -f "$BIN" --tray >/dev/null 2>&1
  fi
fi

if ((${#MANUAL[@]})); then
  say "Nearly done. By hand:"
  for m in "${MANUAL[@]}"; do note "$m"; done
fi
if [[ $DESKTOP == 1 ]]; then
  say "Done. Press $KEY to start."
else
  say "Done (no desktop setup). Run: $BIN"
fi
