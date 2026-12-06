"""Small, frameless, always-on-top timer: countdown → finish choices → optional focus mode.

Views (one QStackedWidget):
  RUN     the two-minute countdown; in focus mode the same view counts *up*, silently
  FINISH  after the beep: time keeps counting while you choose (or ignore it)
          keep going / +2 min / stop / whole task done
  UNDO    a few seconds after "done", so a stray press can be taken back
  COMPACT the running timer as a small strip in the corner (M, the – button): clock, the
          action, a thin bar. It opens up by itself at the beep, where you choose; after
          "keep going" or another round it goes small again if you'd made it small

Stop and done need Shift (⇧S, ⇧D): the timer pops up at the beep, and a plain letter typed
into another window must never end a session by accident.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QGuiApplication
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect, QSizePolicy,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import macos
from ..core.models import DONE, EARLY, STOPPED
from ..core.timer import Countdown
from .style import FLOW_QSS, keys

RUN, FINISH, UNDO, COMPACT = 0, 1, 2, 3
FULL_W, COMPACT_W = 340, 260
UNDO_MS = 5000
FLASH_MS = 1800


def _lab(text: str, name: str, wrap: bool = True) -> QLabel:
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(wrap)
    if name == "keys":
        lab.setTextFormat(Qt.RichText)
    return lab


def _btn(text: str, name: str = "", slot=None, key: str = "") -> QPushButton:
    """A button whose key is drawn as a small keycap on the right, not run into the label."""
    b = QPushButton(objectName=name)
    b.setFocusPolicy(Qt.NoFocus)        # keys always go to the timer itself
    if slot:
        b.clicked.connect(slot)
    if not key:
        b.setText(text)
        return b
    row = QHBoxLayout(b)
    row.setContentsMargins(14, 0, 10, 0)
    label, cap = QLabel(text, objectName="btntext"), QLabel(key, objectName="keycap")
    for w in (label, cap):
        w.setAttribute(Qt.WA_TransparentForMouseEvents)   # clicks go to the button
    row.addStretch(1)
    row.addWidget(label)
    row.addStretch(1)
    row.addWidget(cap, 0, Qt.AlignVCenter)
    b.setMinimumHeight(QPushButton("Xg").sizeHint().height())
    return b


def _ending_buttons(lay: QVBoxLayout, stop, done) -> None:
    """Stop (filled calm blue: the normal way out) and whole task finished (quiet green: rare).
    Each says what it ends, so finishing the *action* isn't mistaken for finishing the task."""
    for text, name, slot, key, note in (
            ("Stop for now ✓", "stop", stop, "Esc", "The task stays for next time."),
            ("Whole task finished ✓", "good", done, "⇧D", "Takes it off your list.")):
        pair = QVBoxLayout()                     # the note hugs its own button, not the next one
        pair.setSpacing(1)
        pair.addWidget(_btn(text, name, slot, key))
        hint = _lab(note, "btnnote")
        hint.setAlignment(Qt.AlignCenter)
        pair.addWidget(hint)
        lay.addLayout(pair)
        lay.addSpacing(4)


class MiniTimer(QWidget):
    beeped = Signal()
    note = Signal(str)
    finished = Signal(str, float, int, float)  # outcome, seconds, extra rounds/flow, flow seconds
    compact_changed = Signal(bool)             # the person made it small / big: remembered

    def __init__(self, title: str, steps: list[str], seconds: int = 120,
                 week: str = "1 start this week", compact: bool = False):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("twomins timer")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFixedWidth(FULL_W)
        self.prefer_compact = compact    # what the person last chose; the beep doesn't change it
        self._press: QPoint | None = None
        self.clock = Countdown(seconds)
        self.round_seconds = seconds
        self.focus_mode = False          # after "keep going": flow. Count up, never beep again
        self._flow_from = 0.0
        self._beeped = False
        self._ending = False
        self._before_undo = RUN
        self._drag: QPoint | None = None

        card = QFrame(objectName="card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        self.stack = QStackedWidget()
        self.card_lay = QVBoxLayout(card)
        self.card_lay.addWidget(self.stack)
        self.card_lay.setContentsMargins(8, 6, 8, 6)
        self._full_margins = self.card_lay.contentsMargins()

        # --- RUN: countdown, or silent count-up in focus mode
        run = QWidget()
        rl = QVBoxLayout(run)
        rl.setContentsMargins(4, 2, 4, 2)
        rl.setSpacing(4)
        # Header slot: "Started ✓" (the win is pressing Enter), then the task name fades into the
        # same fixed-height line, so the window never changes size. Names only, no labels.
        self.title = title
        self.head = _lab("Started ✓", "win", wrap=False)
        self.head.setToolTip(title)
        self.head.setFixedHeight(self.head.sizeHint().height())
        self._fade = QGraphicsOpacityEffect(self.head, opacity=1.0)
        self.head.setGraphicsEffect(self._fade)
        shrink = QPushButton("–", objectName="shrink")
        shrink.setFocusPolicy(Qt.NoFocus)
        shrink.setToolTip("Make it small (M)")
        shrink.clicked.connect(lambda: self._set_compact(True))
        top = QHBoxLayout()
        top.addWidget(self.head, 1)
        top.addWidget(shrink, 0, Qt.AlignTop)
        rl.addLayout(top)
        self.step = steps[0]
        rl.addWidget(_lab(steps[0], "step"))
        if len(steps) > 1:
            rl.addWidget(_lab("then: " + "  →  ".join(steps[1:]), "muted"))
        self.time_lab = QLabel(objectName="clock")
        self.time_lab.setAlignment(Qt.AlignCenter)
        rl.addWidget(self.time_lab)
        self.flow_lab = _lab("✦ in the flow · stop whenever you like", "flow")
        self.flow_lab.setAlignment(Qt.AlignCenter)
        self.flow_lab.hide()
        rl.addWidget(self.flow_lab)
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        rl.addWidget(self.bar)
        rl.addSpacing(6)
        self.pad = QLineEdit(placeholderText="Add note here, Enter to save")
        self.pad.hide()
        self.pad.returnPressed.connect(self._save_note)
        rl.addWidget(self.pad)
        self.saved = _lab("", "hint")
        self.saved.hide()                         # only takes room once a note is saved
        rl.addWidget(self.saved)
        _ending_buttons(rl, self._stop, self._done)
        rl.addWidget(_lab(keys(("N", "note"), ("M", "make small"), ("⇧S", "also stops")), "keys"))
        self.week_lab = _lab(week, "meta")
        rl.addSpacing(2)
        rl.addWidget(self.week_lab)

        # --- FINISH: after the beep. The clock keeps counting here.
        fin = QWidget()
        fl = QVBoxLayout(fin)
        fl.setSpacing(4)
        # Context first, as on the running timer: you may have been away when it beeped.
        ctx = _lab(title, "task", wrap=False)
        ctx.setToolTip(title)
        ctx.setText(QFontMetrics(ctx.font()).elidedText(title, Qt.ElideRight, 280))
        fl.addWidget(ctx)
        fl.addWidget(_lab(steps[0], "step"))
        if len(steps) > 1:
            fl.addWidget(_lab("then: " + "  →  ".join(steps[1:]), "muted"))
        fl.addSpacing(4)
        fl.addWidget(_lab("You started. ✓", "win"))
        fl.addWidget(_lab(f"That's {week}. Stopping now is a win; "
                          "keep going only if you want to.", "muted"))
        self.over_lab = _lab("", "step")
        self.over_lab.setAlignment(Qt.AlignCenter)
        fl.addWidget(self.over_lab)
        fl.addWidget(_btn("✦ Keep going", "flow", self._keep_going, "⏎"))
        rnd = f"{seconds // 60} min" if seconds % 60 == 0 else Countdown.fmt(seconds)
        fl.addWidget(_btn(f"+{rnd}", "round", self._another_round, "+"))
        _ending_buttons(fl, self._stop, self._done)
        fl.addWidget(_lab(keys(("⏎", "keep going, no more beeps"), ("+", "another round")), "keys"))

        # --- UNDO: a short grace period after "done"
        und = QWidget()
        ul = QVBoxLayout(und)
        ul.addWidget(_lab("Started and finished ✓", "win"))
        ul.addWidget(_lab(f"Whole task finished. {week}.", "muted"))
        ul.addWidget(_btn("Undo", slot=self._undo, key="U"))
        ul.addWidget(_lab(keys(("U or Esc", "undo"), ("⏎", "close now")) + "&nbsp;&nbsp;&nbsp;&nbsp;closes in a moment", "keys"))
        self.undo_timer = QTimer(self, singleShot=True, interval=UNDO_MS,
                                 timeout=lambda: self._finish(DONE))

        # --- COMPACT: the running timer, small, in its corner
        cmp = QWidget()
        cl = QVBoxLayout(cmp)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.c_clock = QLabel(objectName="miniclock")
        self.c_step = QLabel(objectName="ministep")
        self.c_step.setToolTip(steps[0])
        self.c_step.setMinimumWidth(10)
        self.c_step.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        grow = QPushButton("⤢", objectName="shrink")
        grow.setFocusPolicy(Qt.NoFocus)
        grow.setToolTip("Make it big (M, or click)")
        grow.clicked.connect(lambda: self._set_compact(False))
        row.addWidget(self.c_clock)
        row.addWidget(self.c_step, 1)
        row.addWidget(grow)
        cl.addLayout(row)
        self.c_bar = QProgressBar(textVisible=False, maximum=1000)
        cl.addWidget(self.c_bar)

        for w in (run, fin, und, cmp):
            self.stack.addWidget(w)
        self.setFocusPolicy(Qt.StrongFocus)
        self.ticker = QTimer(self, interval=200, timeout=self._tick)

    # ---- lifecycle
    def begin(self) -> None:
        self.clock.start()
        self.ticker.start()
        self._tick()
        QTimer.singleShot(FLASH_MS, self, self._swap_head)    # context: safe if closed first
        if self.prefer_compact:                  # after "Started ✓" has had its moment
            QTimer.singleShot(FLASH_MS, self, lambda: self._settle())
        self._show(RUN)
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.right() - self.width() - 24, geo.bottom() - self.height() - 24)
        self.show()
        self.bring_forward()

    def bring_forward(self) -> None:
        """Raise and take keyboard focus: only when the person asked (start, hotkey)."""
        macos.activate()
        self.raise_()
        self.activateWindow()

    def _resize(self) -> None:
        self._show(self.stack.currentIndex())

    def _swap_head(self) -> None:
        """Fade "Started ✓" out and the task name in, in the same slot (no resize)."""
        out = QPropertyAnimation(self._fade, b"opacity", self, duration=220,
                                 startValue=1.0, endValue=0.0, easingCurve=QEasingCurve.InQuad)

        def show_name() -> None:
            self.head.setObjectName("task")
            self.head.style().unpolish(self.head)
            self.head.style().polish(self.head)
            width = (self.head.width() or 300) - 12        # breathing room before the edge
            self.head.setText(QFontMetrics(self.head.font()).elidedText(
                self.title, Qt.ElideRight, width))
            QPropertyAnimation(self._fade, b"opacity", self, duration=320, startValue=0.0,
                               endValue=1.0, easingCurve=QEasingCurve.OutQuad).start(
                QPropertyAnimation.DeleteWhenStopped)
        out.finished.connect(show_name)
        out.start(QPropertyAnimation.DeleteWhenStopped)

    def _tick(self) -> None:
        view = self.stack.currentIndex()
        if view == UNDO:
            return                                  # paused on screen; time still runs
        if view == FINISH:
            self.over_lab.setText(f"{Countdown.fmt(self.clock.elapsed())} so far · still counting")
            return
        if self.focus_mode:
            for lab in (self.time_lab, self.c_clock):
                lab.setText(Countdown.fmt(self.clock.elapsed()))
            return
        for lab in (self.time_lab, self.c_clock):
            lab.setText(Countdown.fmt(self.clock.remaining()))
        for bar in (self.bar, self.c_bar):
            bar.setValue(int(self.clock.fraction_left() * 1000))
        if self.clock.finished() and not self._beeped:
            self._beeped = True
            self._show(FINISH)                  # opens up from small too: this is where you choose
            self._tick()
            self.raise_()          # visible, but don't steal focus from what you're typing in
            self.beeped.emit()

    def _show(self, view: int) -> None:
        """Switch view and fit the window to it, keeping its bottom-right corner in place, so
        it grows and shrinks in its corner. Hidden views mustn't count towards the size."""
        geo = self.geometry() if self.isVisible() else None
        for i in range(self.stack.count()):
            pol = QSizePolicy.Preferred if i == view else QSizePolicy.Ignored
            self.stack.widget(i).setSizePolicy(pol, pol)
        self.setFixedWidth(COMPACT_W if view == COMPACT else FULL_W)
        self.c_bar.setVisible(not self.focus_mode)          # before sizing: flow has no bar
        if view == COMPACT:
            self.card_lay.setContentsMargins(10, 4, 6, 6)
        else:
            self.card_lay.setContentsMargins(self._full_margins)
        self.stack.setCurrentIndex(view)
        # Height from this view alone. The stack's own height-for-width counts every view,
        # hidden ones included, so the running timer came out as tall as the finish screen
        # (and adjustSize() won't go under 100 px for the small strip).
        self.ensurePolished()                  # styled fonts, or the first measure is wrong
        page, m = self.stack.widget(view), self.card_lay.contentsMargins()
        inner = self.width() - m.left() - m.right() - 2       # 2: the card's border
        h = page.heightForWidth(inner) if page.hasHeightForWidth() else -1
        self.setFixedHeight((h if h > 0 else page.sizeHint().height()) + m.top() + m.bottom() + 2)
        if view == COMPACT:
            self.c_step.setText(QFontMetrics(self.c_step.font()).elidedText(
                self.step, Qt.ElideRight, max(40, self.c_step.width() - 4)))
        if geo is not None:
            self.move(geo.right() - self.width() + 1, geo.bottom() - self.height() + 1)
            self._keep_on_screen()

    def _keep_on_screen(self) -> None:
        """Growing upwards from its corner can push the top off-screen if the timer was
        dragged high up: nudge it back inside the screen it's on."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(max(self.x(), area.left()), area.right() - self.width() + 1)
        y = min(max(self.y(), area.top()), area.bottom() - self.height() + 1)
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def _set_compact(self, on: bool) -> None:
        """The person's choice (M, –, ⤢, a click): remembered for the next timer too."""
        if self.stack.currentIndex() not in (RUN, COMPACT) or self.pad.isVisible():
            return
        self.prefer_compact = on
        self.compact_changed.emit(on)
        self._show(COMPACT if on else RUN)
        self._tick()

    def _settle(self) -> None:
        """Back to the running view the person prefers (after a round, a note, flow)."""
        if self.stack.currentIndex() in (RUN, COMPACT) and not self.pad.isVisible():
            self._show(COMPACT if self.prefer_compact else RUN)
            self._tick()

    # ---- keys (single letters live here, not in QShortcut, so the notepad can type them)
    def keyPressEvent(self, e):
        if self._ending:
            return
        k, view = e.key(), self.stack.currentIndex()
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        enter = k in (Qt.Key_Return, Qt.Key_Enter)
        if view == UNDO:
            if k in (Qt.Key_U, Qt.Key_Escape):        # Esc backs out, as everywhere else
                self._undo()
            elif enter or (shift and k == Qt.Key_D):
                self._finish(DONE)
        elif k == Qt.Key_Escape:
            self._escape()
        elif shift and k == Qt.Key_D:
            self._done()
        elif shift and k == Qt.Key_S:
            self._stop()
        elif view in (RUN, COMPACT) and k == Qt.Key_N:
            self._open_pad()
        elif view in (RUN, COMPACT) and k == Qt.Key_M:
            self._set_compact(view == RUN)
        elif view == FINISH and enter:
            self._keep_going()
        elif view == FINISH and k in (Qt.Key_2, Qt.Key_Plus, Qt.Key_Equal):
            self._another_round()
        else:
            super().keyPressEvent(e)

    # ---- actions
    def _keep_going(self) -> None:
        """Flow: a quiet count-up in purple. No more beeps; stop whenever."""
        self.focus_mode = True
        self._flow_from = self.clock.elapsed()
        self.setStyleSheet(FLOW_QSS)             # the whole window turns purple
        self.bar.hide()
        self.flow_lab.show()
        self._show(RUN)
        self._settle()
        self.setFocus()
        self._tick()

    def _another_round(self) -> None:
        """+2 min: another countdown from now, with a beep at the end."""
        self.clock.extend(self.round_seconds)
        self._beeped = False
        self._show(RUN)
        self._settle()
        self.setFocus()
        self._tick()

    def _stop(self) -> None:
        early = (self.stack.currentIndex() in (RUN, COMPACT) and not self.focus_mode
                 and not self._beeped and self.clock.extensions == 0)
        self._finish(EARLY if early else STOPPED)

    def _escape(self) -> None:
        if self.pad.isVisible():
            self.pad.clear()
            self.pad.hide()
            self._settle()
            self._resize()
            self.setFocus()
        else:
            self._stop()

    def _done(self) -> None:
        if self.stack.currentIndex() == UNDO:
            return
        self._before_undo = self.stack.currentIndex()
        self.pad.hide()
        self._show(UNDO)
        self.setFocus()
        self.undo_timer.start()

    def _undo(self) -> None:
        self.undo_timer.stop()
        self._show(self._before_undo)
        self.setFocus()
        self._tick()

    def _open_pad(self) -> None:
        self.pad.show()                         # opens up from small: there's typing to do
        self._show(RUN)
        self.pad.setFocus()

    def _save_note(self) -> None:
        text = self.pad.text().strip()
        if text:
            self.note.emit(text)
            self.saved.setText(f"saved: {text}")
            self.saved.show()
        self.pad.clear()
        self.pad.hide()
        self._settle()
        self._resize()
        self.setFocus()

    def _finish(self, outcome: str) -> None:
        # Deferred so we never close (and delete) the window from inside its own key or
        # click handling; doing that segfaulted under IBus. The guard stops a double press.
        if self._ending:
            return
        self._ending = True
        self.ticker.stop()
        self.undo_timer.stop()
        elapsed = self.clock.elapsed()
        flow = elapsed - self._flow_from if self.focus_mode else 0.0
        result = (outcome, elapsed, self.clock.extensions + int(self.focus_mode), flow)

        def done() -> None:
            self.finished.emit(*result)
            self.close()
        QTimer.singleShot(0, done)

    # ---- frameless drag
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._drag = self._press - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        moved = (self._press is not None
                 and (e.globalPosition().toPoint() - self._press).manhattanLength() > 4)
        self._drag = self._press = None
        if not moved and self.stack.currentIndex() == COMPACT:
            QTimer.singleShot(0, lambda: self._set_compact(False))     # a click opens it up
