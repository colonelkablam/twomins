"""Wires store + popup + mini timer + tray. The 'instance' process owns timers."""
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import macos, notify
from .core.models import DONE, EARLY, STOPPED
from .core.store import Store
from .ui.menu import add_items
from .ui.mini import MiniTimer
from .ui.popup import Popup


class Controller(QObject):
    def __init__(self, app: QApplication, store: Store, seconds: int = 120,
                 tray: bool = True, resident: bool = False):
        super().__init__()
        self.resident = resident  # --tray: stay running even with no tray icon
        self.app = app
        self.store = store
        self.seconds = seconds
        self.mini: MiniTimer | None = None
        self.popup: Popup | None = None
        self.session_id: int | None = None
        # "At work": unticked by default, held only in the running app (never saved), so a
        # restart or login starts personal. sync_work tells the instance when a popup in
        # another process flips it.
        self.at_work = False
        self.sync_work = None
        self.prefer_compact = False   # small timer: the last choice, held like "At work"
        self.tray = self._make_tray() if tray else None
        self._refresh_stats()
        if macos.IS_MAC and (tray or resident):
            app.applicationStateChanged.connect(self._mac_reopen)
        if tray or resident:                       # the instance watches for a long sleep
            self._last_tick = time.time()
            self._sleep_watch = QTimer(self, interval=60_000, timeout=self._tick)
            self._sleep_watch.start()
            QTimer.singleShot(5_000, self._weekly_backup)   # soon after login, not during it

    # ---- at work / personal
    SLEEP_RESET = 4 * 3600   # asleep longer than this → back to personal

    def set_at_work(self, value: bool) -> None:
        self.at_work = bool(value)
        if getattr(self, "_work_action", None) is not None:
            self._work_action.setChecked(self.at_work)
        if self.sync_work:
            self.sync_work(self.at_work)

    def _tick(self) -> None:
        self._check_sleep()
        self._weekly_backup()

    def _weekly_backup(self) -> None:
        """A copy a week, kept four deep (Store.auto_backup). Silent: never a prompt."""
        try:
            self.store.auto_backup()
        except Exception as e:                     # a full disk mustn't break the app
            print(f"twomin: weekly backup failed: {e}", file=sys.stderr)

    def _check_sleep(self, now: float | None = None) -> None:
        # Timers don't fire while the laptop sleeps, so a big jump in wall-clock time between
        # ticks means it was asleep. A long sleep (evening, overnight) ends the work day.
        now = time.time() if now is None else now
        if now - self._last_tick > self.SLEEP_RESET and self.at_work:
            self.set_at_work(False)
        self._last_tick = now

    def _mac_reopen(self, state) -> None:
        # Mac habit: opening an app that's already running (Spotlight, the Shortcuts hotkey)
        # shows its window. Only when nothing of ours is on screen, so it never interrupts.
        if state != Qt.ApplicationActive or self.busy:
            return
        if any(w.isVisible() for w in self.app.topLevelWidgets()):
            return
        QTimer.singleShot(0, self.show_popup)

    # ---- state the IPC layer asks about
    @property
    def busy(self) -> bool:
        return self.mini is not None

    def keep_alive(self) -> bool:
        return self.busy or self.resident or (self.tray is not None and self.tray.isVisible())

    # ---- popup (only used when this process is the one the hotkey launched)
    def show_popup(self, on_start=None) -> None:
        if self.busy:
            return self.mini.bring_forward()
        if self.popup is None:
            self.popup = Popup(self.store, self.seconds, at_work=self.at_work)
            self.popup.start.connect(on_start or self.start)
            self.popup.work_changed.connect(self.set_at_work)
            self.popup.closed.connect(self._popup_closed)
        self.popup.present()

    def _popup_closed(self) -> None:
        self.popup = None
        if not self.keep_alive():
            self.app.quit()

    # ---- timer
    def start(self, task_id: int, title: str, steps: list[str]) -> None:
        if self.busy:
            return self.mini.bring_forward()
        self.session_id = self.store.start_session(task_id, steps).id
        self.mini = MiniTimer(title, steps, self.seconds, week=week_text(self.store),
                              compact=self.prefer_compact)
        self.mini.compact_changed.connect(lambda on: setattr(self, "prefer_compact", on))
        self._refresh_stats()
        self.mini.note.connect(lambda text: self.store.add_note(task_id, self.session_id, text))
        self.mini.beeped.connect(self._beep)
        self.mini.finished.connect(self._finished)
        self.mini.begin()

    def _beep(self) -> None:
        notify.chime()
        notify.desktop("Two minutes — you started ✓", "Stop here, or keep going if you want to.")

    def _finished(self, outcome: str, seconds: float, extra: int, flow: float) -> None:
        self.store.end_session(self.session_id, seconds, extra, outcome, flow)
        self.mini = None
        self.session_id = None
        week = week_text(self.store) + "."
        flowed = f"✦ {_mins(flow)} in the flow. " if flow else ""
        # Every ending leads with the start; flow is a second reward, named when it happened.
        # The beep already said "you started" on a plain stop, so that one stays quiet.
        if outcome == DONE:
            notify.desktop("Started and finished ✓", flowed + week)
        elif outcome == EARLY:
            notify.desktop("Started ✓ That's the win.", f"Saved for next time. {week}")
        elif flow:
            notify.desktop("Started ✓ and found the flow ✦", flowed + week)
        elif extra:
            notify.desktop("Started ✓", f"You kept going for {_mins(seconds)}. {week}")
        self._refresh_stats()
        if not self.keep_alive():
            self.app.quit()

    def show_history(self) -> None:
        self._step_aside()
        from .ui.history import History
        self._history = History(self.store)     # read-only, so fine even mid-timer
        self._history.show()
        macos.activate()
        self._history.raise_()
        self._history.activateWindow()

    def show_about(self) -> None:
        self._step_aside()
        from .ui.about import About
        self._show_page(About())

    def show_how_to(self) -> None:
        self._step_aside()
        from .ui.about import HowTo
        self._show_page(HowTo())

    def _step_aside(self) -> None:
        """Opening History, Settings, How to use or About from the tray closes the picker: the
        person has switched from starting to something else, and the picker (always on top)
        would otherwise cover the window they just asked for. From ⋯ in the picker these
        windows belong to the picker, so they stack above it instead."""
        if self.popup is not None:
            self.popup.close()

    def _show_page(self, page) -> None:
        self._about = page                       # one read-only page at a time
        page.show()
        macos.activate()
        page.raise_()
        page.activateWindow()

    def show_settings(self) -> None:
        from .ui.settings import Settings
        if self.busy:                      # never reset under a running timer
            return self.mini.bring_forward()
        self._step_aside()
        self._settings = Settings(self.store)
        self._settings.data_changed.connect(self._refresh_stats)
        self._settings.uninstalled.connect(self._uninstalled)
        self._settings.show()
        macos.activate()
        self._settings.raise_()
        self._settings.activateWindow()

    def _uninstalled(self) -> None:
        """Settings has uninstalled us: nothing else to offer. Quits when Settings closes."""
        if self.tray is not None:
            self.tray.hide()

    # ---- tray (GNOME needs the AppIndicator extension; app works without it)
    def _make_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(QIcon(str(notify.ICON)), self)
        tray.setToolTip("twomins")
        menu = QMenu()
        go = QAction("Start twomins", menu, triggered=lambda: self.show_popup())
        self._work_action = QAction("At work", menu, checkable=True,
                                    toggled=lambda v: v != self.at_work and self.set_at_work(v))
        self._stats = QAction("", menu, enabled=False)
        menu.addAction(go)
        menu.addAction(self._work_action)
        menu.addSeparator()
        menu.addAction(self._stats)
        menu.addSeparator()
        add_items(menu, history=self.show_history, how_to=self.show_how_to,
                  settings=self.show_settings, about=self.show_about, quit_=self.app.quit)
        menu.aboutToShow.connect(self._refresh_stats)
        tray.setContextMenu(menu)
        # Linux: left click opens the picker, right click the menu. A Mac menu-bar icon only
        # opens its menu (a click there also sends Trigger, which opened both at once);
        # "Start twomins" is the menu's first item.
        if sys.platform != "darwin":
            tray.activated.connect(
                lambda r: self.show_popup() if r == QSystemTrayIcon.Trigger else None)
        self._menu = menu  # keep a reference
        tray.show()
        return tray

    def _refresh_stats(self) -> None:
        if self.tray is None and not hasattr(self, "_stats"):
            return
        text = week_text(self.store)
        self._stats.setText(text)
        if self.tray is not None:
            self.tray.setToolTip(f"twomins · {text}")


def week_text(store: Store) -> str:
    """'5 starts · 2 flows this week': both rewards, counted up, never a ratio."""
    n = store.starts_since(7)
    f, _ = store.flows_since(7)
    flows = f" · {f} flow{'s' * (f != 1)}" if f else ""
    return f"{n} start{'s' * (n != 1)}{flows} this week"


def _mins(seconds: float) -> str:
    m = int(seconds // 60)
    return f"{m} min" if m else "under a minute"
