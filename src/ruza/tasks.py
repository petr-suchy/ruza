"""Local task queue shared by stdio and CLI."""
from datetime import datetime, timezone
import sqlite3
from typing import Any
from uuid import uuid4

from .database import database
from .projects import projects


def now():
    return datetime.now(timezone.utc).isoformat()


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


def _lookup(db, task_id):
    row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
    if not row or projects().get(row["project"]) != row["root"]:
        raise ValueError("Unknown or unavailable task")
    return dict(row)


def lookup(task_id):
    with database() as db:
        return _lookup(db, task_id)


def cancel_task(task_id: str) -> dict[str, Any]:
    """Cancel a pending task and retain its history. Running tasks are rejected."""
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        _lookup(db, task_id)
        completed_at = now()
        changed = db.execute("""UPDATE tasks SET status='canceled',completed_at=?
                                WHERE task_id=? AND status='pending'""", (completed_at, task_id))
        if not changed.rowcount:
            raise ValueError("Task is not pending")
    return {"task_id": task_id, "status": "canceled", "completed_at": completed_at}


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
