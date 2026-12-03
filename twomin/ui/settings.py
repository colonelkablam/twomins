"""Settings: kept out of the start flow. Version + updates, and reset all data, safely.

Updates only when asked: "Check for updates" is the only thing that goes online, and only a
release copy is offered one. Reset always writes a backup copy first, and only unlocks after
typing "clear data". Window-modal (open(), not exec()) and never closed from inside its own
handlers.
"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)

from ..core import updates
from ..core.store import Store
from .style import TEXT

CONFIRM = "clear data"


def _tidy(path) -> str:
    """Show paths under your home folder as ~/…"""
    p, home = str(path), str(Path.home())
    return "~" + p[len(home):] if p.startswith(home) else p


def _lab(text: str, name: str) -> QLabel:
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(True)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


class Settings(QDialog):
    data_reset = Signal()
    _checked = Signal(object)        # updates.Check, from the worker thread
    _updated = Signal(str)           # "" on success, else why it failed

    def __init__(self, store: Store, parent=None):
        super().__init__(parent, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("twomins settings")
        self.setMinimumWidth(460)
        self.store = store

        self.confirm = QLineEdit(placeholderText=f"type {CONFIRM}")
        self.reset_btn = QPushButton("Reset all data", objectName="danger")
        self.reset_btn.setEnabled(False)
        self.result = _lab("", "meta")
        self.result.hide()
        close = QPushButton("Close", objectName="quiet")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(8)
        lay.addWidget(_lab("Settings", "hero"))
        lay.addSpacing(6)
        lay.addWidget(_lab("Your data", "prompt"))
        lay.addWidget(_lab(_tidy(store.path), "meta"))
        lay.addSpacing(10)
        lay.addWidget(_lab("Version", "prompt"))
        self.version = _lab(f"twomins {updates.version()}", "meta")
        self.check_btn = QPushButton("Check for updates")
        self.update_btn = QPushButton("Update and restart", objectName="primary")
        self.update_btn.hide()
        vrow = QHBoxLayout()
        vrow.addWidget(self.version, 1)
        vrow.addWidget(self.check_btn)
        vrow.addWidget(self.update_btn)
        lay.addLayout(vrow)
        self.update_note = _lab("", "meta")
        self.update_note.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.update_note.setOpenExternalLinks(True)
        self.update_note.hide()
        lay.addWidget(self.update_note)
        self.latest: str | None = None
        lay.addSpacing(10)
        lay.addWidget(_lab("Reset all data", "prompt"))
        lay.addWidget(_lab(
            "Deletes every task, start, note and flow. twomins starts again empty. "
            f"A backup copy is saved first, to {_tidy(store.backup_dir())}.", "meta"))
        lay.addWidget(_lab(f"Type “{CONFIRM}” to unlock the button.", "meta"))
        row = QHBoxLayout()
        row.addWidget(self.confirm, 1)
        row.addWidget(self.reset_btn)
        lay.addLayout(row)
        lay.addWidget(self.result)
        lay.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(close)
        lay.addLayout(bottom)

        self.confirm.textChanged.connect(
            lambda t: self.reset_btn.setEnabled(t.strip().lower() == CONFIRM))
        self.confirm.returnPressed.connect(lambda: QTimer.singleShot(0, self._reset))
        self.reset_btn.clicked.connect(lambda: QTimer.singleShot(0, self._reset))
        close.clicked.connect(lambda: QTimer.singleShot(0, self.accept))
        self.check_btn.clicked.connect(self._check)
        self.update_btn.clicked.connect(self._update)
        self._checked.connect(self._show_check)
        self._updated.connect(self._show_updated)

    # ---- updates (git runs in a thread so the window stays responsive)
    def _say(self, text: str) -> None:
        self.update_note.setText(text)
        self.update_note.setVisible(bool(text))
        QTimer.singleShot(0, self.adjustSize)          # grow to fit the new line

    def _check(self) -> None:
        self.check_btn.setEnabled(False)
        self._say("Checking…")
        threading.Thread(target=lambda: self._checked.emit(updates.check()), daemon=True).start()

    def _show_check(self, c: updates.Check) -> None:
        self.check_btn.setEnabled(True)
        if c.state == updates.NEWER:
            self.latest = c.latest
            self.check_btn.hide()
            self.update_btn.show()
            self._say(f"{c.latest[1:]} is ready. "
                      f'<a href="{updates.release_url(c.latest)}" style="color:{TEXT}">What\'s new</a>')
        else:
            self._say({
                updates.CURRENT: "This is the newest version.",
                updates.DEV: "This is a development copy. Update it with git pull.",
                updates.NO_GIT: "This copy wasn't installed with git, so it can't update itself.",
                updates.OFFLINE: "Couldn't reach GitHub. Try again later.",
            }[c.state])

    def _update(self) -> None:
        if not self.latest:
            return
        self.update_btn.setEnabled(False)
        self._say(f"Updating to {self.latest[1:]}…")
        tag = self.latest
        self.store.backup(label=f"before-{tag}")       # data first, always

        def work():
            try:
                updates.update(tag)
                self._updated.emit("")
            except updates.UpdateError as e:
                self._updated.emit(str(e))
        threading.Thread(target=work, daemon=True).start()

    def _show_updated(self, error: str) -> None:
        if error:
            self.update_btn.setEnabled(True)
            self._say(f"Couldn't update ({error}). Nothing was changed.")
            return
        self._say("Updated. Restarting…")
        updates.spawn_restart()
        QTimer.singleShot(300, QApplication.quit)

    def _reset(self) -> None:
        if self.confirm.text().strip().lower() != CONFIRM:
            return
        backup = self.store.reset()
        self.confirm.clear()
        self.result.setText(f"All data cleared. Backup saved: {_tidy(backup)}")
        self.result.show()
        self.data_reset.emit()
