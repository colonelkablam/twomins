"""The hotkey popup: pick/capture a task, then shrink it to one physical action.

Emits `start(task_id, title, steps)` and `closed()`. Knows nothing about timers.
"""
from __future__ import annotations

import random
import sys
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QMenu, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import macos
from ..core.models import Task
from ..core.steps import is_vague, split_step
from ..core.store import Store
from .shortcut import IS_MAC, ctrl
from .menu import add_items, quit_everywhere
from .style import ACCENT, FLOW, LEAF, MUTED, keys
from .switch import Switch


def _label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _score() -> QLabel:
    """Small right-aligned tally in a screen's top corner: counts up, never zeros."""
    lab = QLabel(objectName="score")
    lab.setTextFormat(Qt.RichText)
    lab.setAlignment(Qt.AlignRight | Qt.AlignTop)
    return lab


def _headed(left: QWidget, right: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    row.addWidget(left, 1, Qt.AlignBottom)
    row.addWidget(right, 0, Qt.AlignBottom)
    return row


# The same list keys on both screens: F2 renames the highlighted thing, ⇧Del hides it
# (as browsers use Shift+Del to remove a suggestion from a list). Nothing is ever deleted.
# A Mac's "delete" key is Backspace (forward Delete needs fn), so there it's ⇧⌫ as well.
MAC = sys.platform == "darwin"
HIDE_KEY = "⇧⌫" if MAC else "⇧Del"
LIST_KEYS = f"F2 rename    {HIDE_KEY} %s"


def _is_hide(ev) -> bool:
    keys = (Qt.Key_Delete, Qt.Key_Backspace) if MAC else (Qt.Key_Delete,)
    return ev.key() in keys and bool(ev.modifiers() & Qt.ShiftModifier)


def _is_plain_delete(ev) -> bool:
    """Delete (or a Mac's delete key) without Shift: does nothing to a task, so say what does."""
    keys = (Qt.Key_Delete, Qt.Key_Backspace) if MAC else (Qt.Key_Delete,)
    return ev.key() in keys and not ev.modifiers() & Qt.ShiftModifier


def _toggle(text: str, key: str, checked: bool, slot) -> Switch:
    box = Switch(text)
    box.setChecked(checked)
    box.setFocusPolicy(Qt.NoFocus)                 # keys stay in the text box / list
    box.setToolTip(key)
    box.toggled.connect(slot)
    return box


def _show(box: Switch, on: bool) -> None:
    """Set a switch's look without running its slot."""
    if box.isChecked() != on:
        box.blockSignals(True)
        QCheckBox.setChecked(box, on)        # the plain setter: the knob still slides
        box.blockSignals(False)
        box._slide(on)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' * (n != 1)}"


def _over_picker(window) -> None:
    """Open a window from the picker, above it. The picker is always on top, and GNOME keeps a
    normal window under it even when it's the picker's own child. On top here can't linger over
    your work: the window is modal, so the picker can't close while it's open."""
    window.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    window.open()
    window.raise_()
    window.activateWindow()


class PickPage(QWidget):
    chosen = Signal(object)  # Task
    rename = Signal(object)  # Task: open it with the title ready to edit (F2)
    work_changed = Signal(bool)

    def __init__(self, store: Store, at_work: bool = False):
        super().__init__()
        self.store = store
        self.tasks: list[Task] = []
        # One side at a time: personal by default, work when "At work" is ticked. "See all"
        # shows both, for this popup only.
        self.at_work = at_work
        self.see_all = False
        self.work_box = _toggle("At work", "Alt+W", at_work, self._set_work)
        self.all_box = _toggle("See all", "Alt+A", False, self._set_all)
        self.side = _label("", "section")

        self.edit = QLineEdit(placeholderText="Type it however it comes to you.",
                              objectName="ask")
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.StrongFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.week = _score()
        self.older = _label("", "meta")
        self.empty = _label("", "empty")
        self.empty.setTextFormat(Qt.RichText)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setTextInteractionFlags(Qt.LinksAccessibleByMouse)   # mouse only: keys stay in the box
        self.empty.linkActivated.connect(lambda _: self._how_to())
        self.status = _label("", "meta")
        self._hinting = False                     # status shows the ⇧Del hint
        footer = _label(keys(("⏎", "choose"), ("Ctrl+R", "pick for me"), ("Ctrl+H", "history"),
                             ("Esc", "close")), "keys")
        footer.setTextFormat(Qt.RichText)
        # ⋯ opens the same menu as the tray icon: the tray can be missing (GNOME without the
        # extension) or hidden (behind a Mac's notch), and this popup is always seen.
        more = QPushButton("⋯", objectName="menu")
        more.setFocusPolicy(Qt.NoFocus)
        more.setToolTip("Menu: history, how to use, settings, about")
        more.clicked.connect(lambda: self._menu(more))
        past = QPushButton("History", objectName="quiet")
        past.setFocusPolicy(Qt.NoFocus)
        past.setToolTip("Everything you've started (Ctrl+H)")
        past.clicked.connect(self._open_history)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addLayout(_headed(_label("What task are you avoiding?", "hero"), self.week))
        lay.addWidget(self.edit)
        toggles = QHBoxLayout()
        toggles.setSpacing(18)
        toggles.addWidget(self.work_box)
        toggles.addWidget(self.all_box)
        toggles.addStretch(1)
        lay.addLayout(toggles)
        lay.addSpacing(4)
        lay.addLayout(_headed(self.side, _label(LIST_KEYS % "let go", "meta", wrap=False)))
        lay.addWidget(self.list, 1)
        lay.addWidget(self.empty, 1)
        lay.addWidget(self.older)
        lay.addWidget(self.status)
        bottom = QHBoxLayout()
        bottom.addWidget(footer, 1)
        bottom.addWidget(past)
        bottom.addWidget(more)                     # the menu: in the corner, out of the way
        lay.addLayout(bottom)

        self.edit.textChanged.connect(self._filter)
        self.edit.returnPressed.connect(self._enter_from_edit)
        self.list.itemActivated.connect(lambda it: self._choose(it.data(Qt.UserRole)))
        QShortcut(ctrl("R"), self, activated=self._random)
        QShortcut(ctrl(","), self, activated=self._open_settings)
        QShortcut(ctrl("H"), self, activated=self._open_history)
        if IS_MAC:                                 # ⌘, is every Mac app's settings key
            QShortcut(QKeySequence("Ctrl+,"), self, activated=self._open_settings)
        # Scoped to this page: the actions screen has its own Alt+W (the task's Work chip).
        QShortcut(QKeySequence("Alt+W"), self, activated=self.work_box.toggle,
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Alt+A"), self, activated=self.all_box.toggle,
                  context=Qt.WidgetWithChildrenShortcut)
        self.edit.installEventFilter(self)
        self.list.installEventFilter(self)
        self.reload()

    def reload(self) -> None:
        # Short on purpose: only recently touched tasks show. Older ones fade quietly and
        # are still found by typing (search covers every open task).
        side = self._side()
        self.tasks = self.store.open_tasks(work=side)
        self._show_week()
        self.side.setText("Everything" if side is None else ("Work" if side else "Personal"))
        hidden = self.store.count_open(work=side) - len(self.tasks)
        self.older.setText("Older ones: type to find them." if hidden > 0 else "")
        self.older.setVisible(hidden > 0)
        self._filter(self.edit.text())

    def _filter(self, text: str) -> None:
        self.list.clear()
        needle = text.strip()
        for t in (self.store.search_open(needle, work=self._side()) if needle else self.tasks):
            row = QWidget(objectName="row")
            rl = QVBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.setSpacing(2)
            rl.addWidget(_Elided(t.title, "rowtitle"))      # a long title ends in "…"
            other = "   (work)" if t.work else "   (personal)"
            rl.addWidget(_Elided(_task_line(t) + (other if self.see_all else ""), "rowmeta"))
            row.ensurePolished()
            it = QListWidgetItem()
            it.setData(Qt.UserRole, t)
            it.setSizeHint(QSize(0, row.sizeHint().height()))   # width: the list's, never wider
            self.list.addItem(it)
            self.list.setItemWidget(it, row)
        if self.list.count():
            self.list.setCurrentRow(0)
        # Nothing open: say so kindly instead of showing a blank box.
        blank = not needle and not self.tasks
        self.list.setVisible(not blank)
        self.empty.setVisible(blank)
        self.older.setVisible(bool(self.older.text()) and not blank)
        if blank and self.older.text():          # open tasks exist, just not recent ones
            self.empty.setText("Nothing from the last two weeks.<br>"
                               "Type to find an older one, or something new.")
        elif blank:
            other = (self.store.count_open(work=not self.at_work)
                     if self._side() is not None else 0)
            where = f"<br>{_plural(other, 'task')} {'personal' if self.at_work else 'at work'}: Alt+W" \
                if other else ""
            self.empty.setText(f"Nothing waiting to start.<br>Type the next thing above.{where}"
                               f'<br><br><a href="how" style="color:{MUTED}">How it works</a>')

    def _open_settings(self) -> None:
        from .settings import Settings
        self._settings = Settings(self.store, self.window())
        self._settings.data_changed.connect(self.reload)
        _over_picker(self._settings)

    def _open_history(self) -> None:
        from .history import History
        self._history = History(self.store, self.window())
        _over_picker(self._history)

    def _open_page(self, page) -> None:
        self._page = page                          # How to use / About: read-only
        _over_picker(page)

    def _how_to(self) -> None:
        from .about import HowTo
        self._open_page(HowTo(self.window()))

    def _about(self) -> None:
        from .about import About
        self._open_page(About(self.window()))

    def _menu(self, button: QPushButton) -> None:
        menu = QMenu(self)
        add_items(menu, history=self._open_history, how_to=self._how_to,
                  settings=self._open_settings, about=self._about, quit_=quit_everywhere)
        # Opens upwards from the corner button; the action runs after the menu has closed.
        menu.exec(button.mapToGlobal(button.rect().topRight())
                  - QPoint(menu.sizeHint().width(), menu.sizeHint().height()))

    def _side(self) -> bool | None:
        return None if self.see_all else self.at_work

    # The two switches never show on together. "At work" is the instance's (kept all day);
    # "See all" is this popup's, so while it's on At work only *shows* off: unticking See all
    # (or the next popup) brings back the side you were on, and new tasks still go there.
    def _set_work(self, value: bool) -> None:
        if self.see_all:                     # ticking At work while seeing all: back to one side
            self.see_all = False
            _show(self.all_box, False)
        self.at_work = value
        self.work_changed.emit(value)
        self.reload()

    def _set_all(self, value: bool) -> None:
        self.see_all = value
        _show(self.work_box, self.at_work and not value)
        self.reload()

    def _show_week(self) -> None:
        n, secs = self.store.starts_since(7), self.store.time_since(7)
        if not n:                                    # never a row of zeros
            self.week.setText("Your next start counts")
            return
        f, _ = self.store.flows_since(7)
        flows = f'&nbsp;&nbsp;<span style="color:{FLOW}">✦ {_plural(f, "flow")}</span>' if f else ""
        d = self.store.done_since(7)
        done = f'&nbsp;&nbsp;<span style="color:{LEAF}">✓ {d} done</span>' if d else ""
        self.week.setText(f'<b style="color:{ACCENT}">{_plural(n, "start")}</b>{flows}{done}<br>'
                          f"{_dur(secs)} in the last 7 days")

    def eventFilter(self, obj, ev):
        if ev.type() != ev.Type.KeyPress:
            return super().eventFilter(obj, ev)
        if obj is self.edit and ev.key() == Qt.Key_Down and self.list.count():
            self.list.setFocus()                 # ↓ from the text box jumps into the list
            return True
        item = self.list.currentItem()
        if self._hinting:                          # the ⇧Del hint lasts one key press
            self._hinting = False
            self.status.clear()
        # Plain Delete on a highlighted task: a quiet pointer to ⇧Del, once, then it goes.
        # In the text box only plain Delete counts (Backspace there is just typing).
        if item and _is_plain_delete(ev) and (
                obj is self.list or (not self.edit.text() and ev.key() == Qt.Key_Delete)):
            self.status.setText(f"{HIDE_KEY} lets it go.")
            self._hinting = True
            return True
        # ⇧Del: let the highlighted task go. From the text box only while it's empty, so it
        # never fights with editing what you're typing.
        if item and _is_hide(ev) and (obj is self.list or not self.edit.text()):
            task = item.data(Qt.UserRole)
            QTimer.singleShot(0, lambda: self._let_go(task))   # not mid key-event
            return True
        if item and ev.key() == Qt.Key_F2:         # F2: rename the highlighted task
            task = item.data(Qt.UserRole)
            QTimer.singleShot(0, lambda: self.rename.emit(task))
            return True
        return super().eventFilter(obj, ev)

    def _let_go(self, task: Task) -> None:
        self.store.let_go(task.id)
        self.status.setText(f"Let go: {task.title}. That's allowed too.")
        self.reload()
        (self.list if self.list.count() else self.edit).setFocus()

    def _enter_from_edit(self) -> None:
        text = self.edit.text().strip()
        if not text:
            it = self.list.currentItem()
            if it:
                self._choose(it.data(Qt.UserRole))
            return
        for t in self.store.search_open(text):  # exact match (either side) → reuse, don't duplicate
            if t.title.lower() == text.lower():
                return self._choose(t)
        self._choose(self.store.add_task(text, work=self.at_work))   # new tasks: current side

    def _random(self) -> None:
        if self.tasks:
            self._choose(random.choice(self.tasks))

    def _choose(self, task: Task) -> None:
        self.chosen.emit(task)

    def focus(self) -> None:
        self.edit.setFocus()
        self.edit.selectAll()


def _when(started: str) -> str:
    """'2026-11-13 09:05:00' -> 'today', 'yesterday', 'Mon', or '3 Nov'."""
    try:
        d = datetime.strptime(started, "%Y-%m-%d %H:%M:%S").date()
    except ValueError:
        return started
    days = (datetime.now().date() - d).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return d.strftime("%a")
    return f"{d.day} {d.strftime('%b')}"


def _task_line(t: Task) -> str:
    """Per-task totals, counted up. This week if there's anything this week, else all time."""
    if not t.starts:
        return "not started yet"
    if t.week_starts:
        tally = f"{_plural(t.week_starts, 'start')} this week, {_dur(t.week_seconds)}"
    else:
        tally = f"{_plural(t.starts, 'start')}, {_dur(t.seconds)} so far"
    return f"{tally}.  Last: {t.last_step}"


def _dur(seconds: int | float) -> str:
    m = int(seconds // 60)
    if m < 1:
        return "<1 min"                               # never show a zero
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


STEP_HINT = "e.g. find the vet’s number in my phone"


class _Title(QLabel):
    """The task's name as the hero: wraps onto a second line, then ends in "…". Click it (or
    ⇧Tab to it) and it turns into the edit box; `opened` says how focus arrived."""
    opened = Signal(object)                      # Qt.FocusReason
    LINES = 2

    def __init__(self):
        super().__init__(objectName="tasktitle")
        self._full = ""
        self.setWordWrap(True)
        self.setIndent(0)                        # Qt indents bordered labels by half an "x"
        self.setFocusPolicy(Qt.StrongFocus)      # in the tab chain, like the box it stands for
        self.setCursor(Qt.IBeamCursor)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_title(self, title: str) -> None:
        self._full = title
        self.setToolTip(f"{title}\nClick to rename this task")
        self._fit()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def focusInEvent(self, e) -> None:
        super().focusInEvent(e)
        self.opened.emit(e.reason())

    def _fit(self) -> None:
        fm = self.fontMetrics()
        room = self.contentsRect().width()
        if room <= 0:
            return
        fits = lambda t: (fm.boundingRect(QRect(0, 0, room, 10000), Qt.TextWordWrap, t).height()
                          <= self.LINES * fm.lineSpacing() + 2)
        text, words = self._full, self._full.split()
        while not fits(text) and len(words) > 1:  # drop whole words, then "…"
            words.pop()
            text = " ".join(words).rstrip(",.;:-–") + "…"
        if not fits(text):                        # one very long word
            text = fm.elidedText(self._full, Qt.ElideRight, room * self.LINES)
        if text != self.text():
            self.setText(text)


class _Elided(QLabel):
    """One line that ends in "…" when it doesn't fit; the whole text is in the tooltip."""

    def __init__(self, text: str, name: str):
        super().__init__(text, objectName=name)
        self._full = text
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def resizeEvent(self, e) -> None:
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width()))
        super().resizeEvent(e)


class ShrinkPage(QWidget):
    go = Signal(list)
    back = Signal()
    later = Signal()                      # keep the task (and what's typed) without starting

    def __init__(self, store: Store, seconds: int = 120):
        super().__init__()
        self.store = store
        self.context = _label("", "meta")
        self.step1 = QLineEdit(placeholderText=STEP_HINT, objectName="ask")
        self.step2 = QLineEdit(placeholderText="then… (optional)", objectName="optional")
        self.step3 = QLineEdit(placeholderText="then… (optional)", objectName="optional")
        # The task title is editable in place: click it (or ⇧Tab from the step box).
        self.task: Task | None = None
        self.title_lab = _Title()
        self.title_lab.opened.connect(
            lambda why: QTimer.singleShot(0, lambda: self._open_title(why != Qt.MouseFocusReason)))
        self.title_edit = QLineEdit(objectName="tasktitle")
        self.title_edit.hide()                        # shown only while renaming
        self.title_edit.returnPressed.connect(self.step1.setFocus)   # Enter here never starts
        self.title_edit.editingFinished.connect(self._rename)
        self.title_edit.installEventFilter(self)     # back to the label when focus leaves
        self._title_open = False                      # set on focus-in; only then can it rename
        self.start_label = f"Start {seconds // 60}:{seconds % 60:02d}  ▶"
        start = QPushButton(self.start_label, objectName="primary")
        self.start_btn = start
        self.editing: list[str] | None = None     # steps of an earlier action being renamed
        back = QPushButton("← Back", objectName="quiet")
        later = QPushButton("Keep for later", objectName="quiet")
        later.setToolTip("Saves the task and what you've typed. Nothing is counted.")
        self.tally = _score()

        # Past actions: every earlier start of this task, newest first. Click or ↑/↓ to reuse.
        self.past_head = QWidget()
        ph = _headed(_label("Earlier actions", "section"),
                     _label(LIST_KEYS % "hide", "meta", wrap=False))
        ph.setContentsMargins(0, 0, 0, 0)
        self.past_head.setLayout(ph)
        self.past = QListWidget(objectName="past")
        self.past.setFocusPolicy(Qt.NoFocus)           # keys stay in the step boxes
        self.past.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.past.itemClicked.connect(lambda it: self._recall_to(self.past.row(it)))
        self.past.itemDoubleClicked.connect(lambda it: self._edit_past(self.past.row(it)))
        self.past.setContextMenuPolicy(Qt.CustomContextMenu)
        self.past.customContextMenuRequested.connect(self._past_menu)
        self.past_msg = _label("", "meta")
        self.past_msg.hide()
        self.edit_lab = _label("Renaming an earlier action.  ⏎ save  ·  Esc cancel", "nudge")
        self.edit_lab.hide()

        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        # Names the side this task lives on; click or Alt+W to move it to the other side.
        self.work_chip = QPushButton("Personal", objectName="chip", checkable=True)
        self.work_chip.setFocusPolicy(Qt.NoFocus)
        self.work_chip.setToolTip("Personal or work task. Click or Alt+W to switch")
        self.work_chip.toggled.connect(self._set_task_work)
        title = QWidget()
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        tl = QVBoxLayout(title)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.title_lab)
        tl.addWidget(self.title_edit)
        head = _headed(title, self.tally)
        head.insertWidget(1, self.work_chip, 0, Qt.AlignBottom)
        lay.addLayout(head)                                       # the task is the hero here
        lay.addSpacing(10)
        lay.addWidget(_label("What's the smallest physical action to move this forward?", "prompt"))
        lay.addWidget(_label("If it feels too small to count, you got it right.", "meta"))
        # ✂ Alt+H: when *you* feel the step is too big, halve it (transcript ch.7). Shortcut only:
        # the question above already asks for the smallest action; a button just repeated it.
        self.cut_lab = _label("", "nudge")
        self.cut_lab.hide()
        lay.addWidget(self.cut_lab)
        lay.addWidget(self.edit_lab)
        lay.addWidget(self.step1)
        # Quiet live hints while typing: "make it physical" / "that's two actions"
        self.step_hint = _label("", "nudge")
        self.step_hint.setTextFormat(Qt.RichText)
        self.step_hint.linkActivated.connect(lambda _: self._split())
        self.step_hint.hide()
        lay.addWidget(self.step_hint)
        lay.addSpacing(4)
        lay.addWidget(_label("Under two minutes? Line up one or two more.", "meta"))
        lay.addWidget(self.step2)
        lay.addWidget(self.step3)
        lay.addSpacing(10)
        lay.addWidget(self.past_head)
        lay.addWidget(self.past)
        lay.addWidget(self.past_msg)
        lay.addWidget(self.context)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(back)
        row.addStretch(1)
        row.addWidget(later)
        row.addSpacing(8)
        row.addWidget(start)
        lay.addLayout(row)
        footer = _label(keys(("⏎", "start"), ("Tab", "next box"), ("↓↑", "earlier"),
                             ("Alt+H", "half"), ("Alt+S", "split"), ("Esc", "back")), "keys")
        footer.setTextFormat(Qt.RichText)
        lay.addWidget(footer)

        self.history: list[tuple[str, list[str]]] = []
        self.pos = -1                     # -1 = your own typing; 0.. = history entries
        self.draft: list[str] = ["", "", ""]

        # Deferred: acting on Enter closes the popup, and the line edit must finish handling
        # its key event first (IBus delivers keys late; closing mid-event segfaulted).
        for e in (self.step1, self.step2, self.step3):
            e.returnPressed.connect(lambda: QTimer.singleShot(0, self._go))
            e.installEventFilter(self)
        start.clicked.connect(lambda: QTimer.singleShot(0, self._go))
        back.clicked.connect(self.back)
        later.clicked.connect(lambda: QTimer.singleShot(0, self.later.emit))   # it closes the popup
        QWidget.setTabOrder(self.title_lab, self.step1)    # ⇧Tab from step 1 → rename
        QWidget.setTabOrder(self.step1, self.step2)
        QWidget.setTabOrder(self.step2, self.step3)
        self.step1.textChanged.connect(self._check_step)
        for b in (self.step2, self.step3):         # a filled "then…" box changes what's offered
            b.textChanged.connect(lambda _: self._check_step(self.step1.text()))
        QShortcut(QKeySequence("Alt+H"), self, activated=self._smaller)
        QShortcut(QKeySequence("Alt+S"), self, activated=self._split)
        QShortcut(QKeySequence("F2"), self, activated=self._f2)
        QShortcut(QKeySequence("Alt+W"), self, activated=self.work_chip.toggle,
                  context=Qt.WidgetWithChildrenShortcut)

    def load(self, task: Task) -> None:
        self.task = task
        self.work_chip.blockSignals(True)
        self.work_chip.setChecked(task.work)
        self.work_chip.setText("Work" if task.work else "Personal")
        self.work_chip.blockSignals(False)
        self._close_title()
        for e in (self.step1, self.step2, self.step3):
            e.clear()
        self.cut_lab.hide()
        self.past_msg.hide()
        self._end_edit()
        self.step1.setPlaceholderText(STEP_HINT)
        self.history = self.store.recent_steps(task.id)
        self.pos = -1
        self.draft = (self.store.draft(task.id) + ["", "", ""])[:3]   # kept from last time
        for box, text in zip(self._boxes(), self.draft):
            box.setText(text)
        self._fill_past(task)
        bits = []
        notes = self.store.notes_for(task.id)[-3:]
        if notes:
            bits.append("From your pad: " + "  ·  ".join(notes))
        self.context.setText("\n".join(bits))
        self.context.setVisible(bool(bits))
        self.step1.setFocus()

    # ---- ↑/↓ cycle through earlier steps for this task (like shell history)
    def eventFilter(self, obj, e):
        if obj is self.title_edit:
            if e.type() == QEvent.FocusOut:
                QTimer.singleShot(0, self._close_title)    # after editingFinished has renamed
            return super().eventFilter(obj, e)
        # ⇧Del hides the highlighted earlier action, but only while the boxes still show it
        # unedited; otherwise the key keeps its normal text-box meaning. Caught before QLineEdit.
        if e.type() == QEvent.KeyPress and _is_hide(e) and self._showing_unedited():
            QTimer.singleShot(0, lambda: self._hide_past(self.pos))
            return True
        if (e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Up, Qt.Key_Down) and self.history
                and self.editing is None):
            self._recall(+1 if e.key() == Qt.Key_Down else -1)   # ↓ = down the list = older
            return True
        return super().eventFilter(obj, e)

    def _boxes(self) -> tuple[QLineEdit, QLineEdit, QLineEdit]:
        return (self.step1, self.step2, self.step3)

    # ---- reframing a step, only when the person wants it
    def _smaller(self) -> None:
        """✂ Cut it in half: keep the too-big step in view and ask for half of it."""
        big = self.step1.text().strip()
        self.cut_lab.setText(f"✂ Too big: “{big}”. What's half of that?" if big else
                             "✂ Smaller than feels reasonable: what do your hands do first?")
        self.cut_lab.show()
        self.step1.clear()
        self.step1.setPlaceholderText("half of it…")
        self.step1.setFocus()

    def _check_step(self, text: str) -> None:
        if is_vague(text):
            self.step_hint.setText("Make it physical: what do your hands do first? "
                                   "(open, type, pick up, write…)")
        elif split_step(text) and self._free_box():
            self.step_hint.setText('That looks like two actions. <a href="split" style="color:'
                                   f'{ACCENT}">Split it</a> (Alt+S): the second goes into “then…”.')
        else:
            self.step_hint.hide()
            return
        self.step_hint.show()

    def _free_box(self) -> QLineEdit | None:
        return next((b for b in (self.step2, self.step3) if not b.text().strip()), None)

    def _split(self) -> None:
        parts, box = split_step(self.step1.text()), self._free_box()
        if not parts or not box:
            return
        self.step1.setText(parts[0])
        box.setText(parts[1])
        self.step1.setFocus()

    def _open_title(self, select: bool = True) -> None:
        """Swap the wrapped title for the edit box, holding the full title."""
        if self.task is None:
            return
        self._title_open = True                       # only an opened title can rename
        self.title_edit.setText(self.task.title)
        self.title_edit.show()
        self.title_edit.setFocus()
        self.title_lab.hide()
        if select:
            self.title_edit.selectAll()
        else:
            self.title_edit.end(False)

    def _close_title(self) -> None:
        if self.title_edit.hasFocus():
            return
        self.title_edit.hide()
        self.title_lab.show()
        self.title_lab.set_title(self.task.title if self.task else "")

    def _rename(self) -> None:
        new = self.title_edit.text().strip()
        # Only a title that was opened for editing: the shortened "…" text is never saved.
        # (Not hasFocus(): Enter moves focus to the step box before this runs.)
        if not self.task or not self._title_open:
            return
        self._title_open = False
        if new == self.task.title:
            return
        if not new:                                   # empty: put the old title back
            self.title_edit.setText(self.task.title)
            return
        self.store.rename_task(self.task.id, new)
        self.task.title = new                         # same object the popup starts with

    def _fill_past(self, task: Task) -> None:
        self.past.clear()
        starts, secs = self.store.task_totals(task.id)
        for started, steps, sec, times in self.history:
            # The action first (it's what you're looking for), then its starts: the rows add
            # up to the "N starts" above (less any you've hidden).
            row = QWidget(objectName="row")
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 3, 0, 3)
            h.setSpacing(12)
            what = _Elided("  →  ".join(steps), "pastaction")
            h.addWidget(what, 1)
            h.addWidget(_label(f"{_plural(times, 'start')} · {_dur(sec)} · {_when(started)}",
                               "pastmeta", wrap=False))
            row.ensurePolished()                      # styled fonts, so the height is right
            it = QListWidgetItem()
            it.setSizeHint(row.sizeHint())
            self.past.addItem(it)
            self.past.setItemWidget(it, row)
        shown = min(len(self.history), 5)
        self.past.setFixedHeight(shown * self.past.sizeHintForRow(0) + 4 if shown else 0)
        self.past.setVisible(bool(self.history))
        self.tally.setText(f'<b style="color:{ACCENT}">{_plural(starts, "start")}</b><br>'
                           f"{_dur(secs)} so far" if starts else "new")
        self.past_head.setVisible(bool(self.history))
        self.past.clearSelection()

    # ---- earlier actions: rename / hide (never deleted: their starts and time still count)
    def _past_menu(self, point) -> None:
        item = self.past.itemAt(point)
        if item is None:
            return
        row = self.past.row(item)
        menu = QMenu(self)
        menu.addAction("Rename…", lambda: self._edit_past(row))
        menu.addAction("Hide from list", lambda: self._hide_past(row))
        menu.exec(self.past.viewport().mapToGlobal(point))

    def _edit_past(self, row: int) -> None:
        if not 0 <= row < len(self.history):
            return
        if self.pos != row:
            self._recall_to(row)
        self.editing = self.history[row][1]
        self.past_msg.hide()
        self.edit_lab.show()
        self.step_hint.hide()
        self.start_btn.setText("Save ✓")
        self.step1.setFocus()
        self.step1.selectAll()

    def _set_task_work(self, value: bool) -> None:
        self.work_chip.setText("Work" if value else "Personal")
        if self.task is not None and self.task.work != value:
            self.store.set_work(self.task.id, value)
            self.task.work = value

    def _showing_unedited(self) -> bool:
        if not 0 <= self.pos < len(self.history):
            return False
        shown = [b.text().strip() for b in self._boxes() if b.text().strip()]
        return shown == self.history[self.pos][1]

    def _f2(self) -> None:
        """F2 renames the highlighted thing: an earlier action if one is up, else the task."""
        if self.pos >= 0:
            self._edit_past(self.pos)
        else:
            self.rename_task()

    def rename_task(self) -> None:
        self._open_title(select=True)

    def _end_edit(self) -> None:
        self.editing = None
        self.edit_lab.hide()
        self.start_btn.setText(self.start_label)

    def cancel_edit(self) -> bool:
        """Esc while renaming (task title or an earlier action): cancel it. True if handled."""
        if self.title_edit.hasFocus():
            self.title_edit.setText(self.task.title if self.task else "")
            self.step1.setFocus()
            return True
        if self.editing is None:
            return False
        self._end_edit()
        self._recall(-1 - self.pos)
        return True

    def _save_rename(self, steps: list[str]) -> None:
        old = self.editing
        self.store.rename_steps(self.task.id, old, steps)
        self._end_edit()
        self._reload_past("Renamed. Same starts, same time.")

    def _hide_past(self, row: int) -> None:
        if not 0 <= row < len(self.history) or self.editing is not None:
            return
        self.store.hide_steps(self.task.id, self.history[row][1])
        self._reload_past("Hidden from the list. Its time still counts.")

    def _reload_past(self, msg: str) -> None:
        self.history = self.store.recent_steps(self.task.id)
        self.pos = -1
        for b, text in zip(self._boxes(), self.draft):
            b.setText(text)                            # back to what you'd typed yourself
        self._fill_past(self.task)
        self.past_msg.setText(msg)
        self.past_msg.show()
        self.step1.setFocus()

    def _recall_to(self, row: int) -> None:
        self._recall(row - self.pos)
        self.step1.setFocus()

    def _recall(self, delta: int) -> None:
        new = max(-1, min(len(self.history) - 1, self.pos + delta))
        if new == self.pos:
            return
        if self.pos == -1:                # leaving your own typing: keep it for ↓
            self.draft = [b.text() for b in self._boxes()]
        self.pos = new
        texts = self.draft if new == -1 else (self.history[new][1] + ["", "", ""])[:3]
        for box, text in zip(self._boxes(), texts):
            box.setText(text)
        self.step1.setFocus()
        self.step1.end(False)
        if new == -1:
            self.past.clearSelection()
        else:
            self.past.setCurrentRow(new)               # highlight what's in the boxes

    def keep_draft(self) -> None:
        """Leaving without starting: keep your own typing (not a recalled or renamed action)."""
        if self.task is None:
            return
        own = self.draft if self.pos != -1 or self.editing is not None else \
            [b.text() for b in self._boxes()]
        self.store.save_draft(self.task.id, [t.strip() for t in own])

    def _go(self) -> None:
        steps = [e.text().strip() for e in (self.step1, self.step2, self.step3) if e.text().strip()]
        if self.editing is not None:              # Enter in rename mode saves, never starts
            if steps:
                self._save_rename(steps)
            return
        if not steps:
            self.step1.setFocus()
            self.step1.setPlaceholderText("Just one tiny thing — what do your hands do first?")
            return
        self.go.emit(steps)


class Popup(QWidget):
    start = Signal(int, str, list)  # task_id, title, steps
    closed = Signal()

    work_changed = Signal(bool)

    def __init__(self, store: Store, seconds: int = 120, at_work: bool = False):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("twomins")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(560, 600)
        self.task: Task | None = None
        self._started = False

        self.pick = PickPage(store, at_work)
        self.pick.work_changed.connect(self.work_changed)
        self.shrink = ShrinkPage(store, seconds)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.pick)
        self.stack.addWidget(self.shrink)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 16)
        lay.addWidget(self.stack)

        self.pick.chosen.connect(self._to_shrink)
        self.pick.rename.connect(lambda t: (self._to_shrink(t), self.shrink.rename_task()))
        self.shrink.back.connect(self._to_pick)
        self.shrink.later.connect(self.close)            # closeEvent keeps the draft
        self.shrink.go.connect(self._go)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: QTimer.singleShot(0, self._escape))

    def present(self) -> None:
        self.show()
        macos.activate()
        self.raise_()
        self.activateWindow()
        self.pick.focus()

    def _to_shrink(self, task: Task) -> None:
        self.task = task
        self.shrink.load(task)
        self.stack.setCurrentWidget(self.shrink)

    def _to_pick(self) -> None:
        self.shrink.keep_draft()
        self.pick.reload()
        self.stack.setCurrentWidget(self.pick)
        self.pick.focus()

    def _escape(self) -> None:
        if self.stack.currentWidget() is self.shrink:
            if not self.shrink.cancel_edit():
                self._to_pick()
        else:
            self.close()

    def _go(self, steps: list[str]) -> None:
        if self._started:                 # a second Enter before we closed
            return
        self._started = True
        self.start.emit(self.task.id, self.task.title, steps)
        self.close()

    def closeEvent(self, ev):
        if self.stack.currentWidget() is self.shrink and not self._started:
            self.shrink.keep_draft()
        self.closed.emit()
        super().closeEvent(ev)
