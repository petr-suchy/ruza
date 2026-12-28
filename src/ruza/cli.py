"""Manual authorization and recovery for the Linux task queue."""

import argparse
from contextlib import contextmanager
import os
import shutil
import sqlite3
import sys

from . import projects, tasks, worker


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
    events = worker.Events(progress=show_progress)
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


def safe(value):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in value)


def show_progress(label):
    try:
        print("Codex:", safe(label), file=sys.stderr, flush=True)
    except (OSError, ValueError):
        # A closed terminal must not interrupt the worker.
        pass


def prompt(message):
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise RuzaError("Interactive terminal required for selection or confirmation")
    try:
        return input(message).strip().lower()
    except (EOFError, KeyboardInterrupt):
        raise RuzaError("Cancelled") from None


def pending_task(task_id):
    row = tasks.lookup(task_id)
    if row["status"] != "pending":
        raise RuzaError("Task is not pending")
    return row


def select_task():
    choices = tasks.choices()
    if not choices:
        print("No pending tasks available for registered projects.")
        return None
    selected = choices[0]
    if len(choices) > 1:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise RuzaError("Multiple pending tasks. Supply a full task ID or use a terminal.")
        menu = {str(i): item for i, item in enumerate(choices, 1)}
        for number, item in menu.items():
            preview = safe(item["preview"])
            if len(preview) > 80:
                preview = preview[:77] + "..."
            print(f"{number}. {safe(item['project'])}  {preview}")
        answer = prompt("Task number (Enter or q to cancel): ")
        if answer in ("", "q"):
            raise RuzaError("Cancelled")
        if answer not in menu:
            raise RuzaError("Invalid selection")
        selected = menu[answer]
    return pending_task(selected["task_id"])


def review(row):
    for field in ("task_id", "status", "project", "root"):
        print(field + ":", safe(row[field]))
    print("Instructions:")
    for line in row["task"].split("\n"):
        print("  " + safe(line))
    sys.stdout.flush()


def queue_command(args):
    if args.command == "pending":
        for row in tasks.pending():
            print(*map(safe, row))
        return
    if args.command == "cancel":
        tasks.cancel_task(args.task_id)
        print("Canceled task", safe(args.task_id))
        return
    if args.command == "interrupt":
        row = tasks.lookup(args.task_id)
        with project_lock(row["root"]):
            tasks.finish(args.task_id, "blocked", error="Locally marked interrupted",
                         execution_id=row["execution_id"])
        return

    if args.task_id is None:
        row = select_task()
        if row is None:
            return
    elif args.command == "show":
        row = tasks.lookup(args.task_id)
    else:
        row = pending_task(args.task_id)
    review(row)
    if args.command == "show":
        return
    if not args.yes and prompt("Run this task? [y/N] ") not in ("y", "yes"):
        raise RuzaError("Cancelled")

    with project_lock(row["root"]) as lock_fd:
        if pending_task(row["task_id"]) != row:
            raise RuzaError("Task changed since review")
        run_task(row, lock_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Register projects and authorize Linux SQLite queue tasks.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pending", help="List tasks awaiting approval")
    commands.add_parser("show", help="Review instructions").add_argument("task_id", nargs="?")
    run = commands.add_parser("run", allow_abbrev=False, help="Approve and execute a pending task")
    run.add_argument("task_id", nargs="?")
    run.add_argument("--yes", action="store_true", help="Authorize an explicit task ID without prompting")
    commands.add_parser("interrupt", help="Mark a stopped run blocked").add_argument("task_id")
    commands.add_parser("cancel", help="Cancel a pending task").add_argument("task_id")
    register = commands.add_parser(
        "register", help="Register a local project", description="Register a local project for Ruza MCP."
    )
    register.add_argument("name", metavar="NAME", help="Project name")
    register.add_argument("directory", metavar="DIRECTORY", help="Path to the checkout")
    args = parser.parse_args(argv)
    if args.command == "run" and args.yes and not args.task_id:
        run.error("--yes requires an explicit task ID")
    try:
        if args.command == "register":
            projects.register(args.name, args.directory)
        else:
            queue_command(args)
    except (RuzaError, OSError, ValueError, sqlite3.Error) as exc:
        print(f"ruza: {safe(str(exc))}", file=sys.stderr)
        return 1
    return 0
