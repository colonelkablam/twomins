from twomin.core.timer import Countdown
import sqlite3
from pathlib import Path

from twomin.core.store import MIGRATIONS, Store
from twomin.core.models import DONE, STOPPED


def test_countdown():
    t = [0.0]
    c = Countdown(120, clock=lambda: t[0])
    c.start()
    assert c.fmt(c.remaining()) == "2:00"
    t[0] = 119.5; assert not c.finished() and c.fmt(c.remaining()) == "0:01"
    t[0] = 125; assert c.finished()
    c.extend(120)                      # +2 from now, overshoot absorbed
    assert abs(c.remaining() - 120) < 1e-9 and c.extensions == 1


def test_store():
    s = Store(":memory:")
    a = s.add_task("Book car service")
    b = s.add_task("Sort laundry")
    sess = s.start_session(a.id, ["Search service centres near me", "Write top 2 on pad"])
    s.add_note(a.id, sess.id, "Smith's Garage - online booking")
    s.end_session(sess.id, 130, 0, STOPPED)
    tasks = s.open_tasks()
    assert tasks[0].id == a.id and tasks[0].last_step == "Search service centres near me"
    assert s.starts_since(7) == 1 and s.notes_for(a.id) == ["Smith's Garage - online booking"]
    sess2 = s.start_session(b.id, ["Pick up 5 socks"])
    s.end_session(sess2.id, 120, 1, DONE)
    assert [t.id for t in s.open_tasks()] == [a.id] and s.starts_since() == 2


def test_recent_steps():
    s = Store(":memory:")
    a = s.add_task("Book car service")
    for steps in (["Search garages"], ["Open Smith's page", "Find Thu slot"], ["Search garages"]):
        s.start_session(a.id, steps)
    sess = [r[0] for r in s.db.execute("SELECT id FROM sessions ORDER BY id")]
    for sid, secs in zip(sess, (120, 300, 60)):
        s.end_session(sid, secs, 0, STOPPED)
    hist = s.recent_steps(a.id)
    assert [h[1] for h in hist] == [["Search garages"], ["Open Smith's page", "Find Thu slot"]]
    assert (hist[0][2], hist[0][3]) == (180, 2)          # repeats merged: time summed, count 2
    assert s.recent_steps(a.id, limit=1)[0][1] == ["Search garages"]
    assert s.task_totals(a.id) == (3, 480)


def test_close_orphans():
    s = Store(":memory:")
    a = s.add_task("x")
    lost = s.start_session(a.id, ["a"])
    ok = s.start_session(a.id, ["b"]); s.end_session(ok.id, 120, 0, DONE)
    assert s.close_orphans() == 1 and s.close_orphans() == 0
    assert s.db.execute("SELECT outcome FROM sessions WHERE id=?", (lost.id,)).fetchone() == (STOPPED,)
    assert s.starts_since() == 2                      # still counts as a start


def test_migrates_old_db():
    import os, tempfile
    path = os.path.join(tempfile.mkdtemp(), "old.db")
    old = sqlite3.connect(path)               # a v1 database: no let_go column, user_version 0
    old.executescript("""CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL,
        created TEXT NOT NULL DEFAULT (datetime('now','localtime')), done INTEGER NOT NULL DEFAULT 0);
        INSERT INTO tasks(title) VALUES ('Old task');""")
    old.commit(); old.close()
    s = Store(path)
    assert s.db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert [t.title for t in s.open_tasks()] == ["Old task"]
    Store(path)                                # reopening is a no-op, not a duplicate ALTER


def test_short_list_search_and_let_go():
    s = Store(":memory:")
    ids = [s.add_task(f"Task {i}").id for i in range(7)]
    s.db.execute("UPDATE tasks SET created='2020-01-01 00:00:00' WHERE id=?", (ids[0],))  # stale
    shown = s.open_tasks()
    assert len(shown) == 5 and ids[0] not in [t.id for t in shown]       # capped, stale faded
    assert [t.id for t in s.search_open("task 0")] == [ids[0]]           # but findable by typing
    assert s.search_open("50%") == [] and s.count_open() == 7
    s.let_go(ids[1])
    assert ids[1] not in [t.id for t in s.search_open("Task")] and s.count_open() == 6


def test_flows_counted():
    s = Store(":memory:")
    a = s.add_task("x")
    one = s.start_session(a.id, ["a"]); s.end_session(one.id, 600, 1, STOPPED, flow_seconds=480)
    two = s.start_session(a.id, ["b"]); s.end_session(two.id, 120, 0, STOPPED)
    assert s.flows_since(7) == (1, 480) and s.starts_since(7) == 2


def test_week_totals():
    s = Store(":memory:")
    a = s.add_task("x")
    old = s.start_session(a.id, ["a"]); s.end_session(old.id, 300, 0, STOPPED)
    s.db.execute("UPDATE sessions SET started='2020-01-01 00:00:00' WHERE id=?", (old.id,))
    new = s.start_session(a.id, ["b"]); s.end_session(new.id, 120, 0, STOPPED)
    t = s.open_tasks()[0]
    assert (t.starts, t.seconds, t.week_starts, t.week_seconds) == (2, 420, 1, 120)
    assert s.time_since(7) == 120 and s.starts_since(7) == 1
    s.rename_task(a.id, "  Renamed  ")
    assert s.open_tasks()[0].title == "Renamed"


def test_step_checks():
    from twomin.core.steps import is_vague, split_step
    assert is_vague("work on the report") and is_vague("Sort out laundry")
    assert not is_vague("get my tablet") and not is_vague("open laptop")
    assert split_step("search garages and book one") == ("search garages", "book one")
    assert split_step("open laptop, then search garages") == ("open laptop", "search garages")
    assert split_step("pick up 5 socks") is None and split_step("A and B") is None


def test_hide_and_rename_actions():
    s = Store(":memory:")
    a = s.add_task("x")
    for steps in (["Serach garages"], ["typo-ish thing"], ["Serach garages"]):
        ss = s.start_session(a.id, steps); s.end_session(ss.id, 60, 0, STOPPED)
    s.rename_steps(a.id, ["Serach garages"], ["Search garages "])
    assert [h[1] for h in s.recent_steps(a.id)] == [["Search garages"], ["typo-ish thing"]]
    assert s.recent_steps(a.id)[0][3] == 2                              # both starts renamed
    s.hide_steps(a.id, ["typo-ish thing"])
    assert [h[1] for h in s.recent_steps(a.id)] == [["Search garages"]]
    assert s.task_totals(a.id) == (3, 180)                              # time still counts


def test_draft_kept_until_started():
    s = Store(":memory:")
    a = s.add_task("Book the vet")
    assert s.draft(a.id) == []
    s.save_draft(a.id, ["find the vet's number", "", ""])
    assert s.draft(a.id) == ["find the vet's number"]
    assert s.task_totals(a.id)[0] == 0 and s.open_tasks()[0].id == a.id   # kept, no start counted
    s.save_draft(a.id, ["open phone", "", "find number"])
    assert s.draft(a.id) == ["open phone", "", "find number"]               # box positions kept
    s.start_session(a.id, ["open phone", "find number"])
    assert s.draft(a.id) == []                                              # used once started
    s.save_draft(a.id, ["x"]); s.save_draft(a.id, ["", "", ""])
    assert s.draft(a.id) == []                                              # emptied boxes clear it


def test_work_and_personal_sides():
    s = Store(":memory:")
    home = s.add_task("Email the landlord")                  # personal is the default
    job = s.add_task("Draft the report", work=True)
    assert [t.title for t in s.open_tasks(work=False)] == ["Email the landlord"]
    assert [t.title for t in s.open_tasks(work=True)] == ["Draft the report"]
    assert len(s.open_tasks()) == 2                          # None = see all
    assert s.search_open("e", work=True)[0].id == job.id and s.count_open(work=False) == 1
    s.set_work(home.id, True)
    assert s.count_open(work=True) == 2 and s.open_tasks(work=True)[0].work is True


def test_reset_backs_up_first():
    import tempfile
    from pathlib import Path
    folder = Path(tempfile.mkdtemp())
    s = Store(folder / "twomin.db")
    a = s.add_task("x"); ss = s.start_session(a.id, ["y"]); s.end_session(ss.id, 60, 0, STOPPED)
    s.add_note(a.id, ss.id, "note")
    backup = s.reset()
    assert backup.parent == folder / "backups" and backup.exists()
    assert s.count_open() == 0 and s.starts_since() == 0 and s.notes_for(a.id) == []
    old = Store(backup)                                     # the backup has everything
    assert old.count_open() == 1 and old.notes_for(a.id) == ["note"]


def test_done_counted():
    s = Store(":memory:")
    a, b = s.add_task("a"), s.add_task("b")
    sa = s.start_session(a.id, ["x"]); s.end_session(sa.id, 60, 0, DONE)
    sb = s.start_session(b.id, ["y"]); s.end_session(sb.id, 60, 0, STOPPED)
    assert s.done_since(7) == 1 and s.count_open() == 1


def test_history():
    s = Store(":memory:")
    a, b, c = s.add_task("ebay parcel"), s.add_task("solar form"), s.add_task("never started")
    sa = s.start_session(a.id, ["find box", "print label"]); s.end_session(sa.id, 300, 0, DONE)
    s.add_note(a.id, sa.id, "tape in drawer")
    sb = s.start_session(b.id, ["open email"]); s.end_session(sb.id, 120, 0, STOPPED)
    h = s.history()
    assert [r["title"] for r in h] == ["solar form", "ebay parcel"]   # started only, newest first
    assert h[1]["done"] and h[1]["seconds"] == 300
    assert [r["title"] for r in s.history("label")] == ["ebay parcel"]   # matches actions
    assert [r["title"] for r in s.history("drawer")] == ["ebay parcel"]  # and notes
    assert s.history("100%") == []
    (one,) = s.sessions_for(a.id)
    assert one["steps"] == ["find box", "print label"] and one["notes"] == ["tape in drawer"]


def test_paths():
    import os
    from twomin.core import paths
    saved = {k: os.environ.pop(k, None) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME")}
    try:
        mac, paths.IS_MAC = paths.IS_MAC, True
        assert paths.data_dir() == paths.MAC_HOME
        assert paths.config_file() == paths.MAC_HOME / "config.toml"
        paths.IS_MAC = False
        assert str(paths.data_dir()).endswith(".local/share/twomin")
        assert str(paths.config_file()).endswith(".config/twomin/config.toml")
        os.environ["XDG_DATA_HOME"] = "/x"
        paths.IS_MAC = True                       # XDG wins everywhere when set
        assert str(paths.data_dir()) == "/x/twomin"
    finally:
        paths.IS_MAC = mac
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def test_updates():
    import subprocess, tempfile
    from pathlib import Path
    from twomin.core import updates as u
    assert u.newest(["v0.9.0", "v0.10.0", "v1.0.0-rc1", "junk"]) == "v0.10.0"

    def git(repo, *a):
        return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True,
                              text=True).stdout.strip()

    with tempfile.TemporaryDirectory() as tmp:
        origin, copy = Path(tmp) / "origin", Path(tmp) / "copy"
        origin.mkdir()
        git(origin, "init", "-q", "-b", "main")
        git(origin, "config", "user.email", "t@t"); git(origin, "config", "user.name", "t")

        def commit(name, text):
            (origin / name).write_text(text)
            git(origin, "add", "."); git(origin, "commit", "-qm", name)

        commit("pyproject.toml", "v1"); git(origin, "tag", "v0.1.0")
        assert u.check(Path(tmp)).state == u.NO_GIT
        git(tmp, "clone", "-q", str(origin), str(copy))
        assert u.check(copy).state == u.DEV and u.version(copy) == "0.1.0 (main)"
        git(copy, "checkout", "-q", "v0.1.0")                     # what install.sh --release does
        assert u.version(copy) == "0.1.0"
        assert u.check(copy).state == u.CURRENT

        commit("app.py", "x"); git(origin, "tag", "v0.2.0")
        commit("app.py", "y")                                      # untagged work isn't offered
        c = u.check(copy)
        assert (c.state, c.latest) == (u.NEWER, "v0.2.0")
        installs = []
        u.update("v0.2.0", copy, pip=installs.append)
        assert u.version(copy) == "0.2.0" and installs == []      # pyproject unchanged: no pip

        commit("pyproject.toml", "v2"); git(origin, "tag", "v0.3.0")
        u.check(copy)
        u.update("v0.3.0", copy, pip=installs.append)
        assert u.version(copy) == "0.3.0" and installs == [copy]

        commit("pyproject.toml", "v3"); git(origin, "tag", "v0.4.0")
        u.check(copy)

        def broken(repo):
            raise subprocess.CalledProcessError(1, "pip", stderr="no network")
        try:
            u.update("v0.4.0", copy, pip=broken)
            raise AssertionError("should fail")
        except u.UpdateError as e:
            assert "no network" in str(e)
        assert u.version(copy) == "0.3.0"                           # put back where it was

        (copy / "app.py").write_text("edited")
        try:
            u.update("v0.4.0", copy, pip=installs.append)
            raise AssertionError("should refuse")
        except u.UpdateError as e:
            assert "by hand" in str(e)

        git(copy, "checkout", "-q", "-f", "main")
        try:
            u.update("v0.4.0", copy)
            raise AssertionError("should refuse a development copy")
        except u.UpdateError:
            pass


def test_backup_label():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        s = Store(Path(tmp) / "t.db")
        s.add_task("keep me")
        b = s.backup(label="before-v0.2.0")
        assert b.name.startswith("twomin-before-v0.2.0-")
        assert sqlite3.connect(b).execute("SELECT title FROM tasks").fetchone() == ("keep me",)


def test_backups_listed_and_restored():
    import tempfile
    from twomin.core.store import MIGRATIONS, human_size
    with tempfile.TemporaryDirectory() as tmp:
        s = Store(Path(tmp) / "twomin.db")
        a = s.add_task("before"); s.start_session(a.id, ["one"])
        first = s.backup(label="before-v0.3.1")
        twin = s.backup(label="before-v0.3.1")           # same second: a new file, not a clobber
        assert first != twin and first.exists() and twin.exists()
        b = s.add_task("after"); s.start_session(b.id, ["two"])
        listed = s.backups()
        assert [x.label for x in listed] == ["before-v0.3.1"] * 2 and listed[0].starts == 1
        db_size, backup_size = s.sizes()
        assert db_size > 0 and backup_size == first.stat().st_size + twin.stat().st_size

        undo = s.restore(first)                         # back to one task, one start
        assert s.starts_since() == 1 and [t.title for t in s.open_tasks()] == ["before"]
        assert undo.name.startswith("twomin-before-restore-")
        assert Store(undo).starts_since() == 2          # what was replaced is kept
        s.restore(undo)                                 # and the restore can be undone
        assert s.starts_since() == 2

        old = Path(tmp) / "backups" / "twomin-20250101-090000.db"   # an old copy: migrated
        o = sqlite3.connect(old); o.executescript(open_schema()); o.execute("PRAGMA user_version=0")
        o.execute("INSERT INTO tasks(title) VALUES ('old')"); o.commit(); o.close()
        s.restore(old)
        assert s.db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
        assert [t.title for t in s.search_open("")] == ["old"]

        new = Path(tmp) / "backups" / "twomin-20990101-090000.db"   # from a newer twomins
        n = sqlite3.connect(new); n.executescript(open_schema())
        n.execute(f"PRAGMA user_version={len(MIGRATIONS) + 1}"); n.commit(); n.close()
        assert s.backups()[0].newer
        try:
            s.restore(new)
            raise AssertionError("should refuse a newer backup")
        except ValueError:
            pass
        assert human_size(500) == "1 KB" and human_size(98_304) == "96 KB"
        assert human_size(5 * 1024 * 1024) == "5.0 MB"


def open_schema() -> str:
    from twomin.core.store import SCHEMA
    return SCHEMA


def test_uninstall_keeps_or_deletes_data():
    import os, tempfile
    from twomin.core import uninstall
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        repo = tmp / "repo"; repo.mkdir()
        (repo / "uninstall.sh").write_text('[[ "$1" == --from-app ]] && touch "$(dirname "$0")/ran"\n')
        old = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME")}
        os.environ["XDG_DATA_HOME"] = str(tmp / "data"); os.environ["XDG_CONFIG_HOME"] = str(tmp / "cfg")
        try:
            (tmp / "data" / "twomin").mkdir(parents=True); (tmp / "cfg" / "twomin").mkdir(parents=True)
            assert uninstall.run(False, repo) == "" and (repo / "ran").exists()
            assert (tmp / "data" / "twomin").exists()                     # kept by default
            assert uninstall.run(True, repo) == ""
            assert not (tmp / "data" / "twomin").exists() and not (tmp / "cfg" / "twomin").exists()
            assert (tmp / "data").exists() and repo.exists()              # nothing wider, never the app
            (repo / "uninstall.sh").write_text("echo broken >&2; exit 3\n")
            assert uninstall.run(False, repo) == "broken"
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_weekly_backups():
    import tempfile
    from datetime import datetime, timedelta
    with tempfile.TemporaryDirectory() as tmp:
        s = Store(Path(tmp) / "twomin.db")
        assert s.auto_backup() is None                      # nothing to keep yet
        s.add_task("x")
        assert s.auto_backup() is not None                  # first one: no backups at all
        assert s.auto_backup() is None                      # not again for a week
        folder = s.backup_dir()
        for p in folder.glob("*.db"):
            p.unlink()
        start = datetime(2026, 1, 1, 9, 0)
        for week in range(7):                               # seven weeks of copies
            day = start + timedelta(days=7 * week)
            (folder / f"twomin-weekly-{day:%Y%m%d-%H%M%S}.db").write_bytes(b"")
        (folder / f"twomin-before-v0.3.0-{start:%Y%m%d-%H%M%S}.db").write_bytes(b"")
        later = start + timedelta(days=7 * 6 + 8)
        made = s.auto_backup(now=later)
        weekly = sorted(p.name for p in folder.glob("twomin-weekly-*.db"))
        assert made is not None and len(weekly) == 4        # pruned to the newest four
        assert "twomin-weekly-20260212-090000.db" in weekly  # week 6 kept
        assert (folder / f"twomin-before-v0.3.0-{start:%Y%m%d-%H%M%S}.db").exists()  # never pruned
        s.backup(label="by-hand")                           # any recent copy counts
        assert s.auto_backup(now=datetime.now() + timedelta(days=3)) is None


def test_delete_backup():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        s = Store(Path(tmp) / "twomin.db")
        b = s.backup(label="by-hand")
        stray = Path(tmp) / "notes.db"; stray.write_bytes(b"")
        for bad in (stray, s.path):                       # only backups, never anything else
            try:
                s.delete_backup(bad)
                raise AssertionError(f"should refuse {bad}")
            except ValueError:
                pass
        s.delete_backup(b)
        assert not b.exists() and s.backups() == [] and stray.exists() and Path(s.path).exists()


if __name__ == "__main__":
    test_countdown(); test_store(); test_recent_steps(); test_close_orphans()
    test_migrates_old_db(); test_short_list_search_and_let_go(); test_flows_counted(); test_week_totals(); test_step_checks(); test_hide_and_rename_actions(); test_draft_kept_until_started(); test_work_and_personal_sides(); test_reset_backs_up_first(); test_done_counted(); test_history(); test_paths(); test_updates(); test_backup_label(); test_backups_listed_and_restored(); test_uninstall_keeps_or_deletes_data(); test_weekly_backups(); test_delete_backup(); print("ok")
