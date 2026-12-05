"""About twomins (how to use, credits, licence): from the tray menu only. Never shown by itself, never in the start flow."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..core import updates
from .style import TEXT

REPO_URL = "https://github.com/colonelkablam/twomins"
VIDEO_URL = "https://youtu.be/5kxJjsetvho"
HOTKEY = "your Shortcuts key" if sys.platform == "darwin" else "Super+T"


def _link(url: str, text: str) -> str:
    return f'<a href="{url}" style="color:{TEXT}">{text}</a>'


def _lab(text: str, name: str) -> QLabel:
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.RichText)
    lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
    lab.setOpenExternalLinks(True)
    return lab


STEPS = [
    "Name the task you're putting off. Messy is fine.",
    "Shrink it to the first physical action: what your hands do first. "
    "If it feels too small to count, that's right.",
    "Press Enter. The timer runs for two minutes. You've already won: you started.",
    "At the beep, stop with a clear conscience, or keep going if you want to.",
]
OPEN = (f"Open it with {HOTKEY}, or from this menu. Esc goes back or stops · "
        "N makes a note while the timer runs.")

# One label per paragraph: QLabel mis-measures the height of rich text with lists or <br>.
ABOUT = [
    "Made by Nick Harding. Based on the two-minute start from "
    + _link(VIDEO_URL, "“The Two-Minute Start: How I Get Past ADHD Task Paralysis”")
    + " by Dr. Brandon Stewart.",
    "Free and open source (MIT licence). Your tasks stay on this computer: twomins only "
    "goes online when you click “Check for updates”.",
    "twomins is a self-help tool, not medical advice or treatment. It comes as is, with no "
    "warranty, and the author accepts no liability for its use.",
]


class About(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)   # ordinary window: only the timer (and picker) stay on top
        self.setWindowTitle("About twomins")
        self.setFixedWidth(500)                   # fixed: lets wrapped labels get their height

        head = QHBoxLayout()
        head.addWidget(_lab("twomins", "hero"), 1)
        version = _lab(updates.version(), "meta")
        version.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head.addWidget(version)

        close = QPushButton("Close", objectName="quiet")
        close.setDefault(True)                    # Enter closes; Esc closes (QDialog)
        close.clicked.connect(lambda: QTimer.singleShot(0, self.accept))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(8)
        lay.addLayout(head)
        lay.addWidget(_lab("A two-minute start for the task you're avoiding.", "meta"))
        lay.addSpacing(8)
        lay.addWidget(_lab("How to use", "prompt"))
        for n, step in enumerate(STEPS, 1):
            row = QHBoxLayout()
            num = _lab(f"{n}.", "body")
            num.setFixedWidth(18)
            num.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            row.addWidget(num)
            row.addWidget(_lab(step, "body"), 1)
            lay.addLayout(row)
        lay.addSpacing(4)
        lay.addWidget(_lab(OPEN, "meta"))
        lay.addSpacing(8)
        lay.addWidget(_lab("About", "prompt"))
        for para in ABOUT:
            lay.addWidget(_lab(para, "meta"))
            lay.addSpacing(4)
        lay.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addWidget(_lab(_link(REPO_URL, "Source on GitHub"), "meta"), 1)
        bottom.addWidget(close)
        lay.addLayout(bottom)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Wrapped labels only know their height once styled and laid out at the real width.
        QTimer.singleShot(0, self._fit)

    def _fit(self) -> None:
        h = self.layout().totalHeightForWidth(self.width())
        if h > 0:
            self.setFixedHeight(h)
