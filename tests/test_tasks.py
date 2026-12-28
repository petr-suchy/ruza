from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ruza import cli, projects, tasks, worker
import json
import io


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = patch.dict("os.environ", HOME=tmp.name)
        home.start()
        self.addCleanup(home.stop)
        self.root = Path(tmp.name) / "repo"
        (self.root / ".git").mkdir(parents=True)
        projects.register("demo", self.root)
        self.key = tasks.submit_task("demo", "$(false)")["task_id"]

    def test_validation(self):
        for project, task in [("bad", "x"), ("demo", " "), ("demo", "é"*33000)]:
            with self.assertRaises(ValueError):
                tasks.submit_task(project, task)
        for key in ["bogus", "' OR 1=1"]:
            with self.assertRaises(ValueError):
                tasks.get_task_result(key)
        self.assertEqual(cli.main(["pending"]), 0)
        self.assertEqual(cli.main(["show", self.key]), 0)
        projects.registry_path().write_text("{}")
        with self.assertRaises(ValueError):
            tasks.lookup(self.key)

    def test_cancel(self):
        before = tasks.lookup(self.key)
        result = tasks.cancel_task(self.key)
        self.assertTrue(result["completed_at"])
        self.assertEqual(tasks.lookup(self.key),
                         dict(before, status="canceled", completed_at=result["completed_at"]))
        self.assertFalse(tasks.pending())
        for action in (tasks.claim, tasks.cancel_task):
            with self.assertRaisesRegex(ValueError, "Task is not pending"):
                action(self.key)

    def test_cancel_unknown_or_unavailable(self):
        with self.assertRaisesRegex(ValueError, "Unknown or unavailable task"):
            tasks.cancel_task("unknown")
        projects.registry_path().write_text("{}")
        with self.assertRaisesRegex(ValueError, "Unknown or unavailable task"):
            tasks.cancel_task(self.key)
        self.assertEqual(tasks.pending()[0]["task_id"], self.key)

    def test_cancel_after_claim(self):
        attempt = tasks.claim(self.key)
        for status in ("running", "completed"):
            if status == "completed":
                tasks.finish(self.key, status, result="report", execution_id=attempt)
            before = tasks.lookup(self.key)
            with self.assertRaisesRegex(ValueError, "Task is not pending"):
                tasks.cancel_task(self.key)
            self.assertEqual(tasks.lookup(self.key), before)

    def test_claim_cancel_race(self):
        from threading import Barrier

        start = Barrier(2)
        def compete(action):
            start.wait(timeout=5)
            try:
                action(self.key)
            except ValueError as exc:
                self.assertEqual(str(exc), "Task is not pending")
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed, canceled = pool.map(compete, (tasks.claim, tasks.cancel_task))
        self.assertNotEqual(claimed, canceled)
        self.assertEqual(tasks.lookup(self.key)["status"], "running" if claimed else "canceled")

    def test_restart(self):
        script = "from ruza.tasks import lookup; print(lookup(%r)['task'])" % self.key
        self.assertEqual(subprocess.check_output([cli.sys.executable, "-c", script]), b"$(false)\n")

    def test_transitions(self):
        with self.assertRaises(ValueError):
            tasks.finish(self.key, "completed")
        tasks.claim(self.key)
        with self.assertRaises(ValueError):
            tasks.finish(self.key, "pending")
        self.assertEqual(cli.main(["interrupt", self.key]), 0)
        with self.assertRaises(ValueError):
            tasks.claim(self.key)

    def test_race(self):
        projects.register("alias", self.root)
        other = tasks.submit_task("alias", "second")["task_id"]

        def attempt(key):
            try:
                tasks.claim(key)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(attempt, [self.key, other]*2)), 1)

    def run_child(self, script, expected=1):
        command = [cli.sys.executable, "-c", script]
        with patch("ruza.cli.codex_command", return_value=command) as launch:
            self.assertEqual(cli.main(["run", self.key, "--yes"]), expected)
            self.assertEqual(cli.main(["run", self.key, "--yes"]), 1)
            launch.assert_called_once_with()
        return tasks.get_task_result(self.key)

    def test_worker(self):
        task = "é"*32768
        self.key = tasks.submit_task("demo", task)["task_id"]
        row = self.run_child("""
import sys
sys.stderr.buffer.write(b'x'*200000)
assert sys.stdin.buffer.read() == ('é'*32768).encode() + %r
print('{"type":"item.completed","item":{"type":"agent_message","text":"report"}}')
print('{"type":"turn.completed"}')
""" % worker.NOTICE, 0)
        self.assertEqual(row["result"], "report")
        self.assertEqual(row["status"], "completed")
        self.assertFalse((self.root / ".ai").exists())

    def test_history(self):
        old = self.root / ".ai" / "historical.md"
        old.parent.mkdir()
        old.write_text("untouched")
        row = self.run_child("print('garbage')")
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["exit_code"], 0)
        self.assertIsNone(row["result"])
        self.assertEqual(old.read_text(), "untouched")
        self.assertEqual(list(old.parent.iterdir()), [old])

    def test_interrupt_and_missing_launcher(self):
        for exc in (FileNotFoundError, KeyboardInterrupt):
            self.key = tasks.submit_task("demo", "task")["task_id"]
            with patch("ruza.cli.codex_command", return_value=["mock"]), patch(
                    "subprocess.Popen", side_effect=exc):
                if exc is KeyboardInterrupt:
                    with self.assertRaises(KeyboardInterrupt):
                        cli.main(["run", self.key, "--yes"])
                else:
                    self.assertEqual(cli.main(["run", self.key, "--yes"]), 1)
            self.assertEqual(tasks.lookup(self.key)["status"], "blocked")

    def test_partial_diagnostics(self):
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            row = self.run_child("""
import sys
print('{"type":"item.completed","item":{"type":"agent_message","text":"partial"}}')
sys.stderr.write("hidden" + "x"*5000 + "local only")
sys.exit(7)
""")
        self.assertIn("local only", stderr.getvalue())
        self.assertNotIn("hidden", stderr.getvalue())
        self.assertNotIn("local only", str(row))
        self.assertEqual(row["result"], "partial")
        self.assertEqual(row["exit_code"], 7)
        self.assertEqual(row["status"], "failed")

    def test_limit(self):
        with patch.object(worker, "MAX_STREAM", 1024), patch("sys.stderr", io.StringIO()):
            row = self.run_child("import sys; sys.stderr.write('x'*200000)")
        self.assertEqual(row["status"], "failed")
        self.assertIn("limit", row["error"])

    def test_storage(self):
        path = projects.registry_path().with_name("tasks.sqlite3")
        parent = path.parent.parent
        original = parent.stat().st_mode
        for mode in (None, 0o777):
            if mode:
                path.parent.chmod(mode)
                path.chmod(mode)
                tasks.lookup(self.key)
            self.assertEqual(path.parent.stat().st_mode & 0o7777, 0o700)
            self.assertEqual(path.stat().st_mode & 0o7777, 0o600)
            self.assertEqual(parent.stat().st_mode, original)
        path.chmod(0o644)
        with patch("os.chmod"), self.assertRaises(ValueError):
            tasks.lookup(self.key)
        with patch("os.geteuid", return_value=-1), self.assertRaises(ValueError):
            tasks.lookup(self.key)

    def test_auxiliary_modes(self):
        path = projects.registry_path().with_name("tasks.sqlite3")
        with tasks.database() as db:
            db.execute("UPDATE tasks SET task='changed'")
            journal = Path(str(path) + "-journal")
            self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
            db.commit()
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("UPDATE tasks SET task='again'")
            db.commit()
            for suffix in ("-wal", "-shm"):
                aux = Path(str(path) + suffix)
                self.assertEqual(aux.stat().st_mode & 0o777, 0o600)
                aux.chmod(0o666)
                tasks.lookup(self.key)
                self.assertEqual(aux.stat().st_mode & 0o777, 0o600)

    def test_links(self):
        target = self.root / "other"
        target.touch()
        target.chmod(0o644)
        path = projects.registry_path().with_name("tasks.sqlite3")
        path.unlink()
        for suffix in ("", "-journal", "-wal", "-shm"):
            link = Path(str(path) + suffix)
            link.symlink_to(target)
            with self.assertRaises(ValueError):
                tasks.lookup(self.key)
            link.unlink()
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)

    def test_recovery_race(self):
        old = tasks.claim(self.key)
        other = tasks.submit_task("demo", "next")["task_id"]
        with self.assertRaises(ValueError):
            tasks.finish(self.key, "completed", "wrong", execution_id="f"*32)
        with ThreadPoolExecutor(2) as pool:
            recovery = pool.submit(cli.main, ["interrupt", self.key])
            try:
                new = tasks.claim(other)
            except ValueError:
                self.assertEqual(recovery.result(), 0)
                new = tasks.claim(other)
            self.assertEqual(recovery.result(), 0)
        self.assertNotEqual(old, new)
        self.assertEqual(cli.main(["interrupt", self.key]), 1)
        self.assertEqual(tasks.lookup(other)["status"], "running")


class EventTests(unittest.TestCase):
    done = b'{"type":"turn.completed"}\n'

    def message(self, text):
        return (json.dumps({"type": "item.completed",
                            "item": {"type": "agent_message", "text": text}},
                           ensure_ascii=False) + "\n").encode()

    def test_live_progress(self):
        class Terminal(io.StringIO):
            def flush(self):
                snapshots.append(self.getvalue())

        snapshots = []
        events = worker.Events(progress=cli.show_progress)
        secret = "secret\x1b[2J\n"
        with patch("sys.stderr", Terminal()):
            events.feed(b'{"type":"turn.started"}')
            self.assertEqual(snapshots, [])
            events.feed(b'\n')
            self.assertEqual(snapshots, ["Codex: Turn started\n"])
            for name in ("command_execution", "mcp_tool_call", "reasoning", secret):
                for kind in ("item.started", "item.completed"):
                    item = dict(type=name, command=secret, aggregated_output=secret,
                                tool=secret, arguments=secret, text=secret)
                    events.feed((json.dumps(dict(type=kind, item=item)) + "\n").encode())
            events.feed(self.message(secret) + self.done)
        self.assertEqual(len(snapshots), 6)
        self.assertEqual(snapshots[-1].splitlines(), [
            "Codex: Turn started", "Codex: Command started", "Codex: Command completed",
            "Codex: MCP tool started", "Codex: MCP tool completed", "Codex: Turn completed"])
        self.assertEqual(events.report, secret)
        self.assertIsNone(events.failure())

    def test_progress_limit(self):
        lines = []
        events = worker.Events(progress=lines.append)
        events.feed(b'{"type":"item.started","item":{"type":"command_execution"}}\n'
                    * (worker.MAX_PROGRESS_LINES + 5))
        events.feed(b'{"type":"turn.failed","message":"secret"}\n')
        self.assertEqual(len(lines), worker.MAX_PROGRESS_LINES)
        self.assertEqual(lines[-1], "Turn failed")
        self.assertEqual(events.failure(), "Codex reported turn.failed")

    def test_multiple(self):
        events = worker.Events()
        data = (self.message("first") + b'{"type":"item.completed","item":{"type":"command_execution","text":"ignore"}}\n'
                + self.message("final é") + self.done)
        for byte in data:
            events.feed(bytes([byte]))
        self.assertIsNone(events.failure())
        self.assertEqual(events.report, "final é")

    def test_invalid(self):
        for suffix in [b"", b"bad\n", b"[]\n", b"\xff\n", self.done[:-1],
                       self.done+b"{", b'{"type":"turn.failed"}\n', b'{"type":"error"}\n']:
            events = worker.Events()
            events.feed(self.message("partial") + suffix)
            self.assertTrue(events.failure())
            self.assertEqual(events.report, "partial")
        for data in [self.done, self.message(" ") + self.done, self.message(None),
                     self.message("é"*131073), b"x"*(worker.MAX_LINE+1)]:
            events = worker.Events()
            events.feed(data)
            self.assertTrue(events.failure())
            self.assertIsNone(events.report)
