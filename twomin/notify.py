"""Sound + desktop notification. Fire-and-forget; failures are silent."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
CHIME = ASSETS / "chime.wav"
ICON = ASSETS / "icon.svg"
IS_MAC = sys.platform == "darwin"

# macOS: title and body go in as arguments, so quotes in a task name can't break the script.
_MAC_NOTIFY = ["osascript", "-e", "on run argv",
               "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
               "-e", "end run"]


def _spawn(cmd: list[str]) -> None:
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def chime() -> None:
    for player in ("afplay",) if IS_MAC else ("pw-play", "paplay", "aplay"):
        if shutil.which(player):
            return _spawn([player, str(CHIME)])


def desktop(title: str, body: str = "") -> None:
    if IS_MAC:
        _spawn([*_MAC_NOTIFY, title, body])
    elif shutil.which("notify-send"):
        _spawn(["notify-send", "--app-name=twomins", "-i", str(ICON), title, body])
