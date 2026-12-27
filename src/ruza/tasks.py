"""Local task queue shared by stdio and CLI."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import os
import stat
import sys
import sqlite3
from typing import Any
from uuid import uuid4

from .projects import projects, registry_path


def now():
    return datetime.now(timezone.utc).isoformat()


def secure(path, directory=False):
    # Avoid opening and closing existing SQLite files: close can drop
    # another connection's process-wide POSIX locks.
    info = path.lstat()
    mode = 0o700 if directory else 0o600
    if (info.st_uid != os.geteuid() or
            not (stat.S_ISDIR(info.st_mode) if directory else
                 stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("Unsafe task storage")
    if stat.S_IMODE(info.st_mode) != mode:
        os.chmod(path, mode)
        current = path.lstat()
        if not os.path.samestat(info, current) or stat.S_IMODE(current.st_mode) != mode:
            raise ValueError("Cannot secure task storage")


@contextmanager
def database():
    if sys.platform != "linux":
        raise ValueError("Private task storage requires Linux")
    path = registry_path().with_name("tasks.sqlite3")
    directory = path.parent
    if (directory.is_symlink() or directory.parent.is_symlink() or
            any(directory.resolve().is_relative_to(Path(p).resolve())
                for p in projects().values())):
        raise ValueError("Unsafe task database location")
    # A writable ancestor would allow another user to swap in a link
    # between validation and SQLite opening the database by name.
    for parent in (Path.home(), directory.parent):
        if parent == directory.parent:
            parent.mkdir(mode=0o700, exist_ok=True)
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o022):
            raise ValueError("Unsafe task storage parent")
    directory.mkdir(mode=0o700, exist_ok=True)
    secure(directory, True)
    try:
        path.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass
    secure(path)
    for suffix in ("-journal", "-wal", "-shm"):
        try:
            secure(path.with_name(path.name + suffix))
        except FileNotFoundError:
            pass  # SQLite removes transient files on commit or close.
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        columns = {r["name"] for r in db.execute("PRAGMA table_info(tasks)")}
        if columns and "execution_id" not in columns:
            raise ValueError("Older queue schema requires manual upgrade (missing execution_id)")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY, project TEXT NOT NULL, root TEXT NOT NULL,
                task TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT,
                completed_at TEXT, status TEXT NOT NULL CHECK(status IN
                    ('pending','running','completed','failed','blocked')),
                result TEXT, exit_code INTEGER, error TEXT, execution_id TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS running_project
                ON tasks(root) WHERE status='running';
        """)
        yield db


def submit_task(project: str, task: str) -> dict[str, Any]:
    """Queue instructions for manual local approval. Does not launch Codex."""
    root = projects().get(project)
    if not root:
        raise ValueError("Unknown project")
    if not task.strip() or len(task.encode()) > 65536:
        raise ValueError("Expected nonblank instructions up to 65536 bytes")
    task_id = uuid4().hex
    with database() as db:
        db.execute("""INSERT INTO tasks(task_id,project,root,task,created_at,status)
                      VALUES(?,?,?,?,?,'pending')""", (task_id, project, root, task, now()))
    return {"task_id": task_id}


def lookup(task_id):
    with database() as db:
        row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
    if not row or projects().get(row["project"]) != row["root"]:
        raise ValueError("Unknown or unavailable task")
    return dict(row)


def get_task_result(task_id: str) -> dict[str, Any]:
    """Read execution metadata and the stored report, if available."""
    row = lookup(task_id)
    del row["root"], row["task"]
    return row


def get_task_status(task_id: str) -> dict[str, Any]:
    """Read execution metadata without the report."""
    row = get_task_result(task_id)
    del row["result"]
    return row


def pending():
    with database() as db:
        return db.execute("""SELECT task_id,project,created_at FROM tasks
                             WHERE status='pending' ORDER BY created_at""").fetchall()


def choices():
    """Snapshot registered pending IDs and bounded previews for the local menu."""
    registered = projects()
    with database() as db:
        rows = db.execute("""SELECT task_id, project, root, substr(task,1,81) AS preview
                             FROM tasks WHERE status='pending' ORDER BY created_at, task_id""")
        return [row for row in rows if registered.get(row["project"]) == row["root"]]


def claim(task_id):
    execution_id = uuid4().hex
    with database() as db:
        try:
            changed = db.execute("""UPDATE tasks SET status='running',started_at=?,execution_id=?
                                    WHERE task_id=? AND status='pending'""", (now(), execution_id, task_id))
        except sqlite3.IntegrityError:
            raise ValueError("Project already running") from None
        if not changed.rowcount:
            raise ValueError("Task is not pending")
    return execution_id


def finish(task_id, status, result=None, code=None, error=None, *, execution_id=None):
    if execution_id is None and status != "blocked":
        raise ValueError("Missing execution ID")
    if status not in ("completed", "failed", "blocked"):
        raise ValueError("Invalid final status")
    with database() as db:
        changed = db.execute("""UPDATE tasks SET status=?,completed_at=?,result=?,exit_code=?,error=?
                                WHERE task_id=? AND status='running' AND execution_id IS ?""",
                             (status, now(), result, code, error, task_id, execution_id))
        if not changed.rowcount:
            raise ValueError("Task is not running")
