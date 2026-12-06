"""How to use, and About twomins (credits, licence): from the menu (tray icon or ⋯ in the picker)
and the empty picker's "How it works". Never shown by itself, never in the start flow."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..core import updates
from .style import TEXT

REPO_URL = "https://github.com/colonelkablam/twomins"
VIDEO_URL = "https://youtu.be/5kxJjsetvho"
HOTKEY = "your Shortcuts key" if sys.platform == "darwin" else "Super+T"
ICON = "menu-bar icon" if sys.platform == "darwin" else "tray icon"


def _link(url: str, text: str) -> str:
    return f'<a href="{url}" style="color:{TEXT}">{text}</a>'


def _lab(text: str, name: str) -> QLabel:
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.RichText)
    lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
    lab.setOpenExternalLinks(True)
    return lab


# The idea people miss: one task, many starts. Never framed as "starts needed to finish".
TASKS = [
    "A <b>task</b> is the whole thing you're avoiding, however big or vague. "
    "A <b>start</b> is two minutes on one small physical action for it.",
    "Most tasks take several starts, and each one counts. Stopping is always fine: the task "
    "waits, with its earlier actions and notes. It leaves the list only when you mark it "
    "“Whole task finished”.",
]
STEPS = [
    "Pick the task, or type a new one however it comes to you.",
    "Write the smallest physical action to move it forward: what your hands do first. "
    "If it feels too small to count, that's right.",
    "Press Enter. The timer runs for two minutes. That's the hard part done: you started.",
    "At the beep, keep going, take two more minutes, or stop with a clear conscience.",
]
OPEN = (f"Open twomins with {HOTKEY}, or from the {ICON}. Esc goes back or stops · "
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


class _Page(QDialog):
    """A short read-only window: heading, paragraphs, Close. Ordinary window, not on top."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle(title)
        self.setFixedWidth(500)                   # fixed: lets wrapped labels get their height
        self.close_btn = QPushButton("Close", objectName="quiet")
        self.close_btn.setDefault(True)           # Enter closes; Esc closes (QDialog)
        self.close_btn.clicked.connect(lambda: QTimer.singleShot(0, self.accept))
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(26, 22, 26, 18)
        self.lay.setSpacing(8)

    def _bottom(self, left: QLabel | None = None) -> None:
        self.lay.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addWidget(left or QLabel(), 1)
        bottom.addWidget(self.close_btn)
        self.lay.addLayout(bottom)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Wrapped labels only know their height once styled and laid out at the real width.
        QTimer.singleShot(0, self._fit)

    def _fit(self) -> None:
        h = self.layout().totalHeightForWidth(self.width())
        if h > 0:
            self.setFixedHeight(h)


class HowTo(_Page):
    def __init__(self, parent=None):
        super().__init__("How to use twomins", parent)
        lay = self.lay
        lay.addWidget(_lab("How to use twomins", "hero"))
        lay.addWidget(_lab("A two-minute start for the task you're avoiding.", "meta"))
        lay.addSpacing(8)
        lay.addWidget(_lab("Tasks and starts", "prompt"))
        for para in TASKS:
            lay.addWidget(_lab(para, "body"))
        lay.addSpacing(8)
        lay.addWidget(_lab("Each start", "prompt"))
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
        self._bottom()


class About(_Page):
    def __init__(self, parent=None):
        super().__init__("About twomins", parent)
        head = QHBoxLayout()
        head.addWidget(_lab("twomins", "hero"), 1)
        version = _lab(updates.version(), "meta")
        version.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head.addWidget(version)
        self.lay.addLayout(head)
        self.lay.addWidget(_lab("A two-minute start for the task you're avoiding.", "meta"))
        self.lay.addSpacing(8)
        for para in ABOUT:
            self.lay.addWidget(_lab(para, "meta"))
            self.lay.addSpacing(4)
        self._bottom(_lab(_link(REPO_URL, "Source on GitHub"), "meta"))
