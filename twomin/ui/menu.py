"""The app menu: the same items from the tray icon and from ⋯ in the picker's corner.

Built here once so the two can't drift apart. The tray adds what only makes sense there
(Start, At work, this week's tally) above these."""
from __future__ import annotations

import subprocess
import sys
from typing import Callable

from PySide6.QtWidgets import QApplication, QMenu


def add_items(menu: QMenu, *, history: Callable, how_to: Callable, settings: Callable,
              about: Callable, quit_: Callable) -> None:
    menu.addAction("History…", history)
    menu.addAction("How to use…", how_to)
    menu.addAction("Settings…", settings)
    menu.addAction("About twomins…", about)
    menu.addSeparator()
    menu.addAction("Quit twomins", quit_)


def quit_everywhere() -> None:
    """Stop the instance (this may be the hotkey's popup process, not the instance), then
    this process."""
    subprocess.Popen([sys.executable, "-m", "twomin", "--quit"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    QApplication.quit()
