"""Commit & push solution files from the editor.

Only root-level `<number>.py` / `<number>.cpp` files and README.md are ever
staged. Nothing is forced, reset, stashed or discarded.
"""

import os
import re
import subprocess
from pathlib import Path

import readme

SOLUTION_RE = re.compile(r"^[1-9][0-9]*\.(py|cpp)$")
REMOTE = "origin"
BRANCH = "main"
GIT_TIMEOUT = 180


class GitError(Exception):
    def __init__(self, message, log=None):
        super().__init__(message)
        self.log = log or []


class _Session:
    def __init__(self, root):
        self.root = str(root)
        self.log = []

    def run(self, *args, check=True, record=True):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        try:
            r = subprocess.run(["git", *args], cwd=self.root, capture_output=True, env=env,
                               timeout=GIT_TIMEOUT, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            self.log.append({"cmd": "git " + " ".join(args), "code": None, "output": "시간 초과"})
            raise GitError(f"git {args[0]} 시간 초과", self.log)
        except OSError as e:
            raise GitError(f"git을 실행할 수 없습니다: {e}", self.log)
        if record:
            self.log.append({"cmd": "git " + " ".join(args), "code": r.returncode,
                             "output": (r.stdout + r.stderr).strip()})
        if check and r.returncode != 0:
            raise GitError(f"git {args[0]} 실패 (exit {r.returncode})", self.log)
        return r.stdout


def _numkey(name):
    stem, ext = name.rsplit(".", 1)
    return int(stem), ext


def _check_repo(s):
    top = s.run("rev-parse", "--show-toplevel", record=False).strip()
    if os.path.normcase(str(Path(top).resolve())) != os.path.normcase(str(Path(s.root).resolve())):
        raise GitError(f"저장 위치가 git 저장소의 루트가 아닙니다: {s.root}", s.log)
    branch = s.run("rev-parse", "--abbrev-ref", "HEAD", record=False).strip()
    if branch != BRANCH:
        raise GitError(f"현재 브랜치가 {BRANCH}가 아닙니다 ({branch}).", s.log)
    return branch


def _changed_paths(s):
    """Paths with uncommitted changes (tracked or untracked) that still exist on disk."""
    out = s.run("status", "--porcelain=v1", "-z", "--untracked-files=all", record=False)
    entries = out.split("\0")
    paths = []
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        if status[0] in "RC":
            i += 1  # skip the rename/copy source path
        if (Path(s.root) / path).is_file():
            paths.append(path)
    return paths


def pending_solutions(paths):
    return sorted((p for p in paths if SOLUTION_RE.match(p)), key=_numkey)


def status(root):
    """Files that a publish would commit (before pulling / regenerating README)."""
    s = _Session(root)
    try:
        branch = _check_repo(s)
        paths = _changed_paths(s)
    except GitError as e:
        return {"ok": False, "error": str(e), "log": e.log}
    return {"ok": True, "branch": branch, "files": pending_solutions(paths),
            "readme_changed": readme.README_NAME in paths}


def commit_message(files):
    numbers = sorted({_numkey(f)[0] for f in files})
    return "solve " + ", ".join(str(n) for n in numbers) if numbers else "update README"


def publish(root, confirmed, get_title):
    """Pull (ff-only), refresh README, commit confirmed solution files + README, push.

    `confirmed` is the list of solution files the user approved; anything else is left alone.
    """
    s = _Session(root)
    try:
        _check_repo(s)
        s.run("pull", "--ff-only", REMOTE, BRANCH)
        readme.update_readme(root, get_title)
        changed = _changed_paths(s)
        allowed = set(confirmed)
        files = [f for f in pending_solutions(changed) if f in allowed]
        paths = files + ([readme.README_NAME] if readme.README_NAME in changed else [])
        sha = None
        message = None
        if paths:
            message = commit_message(files)
            s.run("add", "--", *paths)
            # Path-limited commit: anything else already staged stays out of this commit.
            s.run("commit", "-m", message, "--", *paths)
            sha = s.run("rev-parse", "HEAD").strip()
        ahead = int(s.run("rev-list", "--count", f"{REMOTE}/{BRANCH}..HEAD", record=False).strip() or 0)
        if not ahead:
            return {"ok": True, "nothing": True, "files": [], "log": s.log}
        s.run("push", REMOTE, f"HEAD:{BRANCH}")
        return {"ok": True, "sha": sha or s.run("rev-parse", "HEAD", record=False).strip(),
                "message": message, "files": paths, "pushed_commits": ahead, "log": s.log}
    except GitError as e:
        return {"ok": False, "error": str(e), "log": e.log}
