#!/usr/bin/env bash
# Start four instances at the same moment (login item + hotkey + installer, at worst):
# exactly one must stay running. Used by CI. Leaves nothing running.
set -euo pipefail
cd "$(dirname "$0")/.."
BIN="$PWD/.venv/bin/twomin"
PAT="^$PWD/.venv/bin/python[0-9.]* .*twomin.*--tray"   # instances only, not shells mentioning them
count() { pgrep -f "$PAT" | wc -l | tr -d ' '; }
"$BIN" --quit 2>/dev/null || true
sleep 1
for _ in 1 2 3 4; do "$BIN" --tray >/dev/null 2>&1 & done
sleep 8
n="$(count)"
"$BIN" --quit 2>/dev/null || true
sleep 2
pkill -f "$PAT" 2>/dev/null || true
echo "instances after four simultaneous starts: $n (want 1)"
[[ $n == 1 ]]
