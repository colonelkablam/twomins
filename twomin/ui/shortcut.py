"""Ctrl shortcuts that are the same physical keys on Linux and macOS.

Qt turns "Ctrl" into ⌘ on a Mac, and ⌘H (hide), ⌘R and friends belong to macOS. Qt's "Meta"
is the Mac's Control key, so Ctrl+H means Control+H on both, and the key hints stay true.
"""
from __future__ import annotations

import sys

from PySide6.QtGui import QKeySequence

IS_MAC = sys.platform == "darwin"


def ctrl(key: str) -> QKeySequence:
    return QKeySequence(("Meta+" if IS_MAC else "Ctrl+") + key)
