"""Uninstall from Settings: run uninstall.sh, and delete the data only when asked. No Qt.

The app folder itself (the git checkout) is never deleted from here: on a development copy
it holds the code. The person deletes it once twomins has closed.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .paths import config_file, data_dir
from .updates import REPO


def data_folders() -> list[Path]:
    """Folders that hold only twomins' data, backups and config (one folder on a Mac)."""
    out = []
    for p in (data_dir(), config_file().parent):
        if p.name == "twomin" and p not in out:       # never anything wider than our own
            out.append(p)
    return out


def run(delete_data: bool = False, repo: Path = REPO) -> str:
    """Remove the menu entry, autostart, hotkey (Mac: the app and login item). Returns ""
    on success, else what went wrong. The running instance is left to quit itself."""
    script = repo / "uninstall.sh"
    if not script.is_file():
        return f"{script} is missing"
    try:
        subprocess.run(["bash", str(script), "--from-app"], capture_output=True, text=True,
                       check=True, timeout=60)
    except subprocess.CalledProcessError as e:
        return (e.stderr or e.stdout or f"exit {e.returncode}").strip().splitlines()[-1]
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    if delete_data:
        for folder in data_folders():
            shutil.rmtree(folder, ignore_errors=True)
    return ""
