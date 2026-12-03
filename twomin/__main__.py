"""Entry point + single-instance handling.

How it fits together:
  * The first process to start becomes the *instance*: it owns the tray and any running timer.
  * The hotkey launches a fresh process. If an instance exists, that new process shows the
    popup itself (new processes get keyboard focus reliably on GNOME), then hands the
    chosen task to the instance and exits.
  * If a timer is already running, the hotkey just brings it forward.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import tomllib

from .core.paths import config_file, data_dir

SERVER = f"twomin-{os.getuid()}"
CONFIG = config_file()


def _prefer_xwayland() -> None:
    # GNOME Wayland ignores "always on top" from native Wayland apps; XWayland honours it.
    if (os.environ.get("XDG_SESSION_TYPE") == "wayland"
            and "QT_QPA_PLATFORM" not in os.environ
            and not os.environ.get("TWOMIN_NATIVE_WAYLAND")):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def _load_config() -> dict:
    try:
        return tomllib.loads(CONFIG.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _request(msg: dict, timeout: int = 1000) -> dict | None:
    from PySide6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(SERVER)
    if not sock.waitForConnected(300):
        return None
    sock.write((json.dumps(msg) + "\n").encode())
    sock.waitForBytesWritten(timeout)
    if not sock.waitForReadyRead(timeout):
        return None
    try:
        return json.loads(bytes(sock.readAll()).decode() or "{}")
    finally:
        sock.disconnectFromServer()


def _serve(ctrl, app):
    from PySide6.QtNetwork import QLocalServer
    QLocalServer.removeServer(SERVER)  # clear a stale socket from a crash
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.UserAccessOption)

    def handle(sock):
        try:
            msg = json.loads(bytes(sock.readLine()).decode())
        except ValueError:
            msg = {}
        cmd, reply = msg.get("cmd"), {"ok": True}
        if cmd == "status":
            reply["busy"] = ctrl.busy
            reply["at_work"] = ctrl.at_work
        elif cmd == "set_work":
            ctrl.set_at_work(bool(msg.get("value")))
        elif cmd == "raise" and ctrl.busy:
            ctrl.mini.bring_forward()
        elif cmd == "start":
            ctrl.start(msg["task_id"], msg["title"], msg["steps"])
        elif cmd == "show":
            ctrl.show_popup()
        elif cmd == "quit":
            app.quit()
        sock.write((json.dumps(reply) + "\n").encode())
        sock.flush()
        sock.disconnectFromServer()

    def on_conn():
        sock = server.nextPendingConnection()
        sock.readyRead.connect(lambda: sock.canReadLine() and handle(sock))

    server.newConnection.connect(on_conn)
    server.listen(SERVER)
    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="twomin", description="Two-minute start timer")
    ap.add_argument("--tray", action="store_true", help="start hidden (use at login)")
    ap.add_argument("--quit", action="store_true", help="stop the running instance")
    ap.add_argument("--seconds", type=int, help="timer length (default 120)")
    ap.add_argument("--version", action="store_true", help="print the version")
    ap.add_argument("--update", action="store_true", help="update a release copy to the newest release")
    ap.add_argument("--restart", action="store_true", help="replace the running instance (after an update)")
    args = ap.parse_args(argv)

    if args.version:
        from .core.updates import version
        print(f"twomins {version()}")
        return 0

    _prefer_xwayland()
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from . import macos, notify
    from .app import Controller
    from .core.store import Store
    from .ui.style import QSS, load_fonts

    app = QApplication(sys.argv[:1])
    app.setApplicationName("twomin")
    app.setDesktopFileName("twomin")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(notify.ICON)))
    macos.hide_dock_icon()                        # menu-bar app on a Mac
    load_fonts()
    app.setStyleSheet(QSS)
    seconds = args.seconds or int(_load_config().get("seconds", 120))

    status = _request({"cmd": "status"})

    if args.quit:
        if status is not None:
            _request({"cmd": "quit"})
        return 0

    if args.update:
        return _update_cli(status is not None)

    if args.restart:                     # stop the instance, start a fresh one in the background
        if status is not None and not _stop_instance():
            print("twomins is still running (a timer?). Try again when it's done.", file=sys.stderr)
            return 1
        subprocess.Popen([sys.executable, "-m", "twomin", "--tray"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0

    lock = None                                  # held for the life of the instance
    if status is None:
        status, lock = _elect()
        if status is None and lock is None:
            print("Another twomins is starting up. Try again in a moment.", file=sys.stderr)
            return 1

    if status is not None:                       # an instance is already running
        if args.tray:
            return 0
        if status.get("busy"):
            _request({"cmd": "raise"})
            return 0
        # Client mode: show the popup here, hand the result to the instance.
        ctrl = Controller(app, Store(), seconds, tray=False)
        ctrl.at_work = bool(status.get("at_work"))       # the instance holds the truth
        ctrl.sync_work = lambda v: _request({"cmd": "set_work", "value": v})

        def hand_off(task_id, title, steps):
            if _request({"cmd": "start", "task_id": task_id, "title": title, "steps": steps}) is None:
                ctrl.start(task_id, title, steps)   # instance vanished: run it ourselves
                return
            app.quit()

        ctrl.show_popup(on_start=hand_off)
        return _run(app)

    # No instance: become it.
    store = Store()
    store.close_orphans()          # timers lost to a crash/logout: still starts, now ended
    ctrl = Controller(app, store, seconds, tray=True, resident=args.tray)
    server = _serve(ctrl, app)  # noqa: F841 (keep a reference)
    if not args.tray:
        ctrl.show_popup()
    return _run(app)


def _run(app) -> int:
    code = app.exec()
    _tidy_exit(app)
    return code


def _tidy_exit(app) -> None:
    """Delete our windows while Qt is still up. Left to Python's shutdown, a window held by
    the controller (History or About opened twice, then Quit) is freed after QApplication and
    the process segfaults on the way out."""
    from PySide6.QtCore import QCoreApplication, QEvent
    for w in app.topLevelWidgets():
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def _elect(wait: float = 5.0):
    """Decide who becomes the instance: whoever holds the lock file.

    Asking "is anyone there?" isn't enough: two processes starting together (login item +
    hotkey, or + the installer) both hear nothing and both took over. Returns (status, None)
    if another process is or becomes the instance, (None, lock) if we are it.
    """
    import fcntl
    path = data_dir() / "instance.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "w")
    end = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return None, f
        except OSError:
            pass
        status = _request({"cmd": "status"})
        if status is not None or time.monotonic() > end:
            f.close()
            return status, None
        time.sleep(0.1)


def _stop_instance(wait: float = 5.0) -> bool:
    _request({"cmd": "quit"})
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if _request({"cmd": "status"}) is None:
            return True
        time.sleep(0.1)
    return False


def _update_cli(running: bool) -> int:
    from .core import updates
    from .core.store import Store
    c = updates.check()
    if c.state != updates.NEWER:
        print({updates.CURRENT: f"twomins {c.current} is the newest version.",
               updates.DEV: f"twomins {c.current} is a development copy: update it with git pull.",
               updates.NO_GIT: "This copy wasn't installed with git, so it can't update itself.",
               updates.OFFLINE: "Couldn't reach GitHub. Try again later."}[c.state])
        return 0 if c.state in (updates.CURRENT, updates.DEV) else 1
    if running and _request({"cmd": "status"}).get("busy"):
        print("A timer is running. Update when it's done.", file=sys.stderr)
        return 1
    backup = Store().backup(label=f"before-{c.latest}")
    print(f"Updating {c.current} → {c.latest[1:]} (data backed up to {backup})")
    try:
        updates.update(c.latest)
    except updates.UpdateError as e:
        print(f"Couldn't update ({e}). Nothing was changed.", file=sys.stderr)
        return 1
    print(f"Updated. What's new: {updates.release_url(c.latest)}")
    if running:
        updates.spawn_restart()
    return 0


if __name__ == "__main__":
    sys.exit(main())
