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


if __name__ == "__main__":
    test_countdown(); test_store(); test_recent_steps(); test_close_orphans()
    test_migrates_old_db(); test_short_list_search_and_let_go(); test_flows_counted(); test_week_totals(); test_step_checks(); test_hide_and_rename_actions(); test_work_and_personal_sides(); test_reset_backs_up_first(); test_done_counted(); test_history(); test_paths(); test_updates(); test_backup_label(); print("ok")
