"""Settings: kept out of the start flow. Where things are, version + updates, backups,
reset all data, uninstall.

Updates only when asked: "Check for updates" is the only thing that goes online, and only a
release copy is offered one. Everything that replaces data (update, restore, reset) writes a
backup copy first. Deleting data (reset, or uninstall with "also delete my data") only unlocks
after typing "clear data"; restore and a plain uninstall can be undone, so a second click is
enough. Never closed from inside its own handlers.
"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from ..core import uninstall, updates
from ..core.paths import IS_MAC, config_file, data_dir
from ..core.store import Backup, Store, human_size
from .style import TEXT
from .switch import Switch

CONFIRM = "clear data"
SHOWN_BACKUPS = 5                  # the rest are a click away in the folder


def _tidy(path) -> str:
    """Show paths under your home folder as ~/…"""
    p, home = str(path), str(Path.home())
    return "~" + p[len(home):] if p.startswith(home) else p


def _lab(text: str, name: str) -> QLabel:
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(True)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def _line(text: str, name: str) -> QLabel:
    """A one-line label for rows: never wraps, so a row can't be squeezed to nothing."""
    lab = QLabel(text, objectName=name)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def _open_btn(path: Path) -> QPushButton:
    b = QPushButton("Open", objectName="quiet")
    b.setToolTip(str(path))
    b.clicked.connect(lambda: open_folder(path))
    return b


def _when(b: Backup) -> str:
    return f"{b.when.day} {b.when:%b %Y, %H:%M}"


def _what(label: str) -> str:
    if label == "by-hand":
        return "Saved by hand"
    if label == "weekly":
        return "Weekly"
    if label == "before-restore":
        return "Before a restore"
    if label == "before-reset":
        return "Before a reset"
    if label.startswith("before-"):
        return f"Before updating to {label[len('before-v'):]}"
    return "Backup"


def _starts(n: int | None) -> str:
    return "can't be read" if n is None else f"{n} start{'' if n == 1 else 's'}"


from .menu import quit_everywhere as _quit_everywhere   # after uninstalling


class Settings(QDialog):
    data_changed = Signal()          # reset or restore: refresh anything showing totals
    uninstalled = Signal()
    _checked = Signal(object)        # updates.Check, from the worker thread
    _updated = Signal(str)           # "" on success, else why it failed
    _removed = Signal(str)           # uninstall: "" on success, else why it failed

    def __init__(self, store: Store, parent=None):
        super().__init__(parent, Qt.Window)   # ordinary window: only the timer (and picker) stay on top
        self.setWindowTitle("twomins settings")
        self.store = store

        self.confirm = QLineEdit(placeholderText=f"type {CONFIRM}")
        self.reset_btn = QPushButton("Reset all data", objectName="danger")
        self.reset_btn.setEnabled(False)
        self.result = _lab("", "meta")
        self.result.hide()
        self.close_btn = QPushButton("Close", objectName="quiet")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea(objectName="page", widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget(objectName="pagebody")
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)
        # Says there's more below while there is: the window can be shorter than its contents
        # (small screens), and a thin scrollbar alone is easy to miss. In the footer, so it
        # never covers anything. Click to scroll down.
        self.more = QPushButton("More below  ↓", objectName="more")
        self.more.setFocusPolicy(Qt.NoFocus)
        self.more.clicked.connect(self._scroll_down)
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(self._place_more)
        bar.rangeChanged.connect(self._place_more)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(26, 22, 26, 10)
        lay.setSpacing(8)
        lay.addWidget(_lab("Settings", "hero"))

        # ---- where things are
        lay.addSpacing(6)
        lay.addWidget(_lab("Where things are", "prompt"))
        self.size_lab = _line("", "meta")
        places = [("Your data and settings" if IS_MAC else "Your data", data_dir(), self.size_lab)]
        if not IS_MAC:                                   # on a Mac it's the same folder
            places.append(("Settings file", config_file().parent, None))
        places.append(("The app", updates.REPO, None))
        for name, path, extra in places:
            row = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(_line(name, "body"))
            col.addWidget(_line(_tidy(path), "meta"))
            if extra is not None:
                col.addWidget(extra)
            row.addLayout(col, 1)
            row.addWidget(_open_btn(path), 0, Qt.AlignTop)
            lay.addLayout(row)

        # ---- version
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

        # ---- backups
        lay.addSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_lab("Backups", "prompt"), 1)
        head.addWidget(_open_btn(store.backup_dir()))
        self.backup_btn = QPushButton("Back up now")
        head.addWidget(self.backup_btn)
        lay.addLayout(head)
        lay.addWidget(_lab(
            "A copy is saved every week (the last four are kept), and before every update, reset "
            "and restore. Restoring one saves what "
            "you have now first, so you can always go back.", "meta"))
        self.backup_box = QVBoxLayout()
        self.backup_box.setSpacing(2)
        lay.addLayout(self.backup_box)
        self.restore_note = _lab("", "meta")
        self.restore_note.hide()
        lay.addWidget(self.restore_note)
        self._armed: QPushButton | None = None           # a button asking "sure?" (click twice)
        self._show_all = False

        # ---- reset
        lay.addSpacing(10)
        lay.addWidget(_lab("Reset all data", "prompt"))
        lay.addWidget(_lab(
            "Deletes every task, start, note and flow. twomins starts again empty. "
            "A backup copy is saved first (see Backups).", "meta"))
        lay.addWidget(_lab(f"Type “{CONFIRM}” to unlock the button.", "meta"))
        row = QHBoxLayout()
        row.addWidget(self.confirm, 1)
        row.addWidget(self.reset_btn)
        lay.addLayout(row)
        lay.addWidget(self.result)

        # ---- uninstall
        lay.addSpacing(10)
        lay.addWidget(_lab("Uninstall", "prompt"))
        lay.addWidget(_lab(
            ("Removes twomins from Applications and your login items. "
             if IS_MAC else "Removes twomins from the app menu, autostart and the hotkey. ")
            + f"The app folder ({_tidy(updates.REPO)}) stays: delete it yourself afterwards.",
            "meta"))
        self.delete_data = Switch("Also delete my data, backups included")
        lay.addWidget(self.delete_data)
        self.un_confirm = QLineEdit(placeholderText=f"type {CONFIRM}")
        self.un_confirm.hide()
        self.un_btn = QPushButton("Uninstall")
        urow = QHBoxLayout()
        urow.addWidget(self.un_confirm, 1)
        urow.addStretch(0)
        urow.addWidget(self.un_btn)
        lay.addLayout(urow)
        self.un_note = _lab("", "meta")
        self.un_note.hide()
        lay.addWidget(self.un_note)

        lay.addStretch(1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(26, 4, 26, 14)
        bottom.addWidget(self.more)
        bottom.addStretch(1)
        bottom.addWidget(self.close_btn)
        outer.addLayout(bottom)

        self.confirm.textChanged.connect(
            lambda t: self.reset_btn.setEnabled(t.strip().lower() == CONFIRM))
        self.confirm.returnPressed.connect(lambda: QTimer.singleShot(0, self._reset))
        self.reset_btn.clicked.connect(lambda: QTimer.singleShot(0, self._reset))
        self.close_btn.clicked.connect(lambda: QTimer.singleShot(0, self.accept))
        self.check_btn.clicked.connect(self._check)
        self.update_btn.clicked.connect(self._update)
        self._checked.connect(self._show_check)
        self._updated.connect(self._show_updated)
        self.delete_data.toggled.connect(self._uninstall_mode)
        self.un_confirm.textChanged.connect(lambda _: self._uninstall_mode())
        self.un_btn.clicked.connect(lambda: QTimer.singleShot(0, self._uninstall))
        self._removed.connect(self._show_removed)
        self.backup_btn.clicked.connect(self._backup_now)
        self._fill_backups()
        self.setFixedWidth(480)
        QTimer.singleShot(0, self.adjustSize)

    def _scroll_down(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.value() + bar.pageStep() * 3 // 4)

    def _place_more(self, *_) -> None:
        bar = self.scroll.verticalScrollBar()
        self.more.setVisible(bar.value() < bar.maximum() - 4)

    def sizeHint(self):                                  # all of it, unless the screen is smaller
        hint = super().sizeHint()
        body = self.scroll.widget().sizeHint().height() + 50
        screen = (self.screen() or QApplication.primaryScreen()).availableGeometry().height()
        hint.setHeight(min(body, int(screen * 0.85)))
        return hint

    # ---- sizes and backups
    def _fill_backups(self) -> None:
        db, backups = self.store.sizes()
        self.size_lab.setText(f"{human_size(db)} · backups {human_size(backups)}"
                              if backups else human_size(db))
        while self.backup_box.count():
            item = self.backup_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._armed = None
        found = self.store.backups()
        if not found:
            self.backup_box.addWidget(_lab("None yet.", "meta"))
        for b in found if self._show_all else found[:SHOWN_BACKUPS]:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(_line(_what(b.label), "body"))
            col.addWidget(_line(f"{_when(b)} · {_starts(b.starts)} · {human_size(b.size)}", "meta"))
            h.addLayout(col, 1)
            delete = QPushButton("Delete", objectName="forget")
            delete.clicked.connect(lambda _=False, b=b, btn=delete: self._delete(b, btn))
            h.addWidget(delete, 0, Qt.AlignVCenter)
            btn = QPushButton("Restore")
            if b.newer or b.starts is None:
                btn.setEnabled(False)
                btn.setToolTip("From a newer version of twomins" if b.newer else "Can't be read")
            btn.clicked.connect(lambda _=False, b=b, btn=btn: self._restore(b, btn))
            h.addWidget(btn, 0, Qt.AlignVCenter)
            self.backup_box.addWidget(row)
        if len(found) > SHOWN_BACKUPS:
            more = QPushButton("Show fewer" if self._show_all else f"Show all ({len(found)})",
                               objectName="quiet")
            more.clicked.connect(self._toggle_all)
            line = QWidget()
            lh = QHBoxLayout(line)
            lh.setContentsMargins(0, 0, 0, 0)
            lh.addWidget(more)
            lh.addStretch(1)
            self.backup_box.addWidget(line)

    def _toggle_all(self) -> None:
        self._show_all = not self._show_all
        QTimer.singleShot(0, self._fill_backups)         # we're inside one of its buttons

    def _confirmed(self, btn: QPushButton, yes: str) -> bool:
        """Click twice: the first click turns the button into `yes`; the second confirms.
        Arming another button puts the last one back."""
        if self._armed is btn:
            return True
        if self._armed is not None:
            self._restyle(self._armed, self._armed.property("first"),
                          self._armed.property("first_name"))
        btn.setProperty("first", btn.text())
        btn.setProperty("first_name", btn.objectName())
        self._restyle(btn, yes, "danger" if btn.objectName() == "forget" else btn.objectName())
        self._armed = btn
        return False

    @staticmethod
    def _restyle(btn: QPushButton, text: str, name: str) -> None:
        btn.setText(text)
        btn.setObjectName(name)
        btn.setStyle(btn.style())                        # re-apply QSS for the new name

    def _backup_now(self) -> None:
        self.store.backup(label="by-hand")
        self._note(self.restore_note, "Backup saved: it's at the top of the list.")
        QTimer.singleShot(0, self._fill_backups)

    def _delete(self, b: Backup, btn: QPushButton) -> None:
        if not self._confirmed(btn, "Yes, delete"):
            return
        try:
            self.store.delete_backup(b.path)
        except (ValueError, OSError) as e:
            self._note(self.restore_note, f"Couldn't delete it ({e}).")
            return
        self._note(self.restore_note, f"Deleted the backup from {_when(b)}.")
        QTimer.singleShot(0, self._fill_backups)

    def _restore(self, b: Backup, btn: QPushButton) -> None:
        if not self._confirmed(btn, "Yes, restore"):
            return
        try:
            self.store.restore(b.path)
        except ValueError as e:
            self._note(self.restore_note, f"Couldn't restore: {e}. Nothing was changed.")
            return
        self._note(self.restore_note,
                   f"Restored the copy from {_when(b)}. What you had before is saved as a backup.")
        QTimer.singleShot(0, self._fill_backups)         # we're inside one of its buttons
        self.data_changed.emit()

    def _note(self, lab: QLabel, text: str) -> None:
        lab.setText(text)
        lab.setVisible(bool(text))
        QTimer.singleShot(0, self.adjustSize)

    # ---- updates (git runs in a thread so the window stays responsive)
    def _say(self, text: str) -> None:
        self._note(self.update_note, text)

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
        self.store.reset()
        self.confirm.clear()
        self._note(self.result, "All data cleared. A backup was saved first: it's at the top "
                                "of Backups if you want it back.")
        self._fill_backups()
        self.data_changed.emit()

    # ---- uninstall
    def _uninstall_mode(self) -> None:
        """Keeping data: a second click confirms. Deleting it: typed "clear data" unlocks."""
        deleting = self.delete_data.isChecked()
        self.un_confirm.setVisible(deleting)
        self.un_btn.setObjectName("danger" if deleting else "")
        self.un_btn.setStyle(self.un_btn.style())       # re-apply QSS for the new name
        self.un_btn.setText("Uninstall")
        self.un_btn.setEnabled(not deleting or self.un_confirm.text().strip().lower() == CONFIRM)

    def _uninstall(self) -> None:
        deleting = self.delete_data.isChecked()
        if deleting and self.un_confirm.text().strip().lower() != CONFIRM:
            return
        if not deleting and self.un_btn.text() != "Yes, uninstall":
            self.un_btn.setText("Yes, uninstall")
            return
        for w in (self.un_btn, self.delete_data, self.un_confirm):
            w.setEnabled(False)
        self._note(self.un_note, "Uninstalling…")
        threading.Thread(target=lambda: self._removed.emit(uninstall.run(deleting)),
                         daemon=True).start()

    def _show_removed(self, error: str) -> None:
        if error:
            for w in (self.un_btn, self.delete_data, self.un_confirm):
                w.setEnabled(True)
            self._note(self.un_note, f"Couldn't uninstall ({error}).")
            return
        kept = ("" if self.delete_data.isChecked()
                else f" Your data is still in {_tidy(data_dir())}, for if you come back.")
        self._note(self.un_note, f"Uninstalled.{kept} twomins closes with this window. "
                                 f"Then delete {_tidy(updates.REPO)} to remove the rest.")
        self.close_btn.setText("Close twomins")
        self.uninstalled.emit()
        self.finished.connect(lambda _: QTimer.singleShot(0, _quit_everywhere))
