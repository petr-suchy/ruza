from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ruza import cli, projects, tasks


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

    @patch("ruza.cli.codex_command", return_value=["mock", "--output-last-message", "output"])
    def test_worker(self, launcher):
        for outcome, expected in [(0, "completed"), (5, "failed"),
                                  (FileNotFoundError, "blocked"), (KeyboardInterrupt, "blocked")]:
            key = tasks.submit_task("demo", "$(false)")["task_id"]

            def launch(command, cwd, input, shell, check, pass_fds):
                self.assertFalse(shell)
                self.assertEqual(input, b"$(false)")
                if not isinstance(outcome, int):
                    raise outcome
                (cwd / command[2]).write_text("report")
                return subprocess.CompletedProcess(command, outcome)

            with patch("subprocess.run", side_effect=launch) as mock:
                if outcome is KeyboardInterrupt:
                    with self.assertRaises(KeyboardInterrupt):
                        cli.main(["run", key])
                else:
                    self.assertEqual(cli.main(["run", key]), int(bool(outcome)))
                self.assertEqual(cli.main(["run", key]), 1)
                mock.assert_called_once()
            row = tasks.get_task_result(key)
            self.assertEqual(row["status"], expected)
            self.assertTrue(row["completed_at"])
            if isinstance(outcome, int):
                self.assertEqual(row["result"], "report")
                self.assertEqual(row["exit_code"], outcome)

    @patch("ruza.cli.codex_command", return_value=["mock", "--output-last-message", "output"])
    def test_oversized_report(self, launcher):
        def launch(*args, **kwargs):
            (self.root / args[0][2]).write_bytes(b"x" * 262145)
            return subprocess.CompletedProcess(args, 0)

        with patch("subprocess.run", side_effect=launch):
            self.assertEqual(cli.main(["run", self.key]), 1)
        row = tasks.get_task_result(self.key)
        self.assertEqual(row["status"], "failed")
        self.assertIsNone(row["result"])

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

    @patch("ruza.cli.codex_command", return_value=["mock", "--output-last-message", "output"])
    def test_late_write(self, launcher):
        old = tasks.claim(self.key)
        stale = self.root / ".ai" / old / "result.md"
        stale.parent.mkdir(parents=True)
        self.assertEqual(cli.main(["interrupt", self.key]), 0)
        key = tasks.submit_task("demo", "new")["task_id"]

        def launch(command, **kwargs):
            stale.write_text("late")
            (self.root / ".ai/result.md").write_text("clipboard")
            self.assertNotEqual(self.root / command[2], stale)
            return subprocess.CompletedProcess(command, 0)

        with patch("subprocess.run", side_effect=launch):
            self.assertEqual(cli.main(["run", key]), 1)
        self.assertIsNone(tasks.lookup(key)["result"])
