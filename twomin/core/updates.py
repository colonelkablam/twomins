"""Version and updates, from git tags. No Qt.

A release is a tag vX.Y.Z on main. A *release copy* (installed with `./install.sh --release`)
sits on a tag, and updating moves it to the newest one. A *development copy* (on a branch,
e.g. main) is never moved: it's updated with git pull. Nothing here runs unless asked: no
background checks, no network until "Check for updates".
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RELEASES = "https://github.com/colonelkablam/twomins/releases"
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")

# check() states
NEWER, CURRENT, DEV, NO_GIT, OFFLINE = "newer", "current", "dev", "no_git", "offline"


class UpdateError(Exception):
    pass


def _git(repo: Path, *args: str, timeout: float = 20) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=True, timeout=timeout).stdout.strip()


def parse(tag: str) -> tuple[int, int, int] | None:
    m = TAG.fullmatch(tag.strip())
    return tuple(map(int, m.groups())) if m else None  # type: ignore[return-value]


def newest(tags) -> str | None:
    good = [t for t in tags if parse(t)]
    return max(good, key=parse) if good else None


def is_git(repo: Path = REPO) -> bool:
    try:
        return _git(repo, "rev-parse", "--is-inside-work-tree") == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def branch(repo: Path = REPO) -> str | None:
    try:
        return _git(repo, "symbolic-ref", "--short", "-q", "HEAD") or None
    except subprocess.CalledProcessError:
        return None                                       # detached: a release copy


def release_tag(repo: Path = REPO) -> str | None:
    """The newest release tag HEAD sits on, or None."""
    try:
        return newest(_git(repo, "tag", "--points-at", "HEAD").split())
    except (OSError, subprocess.SubprocessError):
        return None


def version(repo: Path = REPO) -> str:
    """'0.3.0' on a release; '0.3.0+4 (main)' or 'abc1234 (main)' on a development copy."""
    if not is_git(repo):
        return "unknown"
    tag, br = release_tag(repo), branch(repo)
    if tag and not br:
        return tag[1:]
    try:
        d = _git(repo, "describe", "--tags", "--match", "v[0-9]*", "--long")
        m = re.fullmatch(r"v(.+)-(\d+)-g([0-9a-f]+)", d)
        text = (m.group(1) if m.group(2) == "0" else f"{m.group(1)}+{m.group(2)}") if m else d
    except subprocess.CalledProcessError:                 # no tags yet
        text = _git(repo, "rev-parse", "--short", "HEAD")
    return f"{text} ({br})" if br else text


@dataclass
class Check:
    state: str                 # NEWER, CURRENT, DEV, NO_GIT or OFFLINE
    current: str               # version() text
    latest: str | None = None  # newest tag, e.g. "v0.4.0"


def check(repo: Path = REPO) -> Check:
    """Fetch tags and compare. Only a release copy is ever offered an update."""
    if not is_git(repo):
        return Check(NO_GIT, "unknown")
    current = version(repo)
    if branch(repo) or not release_tag(repo):
        return Check(DEV, current)
    try:
        _git(repo, "fetch", "--quiet", "--tags", "--force", "origin", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return Check(OFFLINE, current)
    latest = newest(_git(repo, "tag", "--list", "v*").split())
    if latest and parse(latest) > parse(release_tag(repo)):
        return Check(NEWER, current, latest)
    return Check(CURRENT, current, latest)


def update(tag: str, repo: Path = REPO, pip=None) -> None:
    """Move a release copy to `tag`. Re-installs only if pyproject.toml changed.

    On any failure the copy is put back where it was and UpdateError says why.
    """
    if not parse(tag):
        raise UpdateError(f"{tag} isn't a release")
    if branch(repo):
        raise UpdateError("this is a development copy: use git pull")
    if _git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise UpdateError("files in the twomins folder were changed by hand")
    old = _git(repo, "rev-parse", "HEAD")
    try:
        _git(repo, "checkout", "--quiet", tag)
        if _git(repo, "diff", "--name-only", old, "HEAD", "--", "pyproject.toml"):
            (pip or _pip_install)(repo)
    except (OSError, subprocess.SubprocessError) as e:
        try:
            _git(repo, "checkout", "--quiet", old)
        except (OSError, subprocess.SubprocessError):
            pass
        detail = getattr(e, "stderr", "") or str(e)
        raise UpdateError(detail.strip().splitlines()[-1] if detail.strip() else "unknown error")


def _pip_install(repo: Path) -> None:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", str(repo)],
                   capture_output=True, text=True, check=True, timeout=600)


def release_url(tag: str) -> str:
    return f"{RELEASES}/tag/{tag}"


def spawn_restart() -> None:
    """Start `twomin --restart` on its own: it stops the running instance and takes over."""
    subprocess.Popen([sys.executable, "-m", "twomin", "--restart"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
