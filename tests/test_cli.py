import contextlib
import base64
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ruza import cli


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.previous = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.previous)

    def run_cli(self, command):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = cli.main([command])
        return code, output.getvalue()

    def test_init_is_idempotent_and_preserves_content(self):
        (self.root / ".gitignore").write_text("custom", encoding="utf-8")
        self.assertEqual(self.run_cli("init")[0], 0)
        task = self.root / ".ai/task.md"
        task.write_text("keep me", encoding="utf-8")
        self.assertEqual(self.run_cli("init")[0], 0)
        self.assertEqual(task.read_text(encoding="utf-8"), "keep me")
        self.assertEqual((self.root / ".gitignore").read_text(), "custom\n.ai/\n")
        for name in ("task.md", "result.md", "context.md"):
            self.assertTrue((self.root / ".ai" / name).is_file())

    def test_init_recognizes_existing_root_ignore(self):
        (self.root / ".gitignore").write_text("/.ai/\n", encoding="utf-8")
        self.run_cli("init")
        self.assertEqual((self.root / ".gitignore").read_text(), "/.ai/\n")

    def test_task_from_subdirectory_in_unborn_repository(self):
        self.run_cli("init")
        subdir = self.root / "nested"
        subdir.mkdir()
        os.chdir(subdir)
        with patch.object(cli, "clipboard", return_value="Úkol pro Růžu\n"):
            self.assertEqual(self.run_cli("task")[0], 0)
        self.assertEqual((self.root / ".ai/task.md").read_text(encoding="utf-8"), "Úkol pro Růžu\n")
        metadata = (self.root / ".ai/context.md").read_text(encoding="utf-8")
        self.assertIn(str(self.root), metadata)
        self.assertIn("no commits yet", metadata)
        self.assertIn("Current branch:", metadata)
        self.assertIn("Timestamp:", metadata)
        self.assertIn("Working tree dirty: yes", metadata)

    def test_context_committed_clean_and_dirty(self):
        self.run_cli("init")
        cli.git("add", ".gitignore")
        cli.git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "Initial")
        metadata = cli.context(self.root)
        self.assertIn(cli.git("rev-parse", "HEAD"), metadata)
        self.assertIn("Working tree dirty: no", metadata)
        (self.root / "untracked.txt").write_text("new")
        self.assertIn("Working tree dirty: yes", cli.context(self.root))
        cli.git("checkout", "--detach", "-q")
        self.assertIn("HEAD (detached)", cli.context(self.root))

    def test_result_missing_empty_and_success(self):
        code, message = self.run_cli("result")
        self.assertEqual(code, 1)
        self.assertIn("does not exist", message)
        self.run_cli("init")
        (self.root / ".ai/result.md").write_text(" \n")
        self.assertIn("empty", self.run_cli("result")[1])
        (self.root / ".ai/result.md").write_text("Hotovo, Růžo!\n", encoding="utf-8-sig")
        with patch.object(cli, "clipboard") as clipboard:
            self.assertEqual(self.run_cli("result")[0], 0)
            clipboard.assert_called_once_with(text="Hotovo, Růžo!\n")

    def test_task_requires_init_and_nonempty_clipboard(self):
        self.assertIn("ruza init", self.run_cli("task")[1])
        self.run_cli("init")
        with patch.object(cli, "clipboard", return_value="  "):
            self.assertIn("clipboard is empty", self.run_cli("task")[1])

    def test_task_preserves_czech_utf8_bytes(self):
        self.run_cli("init")
        text = 'ChatGPT ("Růža")\npříliš žluťoučký kůň\n'
        with patch.object(cli, "clipboard", return_value=text):
            self.assertEqual(self.run_cli("task")[0], 0)
        data = (self.root / ".ai/task.md").read_bytes()
        self.assertEqual(data, text.encode("utf-8"))
        self.assertEqual(data.decode("utf-8"), text)

    @unittest.skipUnless(os.name == "nt", "Requires Windows PowerShell")
    def test_powershell_clipboard_transport_preserves_czech(self):
        # Replace only the clipboard data source inside real PowerShell.
        # Exercise its output encoding, Python decoding, and file writing
        # without modifying or depending on the user's actual clipboard.
        self.run_cli("init")
        text = 'ChatGPT ("Růža")\npříliš žluťoučký kůň\n'
        payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
        run = subprocess.run

        def with_clipboard_fixture(command, **kwargs):
            if command[0] == "powershell.exe":
                command = list(command)
                script = base64.b64decode(command[-1]).decode("utf-16-le")
                fixture = (
                    "[System.Text.Encoding]::UTF8.GetString("
                    f"[Convert]::FromBase64String('{payload}'))"
                )
                self.assertIn("Get-Clipboard -Raw", script)
                script = script.replace("Get-Clipboard -Raw", fixture)
                command[-1] = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
            return run(command, **kwargs)

        with patch.object(cli.subprocess, "run", side_effect=with_clipboard_fixture):
            self.assertEqual(cli.clipboard(), text)
            self.assertEqual(self.run_cli("task")[0], 0)
        self.assertEqual((self.root / ".ai/task.md").read_bytes(), text.encode("utf-8"))

    def test_outside_repository(self):
        with tempfile.TemporaryDirectory() as outside:
            os.chdir(outside)
            code, message = self.run_cli("init")
            self.assertEqual(code, 1)
            self.assertIn("inside a Git repository", message)
            os.chdir(self.root)


if __name__ == "__main__":
    unittest.main()
