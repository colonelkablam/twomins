#!/usr/bin/env bash
# Start four instances at the same moment (login item + hotkey + installer, at worst):
# exactly one must stay running. Used by CI. Leaves nothing running.
#
# Match on the script path, not the interpreter: on a Mac a python.org/Homebrew (framework)
# Python re-execs itself as .../Python.app/Contents/MacOS/Python, so the command line reads
# "<that> /path/.venv/bin/twomin --tray", not ".venv/bin/python ...".
set -uo pipefail
cd "$(dirname "$0")/.."
BIN="$PWD/.venv/bin/twomin"
PAT="$PWD/\.venv/bin/twomin --tray\$"
LOG="$(mktemp -d)"
instances() { pgrep -f "$PAT" || true; }

"$BIN" --quit 2>/dev/null || true
sleep 1
for i in 1 2 3 4; do "$BIN" --tray >"$LOG/$i.log" 2>&1 & done
sleep 8
pids="$(instances)"
n="$(printf '%s' "$pids" | grep -c . || true)"
echo "instances after four simultaneous starts: $n (want 1)"
if [[ $n != 1 ]]; then
  echo "--- twomin processes:"; ps -axo pid=,command= | grep "[t]womin" || true
  for f in "$LOG"/*.log; do [[ -s $f ]] && { echo "--- $(basename "$f"):"; cat "$f"; }; done
fi
"$BIN" --quit 2>/dev/null || true
sleep 2
pkill -f "$PAT" 2>/dev/null || true
rm -rf "$LOG"
[[ $n == 1 ]]
