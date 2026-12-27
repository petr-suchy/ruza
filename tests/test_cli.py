from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ruza import cli, tasks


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
        self.assertIn("{pending,show,run,interrupt}", output.getvalue())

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
