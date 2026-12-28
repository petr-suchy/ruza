"""Private SQLite storage for the task queue."""
from contextlib import closing, contextmanager
from pathlib import Path
import os
import stat
import sys
import sqlite3

from .projects import projects, registry_path


def secure(path, directory=False):
    """Check ownership, type, and file link count, then enforce owner-only permissions."""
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
    """Validate private storage, initialize the queue schema, and yield a connection.

    Commit on success or roll back on error, then close the connection.
    """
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
                    ('pending','running','completed','failed','blocked','canceled')),
                result TEXT, exit_code INTEGER, error TEXT, execution_id TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS running_project
                ON tasks(root) WHERE status='running';
        """)
        yield db
