"""SQLite persistence. One file, no ORM."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .models import DONE, STOPPED, Session, Task
from .paths import data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    steps TEXT NOT NULL,                 -- newline-separated
    started TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    ended TEXT,
    seconds INTEGER,
    extensions INTEGER DEFAULT 0,
    outcome TEXT
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    session_id INTEGER REFERENCES sessions(id),
    text TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""


# Ordered schema changes. SCHEMA above is version 0; entry i takes the DB to version i+1.
# Append only, never edit an entry that has shipped.
MIGRATIONS = [
    "ALTER TABLE tasks ADD COLUMN let_go INTEGER NOT NULL DEFAULT 0",  # 1: "let it go"
    "ALTER TABLE sessions ADD COLUMN flow_seconds INTEGER NOT NULL DEFAULT 0",  # 2: time in flow
    "ALTER TABLE tasks ADD COLUMN nudge TEXT",  # 3: unused (close-based offer was removed)
    "ALTER TABLE sessions ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0",  # 4: hidden from reuse
    "ALTER TABLE tasks ADD COLUMN work INTEGER NOT NULL DEFAULT 0",  # 5: work side (else personal)
    "ALTER TABLE tasks ADD COLUMN draft TEXT",  # 6: actions typed but not started yet
]

# Open tasks, newest-touched first. "touched" = last start, or creation if never started.
_OPEN = """
    SELECT * FROM (
        SELECT t.id, t.title,
               (SELECT steps FROM sessions s WHERE s.task_id=t.id AND s.hidden=0
                 ORDER BY s.id DESC LIMIT 1),
               (SELECT COUNT(*) FROM sessions s WHERE s.task_id=t.id),
               COALESCE((SELECT MAX(started) FROM sessions s WHERE s.task_id=t.id),
                        t.created) AS touched,
               (SELECT COALESCE(SUM(seconds), 0) FROM sessions s WHERE s.task_id=t.id),
               (SELECT COUNT(*) FROM sessions s WHERE s.task_id=t.id AND s.started >= ?),
               (SELECT COALESCE(SUM(seconds), 0) FROM sessions s
                 WHERE s.task_id=t.id AND s.started >= ?),
               t.work
        FROM tasks t WHERE t.done=0 AND t.let_go=0 AND {where}
    ) WHERE touched >= ? ORDER BY touched DESC LIMIT ?
"""


_BACKUP_NAME = re.compile(r"twomin-(?:(?P<label>.+)-)?(?P<when>\d{8}-\d{6})(?:-\d+)?\.db")


@dataclass
class Backup:
    path: Path
    label: str                 # "before-v0.3.1", "before-restore", "before-reset", or ""
    when: datetime
    size: int                  # bytes
    starts: int | None         # None: the file can't be read
    newer: bool                # made by a newer twomins than this one: can't be restored


def human_size(n: int) -> str:
    """1536 -> "2 KB". Whole KB below a megabyte, one decimal above."""
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _peek(path: Path) -> tuple[int | None, int]:
    """(starts, schema version) of a database file, opened read-only."""
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            return db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], version
        finally:
            db.close()
    except sqlite3.Error:
        return None, 0


def default_path() -> Path:
    return data_dir() / "twomin.db"


class Store:
    def __init__(self, path: Path | str | None = None):
        path = Path(path) if path else default_path()
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(str(path), timeout=5)
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        # IMMEDIATE lock + re-read: the hotkey process and the instance may open the DB at once.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            for i, sql in enumerate(MIGRATIONS[version:], start=version):
                self.db.execute(sql)
                self.db.execute(f"PRAGMA user_version = {i + 1}")
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    # ---- tasks
    def add_task(self, title: str, work: bool = False) -> Task:
        cur = self.db.execute("INSERT INTO tasks(title, work) VALUES (?, ?)",
                              (title.strip(), int(work)))
        self.db.commit()
        return Task(cur.lastrowid, title.strip(), work=work)

    def set_work(self, task_id: int, work: bool) -> None:
        self.db.execute("UPDATE tasks SET work=? WHERE id=?", (int(work), task_id))
        self.db.commit()

    def _query_open(self, where: str, args: tuple, fresh_days: int | None, limit: int) -> list[Task]:
        since = "" if fresh_days is None else _ago(fresh_days)
        week = _ago(7)
        rows = self.db.execute(_OPEN.format(where=where), (week, week, *args, since, limit)).fetchall()
        return [Task(r[0], r[1], (r[2] or "").split("\n")[0] or None, r[3], r[5], r[6], r[7],
                     bool(r[8])) for r in rows]

    @staticmethod
    def _side(work: bool | None) -> tuple[str, tuple]:
        """SQL filter for one side (work / personal), or both when `work` is None."""
        return ("1", ()) if work is None else ("t.work=?", (int(work),))

    def open_tasks(self, limit: int = 5, fresh_days: int | None = 14,
                   work: bool | None = None) -> list[Task]:
        """The short list the picker shows: recently touched open tasks only.

        Older ones quietly fade from view (never flagged) but stay findable by typing.
        `work`: True = work side, False = personal, None = both.
        """
        where, args = self._side(work)
        return self._query_open(where, args, fresh_days, limit)

    def search_open(self, text: str, limit: int = 20, work: bool | None = None) -> list[Task]:
        """Open tasks whose title contains `text` (case-insensitive), faded ones included."""
        like = "%" + text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        side, args = self._side(work)
        return self._query_open(f"t.title LIKE ? ESCAPE '\\' AND {side}", (like, *args), None, limit)

    def count_open(self, work: bool | None = None) -> int:
        side, args = self._side(work)
        return self.db.execute(
            f"SELECT COUNT(*) FROM tasks t WHERE done=0 AND let_go=0 AND {side}", args).fetchone()[0]

    def rename_task(self, task_id: int, title: str) -> None:
        self.db.execute("UPDATE tasks SET title=? WHERE id=?", (title.strip(), task_id))
        self.db.commit()

    def let_go(self, task_id: int) -> None:
        """Drop a task you no longer want to start. Not 'done', not a failure; history kept."""
        self.db.execute("UPDATE tasks SET let_go=1 WHERE id=?", (task_id,))
        self.db.commit()

    def mark_done(self, task_id: int) -> None:
        self.db.execute("UPDATE tasks SET done=1 WHERE id=?", (task_id,))
        self.db.commit()

    def save_draft(self, task_id: int, steps: list[str]) -> None:
        """Keep the actions typed for a task that wasn't started, for next time. Empty clears."""
        text = "\n".join(steps).strip()
        self.db.execute("UPDATE tasks SET draft=? WHERE id=?", (text or None, task_id))
        self.db.commit()

    def draft(self, task_id: int) -> list[str]:
        row = self.db.execute("SELECT draft FROM tasks WHERE id=?", (task_id,)).fetchone()
        return row[0].split("\n") if row and row[0] else []

    # ---- sessions
    def start_session(self, task_id: int, steps: list[str]) -> Session:
        cur = self.db.execute(
            "INSERT INTO sessions(task_id, steps) VALUES (?, ?)",
            (task_id, "\n".join(steps)),
        )
        self.db.execute("UPDATE tasks SET draft=NULL WHERE id=?", (task_id,))   # started: used
        self.db.commit()
        return Session(cur.lastrowid, task_id, steps)

    def recent_steps(self, task_id: int, limit: int = 10) -> list[tuple[str, list[str], int, int]]:
        """Past actions for a task: each distinct step set, newest first.

        Returns (last_started, steps, total_seconds, times) per distinct step set. Nothing is
        ever dismissed: a stopped action is still here to pick up again.
        """
        out: dict[str, list] = {}
        for started, steps, secs in self.db.execute(
            "SELECT started, steps, COALESCE(seconds, 0) FROM sessions "
            "WHERE task_id=? AND hidden=0 ORDER BY id DESC", (task_id,)
        ):
            if not steps:
                continue
            if steps in out:
                out[steps][2] += secs
                out[steps][3] += 1
            elif len(out) < limit:
                out[steps] = [started, steps.split("\n"), secs, 1]
        return [tuple(v) for v in out.values()]

    def hide_steps(self, task_id: int, steps: list[str]) -> None:
        """Hide an earlier action from the reuse list. Its starts and time still count."""
        self.db.execute("UPDATE sessions SET hidden=1 WHERE task_id=? AND steps=?",
                        (task_id, "\n".join(steps)))
        self.db.commit()

    def rename_steps(self, task_id: int, old: list[str], new: list[str]) -> None:
        """Reword an earlier action (e.g. a typo) everywhere it was used for this task."""
        self.db.execute("UPDATE sessions SET steps=? WHERE task_id=? AND steps=?",
                        ("\n".join(s.strip() for s in new), task_id, "\n".join(old)))
        self.db.commit()

    def task_totals(self, task_id: int) -> tuple[int, int]:
        """(starts, total seconds) for a task. Only ever goes up."""
        n, secs = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(seconds), 0) FROM sessions WHERE task_id=?",
            (task_id,)).fetchone()
        return n, secs

    def end_session(self, session_id: int, seconds: float, extensions: int, outcome: str,
                    flow_seconds: float = 0) -> None:
        self.db.execute(
            """UPDATE sessions SET ended=datetime('now','localtime'),
               seconds=?, extensions=?, outcome=?, flow_seconds=? WHERE id=?""",
            (int(seconds), extensions, outcome, int(flow_seconds), session_id),
        )
        if outcome == DONE:
            self.db.execute(
                "UPDATE tasks SET done=1 WHERE id=(SELECT task_id FROM sessions WHERE id=?)",
                (session_id,),
            )
        self.db.commit()

    # ---- settings: reset everything (a backup copy is always made first)
    def backup_dir(self) -> Path:
        base = Path(self.path).parent if str(self.path) != ":memory:" else Path.cwd()
        return base / "backups"

    def backup(self, backup_dir: Path | None = None, label: str = "") -> Path:
        """Copy the whole database to backups/twomin-<label->date-time.db. Returns the file."""
        folder = Path(backup_dir) if backup_dir else self.backup_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"twomin-{label + '-' if label else ''}{datetime.now():%Y%m%d-%H%M%S}"
        dest, n = folder / f"{stem}.db", 2
        while dest.exists():                          # two in one second: never overwrite one
            dest, n = folder / f"{stem}-{n}.db", n + 1
        out = sqlite3.connect(str(dest))
        try:
            self.db.backup(out)
        finally:
            out.close()
        return dest

    def reset(self, backup_dir: Path | None = None) -> Path:
        """Back up the whole database, then delete every task, start and note.

        Returns the backup file. Schema and migrations stay, so the app carries on as new.
        """
        dest = self.backup(backup_dir, label="before-reset")
        self.db.executescript("DELETE FROM notes; DELETE FROM sessions; DELETE FROM tasks;")
        self.db.commit()
        return dest

    def backups(self) -> list[Backup]:
        """Every backup copy, newest first."""
        found = []
        folder = self.backup_dir()
        for p in folder.glob("twomin-*.db") if folder.is_dir() else ():
            m = _BACKUP_NAME.fullmatch(p.name)
            if not m:
                continue
            starts, version = _peek(p)
            found.append(Backup(p, m["label"] or "", datetime.strptime(m["when"], "%Y%m%d-%H%M%S"),
                                p.stat().st_size, starts, version > len(MIGRATIONS)))
        return sorted(found, key=lambda b: (b.when, b.path.name), reverse=True)

    WEEKLY = "weekly"

    def auto_backup(self, now: datetime | None = None, every_days: int = 7,
                    keep: int = 4) -> Path | None:
        """Save a "weekly" copy if the newest backup of any kind is older than `every_days`,
        then keep only the newest `keep` weekly ones. Other backups are never pruned. Cheap
        enough to call every minute: it reads file names, not files. Returns the new copy."""
        if str(self.path) == ":memory:":
            return None
        now = now or datetime.now()
        folder = self.backup_dir()
        dated = []
        for p in folder.glob("twomin-*.db") if folder.is_dir() else ():
            m = _BACKUP_NAME.fullmatch(p.name)
            if m:
                dated.append((datetime.strptime(m["when"], "%Y%m%d-%H%M%S"), m["label"] or "", p))
        made = None
        if not dated or now - max(d for d, _, _ in dated) > timedelta(days=every_days):
            if self.db.execute("SELECT EXISTS(SELECT 1 FROM tasks)").fetchone()[0]:  # not empty
                made = self.backup(label=self.WEEKLY)
                dated.append((now, self.WEEKLY, made))
        weekly = sorted((d for d in dated if d[1] == self.WEEKLY), key=lambda d: d[0], reverse=True)
        for _, _, p in weekly[keep:]:
            p.unlink(missing_ok=True)
        return made

    def delete_backup(self, path: Path) -> None:
        """Delete one backup copy. Only ever a backup file in this store's backups folder."""
        path = Path(path)
        if path.parent.resolve() != self.backup_dir().resolve() or not _BACKUP_NAME.fullmatch(path.name):
            raise ValueError(f"{path.name} isn't one of the backups")
        path.unlink(missing_ok=True)

    def sizes(self) -> tuple[int, int]:
        """(bytes in the database, bytes in all its backups)."""
        db = Path(self.path).stat().st_size if str(self.path) != ":memory:" else 0
        folder = self.backup_dir()
        return db, sum(p.stat().st_size for p in folder.glob("*.db")) if folder.is_dir() else 0

    def restore(self, path: Path) -> Path:
        """Replace everything with a backup copy. The current data is backed up first, so a
        restore can itself be undone. Returns that new backup.

        Copies into the open connection (SQLite's backup API), so nothing needs restarting.
        An older copy is brought up to date by the migrations; a newer one is refused.
        """
        path = Path(path)
        starts, version = _peek(path)
        if starts is None:
            raise ValueError("that backup can't be read")
        if version > len(MIGRATIONS):
            raise ValueError("that backup is from a newer version of twomins")
        dest = self.backup(label="before-restore")
        src = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            src.backup(self.db)
        finally:
            src.close()
        self._migrate()
        return dest

    def close_orphans(self) -> int:
        """End sessions left open by a crash or logout. They still count as starts.

        Only call this from the process that owns timers (the instance) at startup,
        or it would close a timer that is still running in another process.
        """
        cur = self.db.execute(
            "UPDATE sessions SET ended=started, outcome=? WHERE ended IS NULL", (STOPPED,))
        self.db.commit()
        return cur.rowcount

    # ---- notes (the sticky pad)
    def add_note(self, task_id: int, session_id: int | None, text: str) -> None:
        self.db.execute(
            "INSERT INTO notes(task_id, session_id, text) VALUES (?,?,?)",
            (task_id, session_id, text.strip()),
        )
        self.db.commit()

    def notes_for(self, task_id: int) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT text FROM notes WHERE task_id=? ORDER BY id", (task_id,))]

    # ---- history: a record of starts, for reading (nothing here edits anything)
    def history(self, text: str = "", limit: int = 500) -> list[dict]:
        """Every task that has been started, newest start first; open, done or let go.

        `text` matches the task title, any action typed for it, or its notes.
        """
        args: tuple = ()
        match = ""
        if text.strip():
            like = "%" + text.strip().replace("\\", "\\\\").replace("%", "\\%") \
                .replace("_", "\\_") + "%"
            match = ("AND (t.title LIKE ? ESCAPE '\\' "
                     "OR EXISTS (SELECT 1 FROM sessions x WHERE x.task_id=t.id "
                     "AND x.steps LIKE ? ESCAPE '\\') "
                     "OR EXISTS (SELECT 1 FROM notes n WHERE n.task_id=t.id "
                     "AND n.text LIKE ? ESCAPE '\\'))")
            args = (like, like, like)
        rows = self.db.execute(f"""
            SELECT t.id, t.title, t.work, t.done, t.let_go, COUNT(s.id),
                   COALESCE(SUM(s.seconds), 0), COALESCE(SUM(s.flow_seconds), 0), MAX(s.started)
            FROM tasks t JOIN sessions s ON s.task_id=t.id
            WHERE 1 {match}
            GROUP BY t.id ORDER BY MAX(s.started) DESC LIMIT ?""", (*args, limit)).fetchall()
        keys = ("id", "title", "work", "done", "let_go", "starts", "seconds", "flow_seconds", "last")
        return [dict(zip(keys, r)) for r in rows]

    def sessions_for(self, task_id: int) -> list[dict]:
        """One task's starts, newest first, each with its actions and the notes made in it.

        Notes not tied to a start come last as a start-less entry (started=None).
        """
        out = []
        for sid, started, steps, secs, flow, outcome in self.db.execute(
                "SELECT id, started, steps, COALESCE(seconds, 0), flow_seconds, outcome "
                "FROM sessions WHERE task_id=? ORDER BY id DESC", (task_id,)):
            notes = [r[0] for r in self.db.execute(
                "SELECT text FROM notes WHERE session_id=? ORDER BY id", (sid,))]
            out.append({"started": started, "steps": [x for x in steps.split("\n") if x],
                        "seconds": secs, "flow_seconds": flow, "outcome": outcome,
                        "notes": notes})
        loose = [r[0] for r in self.db.execute(
            "SELECT text FROM notes WHERE task_id=? AND session_id IS NULL ORDER BY id",
            (task_id,))]
        if loose:
            out.append({"started": None, "steps": [], "seconds": 0, "flow_seconds": 0,
                        "outcome": None, "notes": loose})
        return out

    # ---- stats: count STARTS, not completions
    def flows_since(self, days: int = 7) -> tuple[int, int]:
        """(sessions that reached flow, total seconds in flow). A second reward, counted up."""
        n, secs = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(flow_seconds), 0) FROM sessions "
            "WHERE flow_seconds > 0 AND started >= ?", (_ago(days),)).fetchone()
        return n, secs

    def time_since(self, days: int = 7) -> int:
        """Seconds spent across all starts in the last `days` days."""
        return self.db.execute(
            "SELECT COALESCE(SUM(seconds), 0) FROM sessions WHERE started >= ?",
            (_ago(days),)).fetchone()[0]

    def done_since(self, days: int = 7) -> int:
        """Whole tasks finished in the last `days` days (an undone "done" doesn't count)."""
        return self.db.execute(
            "SELECT COUNT(DISTINCT s.task_id) FROM sessions s JOIN tasks t ON t.id=s.task_id "
            "WHERE s.outcome=? AND t.done=1 AND s.ended >= ?", (DONE, _ago(days))).fetchone()[0]

    def starts_since(self, days: int = 7) -> int:
        since = _ago(days)
        return self.db.execute(
            "SELECT COUNT(*) FROM sessions WHERE started >= ?", (since,)
        ).fetchone()[0]


def _ago(days: int) -> str:
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
