"""History: a record of starts, for reading. Kept out of the start flow, like Settings.

Every task that was ever started, newest first (open, done or let go), with a search box
that matches titles, actions and notes. Choosing one shows its starts: when, what you did,
how long, flow, notes. Nothing here edits anything, and nothing can go down.
Window-modal (open(), not exec()) and never closed from inside its own handlers.
"""
from __future__ import annotations

from datetime import datetime
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from ..core.models import DONE
from ..core.store import Store, _ago
from .popup import _dur, _plural
from .style import FLOW, LEAF, MUTED, keys


def _when(stamp: str) -> str:
    """'2026-12-03 13:18:02' → 'Thu 3 Dec, 13:18'."""
    d = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    return f"{d:%a} {d.day} {d:%b}, {d:%H:%M}"


def _label(text: str, name: str, wrap: bool = True) -> QLabel:
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(wrap)
    return lab


class History(QDialog):
    def __init__(self, store: Store, parent=None):
        super().__init__(parent, Qt.Window)   # ordinary window: only the timer (and picker) stay on top
        self.setWindowTitle("twomins history")
        self.resize(860, 560)
        self.store = store

        self.search = QLineEdit(placeholderText="Search tasks, actions and notes",
                                objectName="ask")
        self.list = QListWidget(objectName="history")
        self.list.setFocusPolicy(Qt.StrongFocus)
        self.none = _label("", "empty")
        self.none.setAlignment(Qt.AlignCenter)
        self.detail = _label("", "detail")
        self.detail.setTextFormat(Qt.RichText)
        self.detail.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        scroll = QScrollArea(objectName="detail")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        holder = QWidget(objectName="detailbody")
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(18, 4, 8, 4)
        hl.addWidget(self.detail)
        hl.addStretch(1)
        scroll.setWidget(holder)
        footer = _label(keys(("↓↑", "list"), ("Esc", "close")), "keys")
        footer.setTextFormat(Qt.RichText)
        close = QPushButton("Close", objectName="quiet")
        close.setFocusPolicy(Qt.NoFocus)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 14)
        lay.setSpacing(10)
        lay.addWidget(_label("History", "hero"))
        lay.addWidget(self.search)
        body = QHBoxLayout()
        body.setSpacing(12)
        left = QVBoxLayout()
        left.addWidget(self.list, 1)
        left.addWidget(self.none, 1)
        body.addLayout(left, 5)
        body.addWidget(scroll, 6)
        lay.addLayout(body, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(footer, 1)
        bottom.addWidget(close)
        lay.addLayout(bottom)

        self.search.textChanged.connect(self.reload)
        self.search.installEventFilter(self)
        self.list.currentItemChanged.connect(lambda it, _: self._show(it))
        close.clicked.connect(lambda: QTimer.singleShot(0, self.accept))
        self.reload()

    def reload(self, *_) -> None:
        self.list.clear()
        rows = self.store.history(self.search.text())
        week = _ago(7)
        group = None
        for r in rows:
            g = "This week" if r["last"] >= week else "Earlier"
            if g != group:                       # a quiet heading, not selectable
                group = g
                head = QListWidgetItem(g)
                head.setFlags(Qt.NoItemFlags)
                self.list.addItem(head)
            self._row(r)
        empty = not rows
        self.list.setVisible(not empty)
        self.none.setVisible(empty)
        self.none.setText("Nothing matches." if self.search.text().strip()
                          else "Your starts will show up here.")
        if empty:
            self.detail.setText("")
        else:
            self.list.setCurrentRow(1)           # row 0 is a heading

    def _row(self, r: dict) -> None:
        row = QWidget(objectName="row")
        rl = QVBoxLayout(row)
        rl.setContentsMargins(12, 7, 12, 7)
        rl.setSpacing(2)
        rl.addWidget(_label(r["title"], "rowtitle", wrap=False))
        meta = _label(self._tally(r), "rowmeta", wrap=False)
        meta.setTextFormat(Qt.RichText)
        rl.addWidget(meta)
        it = QListWidgetItem()
        it.setData(Qt.UserRole, r)
        it.setSizeHint(row.sizeHint())
        self.list.addItem(it)                    # setItemWidget needs it in the list first
        self.list.setItemWidget(it, row)

    @staticmethod
    def _tally(r: dict) -> str:
        bits = [f"{_plural(r['starts'], 'start')}, {_dur(r['seconds'])}"]
        if r["flow_seconds"]:
            bits.append(f'<span style="color:{FLOW}">✦ flow</span>')
        if r["done"]:
            bits.append(f'<span style="color:{LEAF}">✓ done</span>')
        elif r["let_go"]:
            bits.append("let go")
        return "&nbsp;&nbsp;".join(bits)

    def _show(self, it: QListWidgetItem | None) -> None:
        r = it.data(Qt.UserRole) if it else None
        if not r:
            return
        side = "Work" if r["work"] else "Personal"
        html = [f'<p style="font-size:large"><b>{escape(r["title"])}</b></p>',
                f'<p style="color:{MUTED}">{side}&nbsp;&nbsp;·&nbsp;&nbsp;{self._tally(r)}</p>']
        for s in self.store.sessions_for(r["id"]):
            if s["started"] is None:
                html.append(f'<p style="color:{MUTED}"><b>Notes</b></p>')
            else:
                extra = ""
                if s["flow_seconds"]:
                    extra += f'&nbsp;&nbsp;<span style="color:{FLOW}">✦ {_dur(s["flow_seconds"])} flow</span>'
                if s["outcome"] == DONE:
                    extra += f'&nbsp;&nbsp;<span style="color:{LEAF}">✓ done</span>'
                html.append(f'<p style="color:{MUTED}; margin-top:14px">{_when(s["started"])}'
                            f'&nbsp;&nbsp;·&nbsp;&nbsp;{_dur(s["seconds"])}{extra}</p>')
                if s["steps"]:
                    html.append("<p>" + "<br>".join(
                        ("→ " if i == 0 else "&nbsp;&nbsp;then ") + escape(x)
                        for i, x in enumerate(s["steps"])) + "</p>")
            for n in s["notes"]:
                html.append(f'<p style="color:{MUTED}">✎ {escape(n).replace(chr(10), "<br>")}</p>')
        self.detail.setText("".join(html))

    def eventFilter(self, obj, ev):
        # ↓↑ from the search box move through the list, so you never need the mouse.
        if obj is self.search and ev.type() == ev.Type.KeyPress \
                and ev.key() in (Qt.Key_Down, Qt.Key_Up) and self.list.count():
            row = self.list.currentRow() + (1 if ev.key() == Qt.Key_Down else -1)
            while 0 <= row < self.list.count() and not self.list.item(row).data(Qt.UserRole):
                row += 1 if ev.key() == Qt.Key_Down else -1      # skip headings
            if 0 <= row < self.list.count():
                self.list.setCurrentRow(row)
            return True
        return super().eventFilter(obj, ev)
