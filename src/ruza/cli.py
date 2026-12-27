"""Manual authorization and recovery for the Linux task queue."""

import argparse
from contextlib import contextmanager
import os
import shutil
import sqlite3
import sys

from . import tasks, worker


class RuzaError(Exception):
    """An actionable failure suitable for display in the terminal."""


def codex_command() -> list[str]:
    executable = shutil.which("codex")
    if executable is None:
        raise RuzaError("Codex CLI was not found. Install it separately and add codex to PATH.")
    return [executable, "exec", "--ephemeral", "--json", "-"]


@contextmanager
def project_lock(root):
    if sys.platform != "linux":
        raise RuzaError("Queue execution requires Linux")
    import fcntl
    fd = os.open(root, os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuzaError("Project is busy") from None
        yield fd
    finally:
        os.close(fd)


def run_task(row, lock_fd):
    from .mcp_server import _metadata
    task_id = row["task_id"]
    execution_id = tasks.claim(task_id)
    code = None
    events = worker.Events()
    status, error = "blocked", "Execution interrupted"
    try:
        root, _ = _metadata(row["project"])
        if str(root) != row["root"]:
            raise ValueError
        command = codex_command()
        code = worker.execute(command, root, lock_fd, row["task"], events)
        error = events.failure()
        if code:
            error = f"Codex exited with code {code}" + (f" ({error})" if error else "")
        if code < 0 and not events.limit_exceeded:
            status = "blocked"
        else:
            status = "failed" if error else "completed"
    except RuzaError as exc:
        error = str(exc)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        error = f"Check checkout, launcher and pipes ({type(exc).__name__})"
    finally:
        tasks.finish(task_id, status, events.report, code, error, execution_id=execution_id)
    if error:
        if events.stderr:
            print("Codex stderr tail", ascii(events.stderr.decode(errors="replace")), file=sys.stderr)
        raise RuzaError(error)
    print("Stored report for", task_id)


def queue_command(args):
    if args.command == "pending":
        for row in tasks.pending():
            print(*row)
        return
    row = tasks.lookup(args.task_id)
    if args.command == "show":
        print(row["project"], row["status"])
        for line in row["task"].split("\n"):
            print("  " + "".join(c if c.isprintable() else ascii(c)[1:-1] for c in line))
        return
    if sys.platform != "linux":
        raise RuzaError("Queue execution requires Linux")
    with project_lock(row["root"]) as lock_fd:
        if args.command == "interrupt":
            tasks.finish(args.task_id, "blocked", error="Locally marked interrupted",
                         execution_id=row["execution_id"])
        else:
            run_task(row, lock_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review and authorize Linux SQLite queue tasks.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pending", help="List tasks awaiting approval")
    commands.add_parser("show", help="Review instructions").add_argument("task_id")
    commands.add_parser("run", help="Approve and execute a pending task").add_argument("task_id")
    commands.add_parser("interrupt", help="Mark a stopped run blocked").add_argument("task_id")
    args = parser.parse_args(argv)
    try:
        queue_command(args)
    except (RuzaError, OSError, ValueError, sqlite3.Error) as exc:
        print(f"ruza: {exc}", file=sys.stderr)
        return 1
    return 0
