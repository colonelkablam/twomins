"""Scripted UI run: every screen, the Ctrl/Alt shortcuts, screenshots. Used by CI on Linux and macOS.

    .venv/bin/python scripts/smoke_ui.py OUT_DIR

Uses a throwaway database (XDG_DATA_HOME is pointed at a temp folder), so it never touches
real data. Exits non-zero if a check fails. It can't check the global hotkey, focus from
another app, IBus or how it feels: those need a real desktop.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

from twomin import macos, notify                                # noqa: E402
from twomin.core.models import STOPPED                          # noqa: E402
from twomin.core.store import Store                             # noqa: E402
from twomin.ui.mini import MiniTimer                            # noqa: E402
from twomin.ui.popup import Popup                               # noqa: E402
from twomin.ui.style import QSS, load_fonts                     # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "smoke-out")
OUT.mkdir(parents=True, exist_ok=True)
CTRL = Qt.MetaModifier if sys.platform == "darwin" else Qt.ControlModifier   # see ui/shortcut.py
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def shot(widget, name: str) -> None:
    QTest.qWait(150)
    widget.grab().save(str(OUT / f"{name}.png"))


def wait_for(cond, ms: int = 5000) -> bool:
    for _ in range(ms // 50):
        if cond():
            return True
        QTest.qWait(50)
    return cond()


def refocus(window) -> None:
    """Shortcuts only reach the active window: after closing a dialog, wait for it to return."""
    window.activateWindow()
    QTest.qWaitForWindowActive(window, 3000)


app = QApplication([])
load_fonts()
app.setStyleSheet(QSS)
macos.hide_dock_icon()
print("platform:", app.platformName(), sys.platform)

store = Store()
for title, steps in (("Send ebay parcel", ["find a box"]), ("Solar panel form", ["open the email"])):
    t = store.add_task(title)
    s = store.start_session(t.id, steps)
    store.end_session(s.id, 150, 0, STOPPED)
store.add_task("Book car service")

popup = Popup(store, 120)
popup.present()
check(QTest.qWaitForWindowExposed(popup), "picker shows")
QTest.qWaitForWindowActive(popup, 3000)
check(popup.isActiveWindow(), "picker is the active window")
shot(popup, "1-picker")

pick = popup.pick
QTest.keyClick(pick.edit, Qt.Key_H, CTRL)
check(wait_for(lambda: getattr(pick, "_history", None) is not None and pick._history.isVisible()),
      "Ctrl+H opens history")
if getattr(pick, "_history", None):
    shot(pick._history, "2-history")
    pick._history.close()
    QTest.qWait(100)

refocus(popup)
QTest.keyClick(pick.edit, Qt.Key_Comma, CTRL)
settings = getattr(pick, "_settings", None)
check(wait_for(lambda: getattr(pick, "_settings", None) is not None and pick._settings.isVisible()),
      "Ctrl+, opens settings")
settings = getattr(pick, "_settings", None)
if settings:
    check(settings.version.text().startswith("twomins "), f"version shown: {settings.version.text()}")
    settings.check_btn.click()
    check(wait_for(lambda: settings.update_note.text() not in ("", "Checking…"), 40000),
          f"update check answers: {settings.update_note.text()}")
    shot(settings, "3-settings")
    settings.close()
    QTest.qWait(100)

refocus(popup)
pick.edit.setText("Send ebay parcel")
QTest.keyClick(pick.edit, Qt.Key_Return)
check(wait_for(lambda: popup.stack.currentWidget() is popup.shrink), "Enter goes to the actions screen")
shrink = popup.shrink
shrink.step1.setText("walk to the cupboard")
refocus(popup)
QTest.keyClick(shrink.step1, Qt.Key_H, Qt.AltModifier)
check(wait_for(lambda: shrink.cut_lab.isVisible(), 2000), "Alt+H asks for half")
check(shrink.step1.text() == "", f"Alt+H typed nothing into the box ({shrink.step1.text()!r})")
shot(popup, "4-actions")
popup.close()

mini = MiniTimer("Send ebay parcel", ["find a box", "print the label"], 2, week="3 starts this week")
mini.begin()
check(QTest.qWaitForWindowExposed(mini), "timer shows")
shot(mini, "5-timer")
corner = mini.geometry().bottomRight()
QTest.keyClick(mini, Qt.Key_M)
check(mini.stack.currentIndex() == 3 and mini.height() < 80, f"M makes it small ({mini.width()}x{mini.height()})")
check(mini.geometry().bottomRight() == corner, "small timer stays in its corner")
shot(mini, "5b-timer-small")
check(wait_for(lambda: mini.stack.currentIndex() == 1, 6000), "timer beeps into the after-beep screen")
check(mini.height() > 200, "the beep opens the small timer up")
shot(mini, "6-after-beep")
mini.close()

from twomin.ui.about import About                               # noqa: E402
about = About()
about.show()
check(QTest.qWaitForWindowExposed(about), "about shows")
shot(about, "7-about")
about.close()

notify.chime()
notify.desktop("twomins smoke test", "If you can see this, notifications work.")
QTest.qWait(500)

print(f"screenshots in {OUT}")
if failures:
    print(f"{len(failures)} failed:", *failures, sep="\n  ")
    sys.exit(1)
print("all ok")
