from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ruza import cli, projects, tasks


class QueueCliTests(unittest.TestCase):
    def test_removed_commands(self):
        for command in ("init", "task", "computer", "result"):
            with self.subTest(command=command), redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as exc:
                cli.main([command])
            self.assertEqual(exc.exception.code, 2)

    def test_help(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as exc:
            cli.main(["--help"])
        self.assertEqual(exc.exception.code, 0)
        self.assertIn("{pending,show,run,interrupt,cancel,register}", output.getvalue())

    def test_register_help(self):
        with redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as exc:
            cli.main(["register", "-h"])
        self.assertEqual(exc.exception.code, 0)
        self.assertIn("NAME DIRECTORY", output.getvalue())

    def test_register(self):
        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", HOME=home):
            root = Path(home) / "repo"
            root.mkdir()
            self.assertEqual(cli.main(["register", "demo", str(root)]), 0)
            self.assertEqual(projects.projects(), {"demo": str(root.resolve())})
            self.assertFalse((projects.registry_path().parent / "tasks.sqlite3").exists())

    def test_register_invalid_name(self):
        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", HOME=home):
            with redirect_stderr(io.StringIO()) as error:
                self.assertEqual(cli.main(["register", "bad name", home]), 1)
            self.assertIn("Use letters, digits, underscores or hyphens", error.getvalue())
            self.assertFalse(projects.registry_path().exists())

    def test_jsonl_only(self):
        with patch("shutil.which", return_value="/bin/codex"):
            self.assertEqual(cli.codex_command(), ["/bin/codex", "exec", "--ephemeral", "--json", "-"])
        with patch("shutil.which", return_value=None), self.assertRaises(cli.RuzaError):
            cli.codex_command()

    def test_linux_required(self):
        with patch("sys.platform", "win32"), redirect_stderr(io.StringIO()) as error:
            self.assertEqual(cli.main(["pending"]), 1)
        self.assertIn("requires Linux", error.getvalue())

    def test_old_schema_left_intact(self):
        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", HOME=home):
            path = Path(home) / ".config/ruza/tasks.sqlite3"
            path.parent.parent.mkdir(mode=0o700)
            path.parent.mkdir(mode=0o700)
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE tasks(root TEXT, status TEXT, result TEXT)")
                db.execute("INSERT INTO tasks VALUES ('demo', 'completed', 'historical')")
                db.commit()
            finally:
                db.close()
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "manual upgrade"):
                tasks.pending()
            self.assertEqual(path.read_bytes(), before)


class SelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.start_patch(patch.dict("os.environ", HOME=tmp.name))
        self.root = Path(tmp.name) / "repo\x1b[2J\r"
        (self.root / ".git").mkdir(parents=True)
        projects.register("demo", self.root)
        self.output = self.start_patch(patch("sys.stdout", io.StringIO()))
        self.errors = self.start_patch(patch("sys.stderr", io.StringIO()))
        self.tty = self.start_patch(patch("sys.stdin.isatty", return_value=True))
        self.start_patch(patch.object(self.output, "isatty", return_value=True))
        self.read = self.start_patch(patch("builtins.input"))
        self.launch = self.start_patch(patch.object(cli, "run_task"))

    def start_patch(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def submit(self, text="first"):
        return tasks.submit_task("demo", text)["task_id"]

    def test_cancel(self):
        key = self.submit()
        self.assertEqual(cli.main(["cancel", key]), 0)
        self.assertIn(key, self.output.getvalue())
        self.assertEqual(tasks.lookup(key)["status"], "canceled")
        self.assertEqual(cli.main(["cancel", key]), 1)
        self.assertIn("Task is not pending", self.errors.getvalue())
        self.read.assert_not_called()
        self.launch.assert_not_called()

    def test_empty(self):
        for command in ("show", "run"):
            self.assertEqual(cli.main([command]), 0)
        self.assertEqual(self.output.getvalue().count("No pending tasks"), 2)
        self.read.assert_not_called()
        self.launch.assert_not_called()

    def test_one_and_explicit(self):
        key = self.submit()
        self.assertEqual(cli.main(["show"]), 0)
        self.read.assert_not_called()
        self.read.side_effect = ["Y", " yes "]
        for args in (["run"], ["run", key], ["run", "--yes", key]):
            self.assertEqual(cli.main(args), 0)
            self.assertEqual(self.launch.call_args.args[0]["task_id"], key)
        self.assertEqual(self.read.call_count, 2)
        self.assertEqual(self.launch.call_count, 3)

    def test_menu_review_and_escape(self):
        self.submit()
        text = "é\x1b]0;title\x07\r\x9b\u202e\n" + "x"*200 + "end"
        key = self.submit(text)

        def answer(message):
            with cli.project_lock(self.root):
                output = self.output.getvalue()
                for char in "\x1b\x07\r\x9b\u202e":
                    self.assertNotIn(char, output)
                if "number" in message:
                    self.assertIn("1. demo  first", output)
                    self.assertIn(r"2. demo  é\x1b]0;title\x07\r\x9b\u202e\n", output)
                    self.assertNotIn("end", output)
                    return "2"
                self.assertIn(key, output)
                self.assertIn(str(self.root.parent) + r"/repo\x1b[2J\r", output)
                self.assertIn("x"*200 + "end", output)
                return "yes"

        self.read.side_effect = answer
        self.assertEqual(cli.main(["run"]), 0)
        self.assertEqual(self.launch.call_args.args[0]["task"], text)
        self.read.side_effect = ["1"]
        self.assertEqual(cli.main(["show"]), 0)
        self.assertEqual(self.launch.call_count, 1)

    def test_cancel_and_invalid(self):
        key = self.submit()
        self.submit("second")
        with patch.object(tasks, "claim") as claim, patch.object(cli, "project_lock") as lock:
            for answer in ("", "q", "0", "-1", "3", "no", "maybe", EOFError, KeyboardInterrupt):
                for args, replies in [(["run"], [answer]), (["show"], [answer]),
                                      (["run"], ["1", answer]), (["run", key], [answer])]:
                    self.read.side_effect = replies
                    self.assertEqual(cli.main(args), 1)
            lock.assert_not_called()
            claim.assert_not_called()
        self.launch.assert_not_called()
        self.assertEqual(len(tasks.pending()), 2)

    def test_noninteractive(self):
        self.tty.return_value = False
        key = self.submit()
        self.assertEqual(cli.main(["show"]), 0)
        self.assertEqual(cli.main(["run"]), 1)
        self.submit("second")
        for args in (["run"], ["show"], ["run", key], ["run", key[:8], "--yes"]):
            self.assertEqual(cli.main(args), 1)
        self.launch.assert_not_called()
        self.assertEqual(cli.main(["run", key, "--yes"]), 0)
        self.read.assert_not_called()

    def test_usage_errors(self):
        key = self.submit()
        for args in (["run", "--yes"], ["run", key, "--y"], ["show", key, "--yes"],
                     ["cancel"], ["interrupt"], ["interrupt", key, "--yes"], ["pending", "--yes"]):
            with self.assertRaises(SystemExit) as error:
                cli.main(args)
            self.assertEqual(error.exception.code, 2)
        self.launch.assert_not_called()
        self.read.assert_not_called()

    def test_menu_snapshot(self):
        first = self.submit()
        second = self.submit("second")

        def choose(message):
            tasks.claim(first)
            self.submit("third")
            return "2"

        self.read.side_effect = choose
        self.assertEqual(cli.main(["show"]), 0)
        self.assertIn(second, self.output.getvalue())

    def test_stale_selection_and_confirmation(self):
        key = self.submit()
        self.submit("second")

        def race(message):
            execution = tasks.claim(key)
            tasks.finish(key, "completed", execution_id=execution)
            return "1" if "number" in message else "yes"

        self.read.side_effect = race
        self.assertEqual(cli.main(["run"]), 1)
        self.assertEqual(cli.main(["show", key]), 0)
        key = self.submit("new")
        self.assertEqual(cli.main(["run", key]), 1)

        self.assertEqual(self.errors.getvalue().count("Task is not pending"), 2)

        def revoke(message):
            projects.registry_path().write_text("{}")
            return "yes"

        self.read.side_effect = revoke
        self.assertEqual(cli.main(["run"]), 1)
        self.assertIn("Unknown or unavailable task", self.errors.getvalue())
        self.launch.assert_not_called()
