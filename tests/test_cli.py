import contextlib
import base64
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ruza import cli


@patch.object(sys, "platform", "linux")
class LinuxClipboardTests(unittest.TestCase):
    def test_read_and_write(self):
        text = "Růža\r\npříliš žluťoučký kůň\n"
        data = text.encode("utf-8")
        wayland = (["wl-paste", "--no-newline", "--type", "text"], ["wl-copy"])
        x11 = (["xclip", "-selection", "clipboard", "-out"],
               ["xclip", "-selection", "clipboard", "-in"])
        for env, (read, write) in (
            ({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, wayland),
            ({"XDG_SESSION_TYPE": "wayland"}, wayland),
            ({"DISPLAY": ":0"}, x11),
            ({"XDG_SESSION_TYPE": "x11"}, x11),
        ):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True), \
                    patch.object(subprocess, "run") as run:
                run.return_value.stdout = data
                self.assertEqual(cli.clipboard(), text)
                run.assert_called_once_with(read, input=None, stdout=subprocess.PIPE, check=True)
                run.reset_mock()
                self.assertEqual(cli.clipboard(text=text), "")
                run.assert_called_once_with(write, input=data, stdout=subprocess.DEVNULL, check=True)

    def test_missing_utility(self):
        for session, text, tool, package in (
            ("wayland", None, "wl-paste", "wl-clipboard"),
            ("wayland", "result", "wl-copy", "wl-clipboard"),
            ("x11", None, "xclip", "xclip"),
        ):
            with self.subTest(tool=tool), patch.dict(os.environ, {"XDG_SESSION_TYPE": session}, clear=True), \
                    patch.object(subprocess, "run", side_effect=FileNotFoundError):
                with self.assertRaisesRegex(cli.RuzaError, f"{tool}.*apt install {package}"):
                    cli.clipboard(text=text)

    @patch.dict(os.environ, {}, clear=True)
    def test_no_display(self):
        with self.assertRaisesRegex(cli.RuzaError, "Wayland or X11"):
            cli.clipboard()

    @patch.dict(os.environ, {"DISPLAY": ":0"}, clear=True)
    def test_command_failure(self):
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "xclip")):
            with self.assertRaisesRegex(cli.RuzaError, "xclip.*exit code 1"):
                cli.clipboard(text="result")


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

    def prepare_computer_task(self):
        self.run_cli("init")
        text = 'ChatGPT ("Růža")\r\npříliš žluťoučký kůň\n'
        (self.root / ".ai/task.md").write_bytes(text.encode("utf-8"))
        (self.root / ".ai/result.md").write_text("old successful result", encoding="utf-8")
        return text

    def run_computer(self, effect, executable="mock-codex.exe"):
        # Only Codex is mocked: repository discovery still runs real Git.
        real_run = subprocess.run

        def dispatch(command, **kwargs):
            if command[0] == "git":
                return real_run(command, **kwargs)
            self.assertEqual(command[0], executable)
            return effect(command, **kwargs)

        with patch.object(cli.shutil, "which", return_value=executable), \
                patch.object(cli.subprocess, "run", side_effect=dispatch), \
                patch.object(cli, "clipboard") as clipboard:
            outcome = self.run_cli("computer")
            clipboard.assert_not_called()
            return outcome

    def test_computer_from_subdirectory_preserves_utf8_and_replaces_result(self):
        text = self.prepare_computer_task()
        nested = self.root / "nested"
        nested.mkdir()
        os.chdir(nested)
        final = "Hotovo, Růža: příliš žluťoučký kůň\n"

        def codex(command, **kwargs):
            self.assertEqual(command, ["mock-codex.exe", "exec", "--output-last-message", ".ai/result.md", "-"])
            self.assertEqual(kwargs, dict(cwd=self.root, input=text.encode("utf-8"), shell=False, check=False))
            self.assertTrue((kwargs["cwd"] / ".ai").is_dir())
            self.assertFalse((self.root / ".ai/result.md").exists())
            (self.root / ".ai/result.md").write_bytes(final.encode("utf-8"))
            return subprocess.CompletedProcess(command, 0)

        code, message = self.run_computer(codex)
        self.assertEqual(code, 0, message)
        self.assertIn("ruza result", message)
        self.assertEqual((self.root / ".ai/result.md").read_bytes(), final.encode("utf-8"))

    def test_computer_rejects_missing_empty_and_invalid_utf8_task(self):
        def unexpected(*args, **kwargs):
            self.fail("Codex must not run for an invalid task")

        self.assertIn("does not exist", self.run_computer(unexpected)[1])
        self.run_cli("init")
        for data, expected in ((b" \r\n", "empty"), (b"\xff", "utf-8")):
            with self.subTest(data=data):
                (self.root / ".ai/task.md").write_bytes(data)
                code, message = self.run_computer(unexpected)
                self.assertEqual(code, 1)
                self.assertIn(expected, message)

    def test_computer_reports_missing_codex_without_removing_old_result(self):
        self.prepare_computer_task()
        code, message = self.run_computer(lambda *a, **kw: self.fail("Unexpected launch"), executable=None)
        self.assertEqual(code, 1)
        self.assertIn("Codex CLI was not found", message)
        self.assertEqual((self.root / ".ai/result.md").read_text(encoding="utf-8"), "old successful result")

    def test_computer_reports_launch_failure_and_removes_old_result(self):
        self.prepare_computer_task()

        def disappeared(*args, **kwargs):
            raise FileNotFoundError("Codex disappeared")

        code, message = self.run_computer(disappeared)
        self.assertEqual(code, 1)
        self.assertIn("could not be started", message)
        self.assertFalse((self.root / ".ai/result.md").exists())

    def test_computer_checks_exit_code_before_result(self):
        for produce_result in (False, True):
            with self.subTest(produce_result=produce_result):
                self.prepare_computer_task()

                def failed(command, **kwargs):
                    self.assertFalse((self.root / ".ai/result.md").exists())
                    if produce_result:
                        (self.root / ".ai/result.md").write_text("partial response", encoding="utf-8")
                    return subprocess.CompletedProcess(command, 7)

                code, message = self.run_computer(failed)
                self.assertEqual(code, 1)
                self.assertIn("exit code 7", message)

    def test_computer_rejects_missing_empty_and_invalid_utf8_result(self):
        for data, expected in ((None, "did not create"), (b"", "empty"), (b" \r\n", "empty"), (b"\xff", "utf-8")):
            with self.subTest(data=data):
                self.prepare_computer_task()

                def codex(command, **kwargs):
                    if data is not None:
                        (self.root / ".ai/result.md").write_bytes(data)
                    return subprocess.CompletedProcess(command, 0)

                code, message = self.run_computer(codex)
                self.assertEqual(code, 1)
                self.assertIn(expected, message)

    def test_codex_native_and_posix_launchers_run_directly(self):
        for platform, executable in (("win32", "codex.exe"), ("win32", "codex.com"), ("linux", "/usr/bin/codex"), ("darwin", "/usr/local/bin/codex")):
            with self.subTest(platform=platform, executable=executable), \
                    patch.object(cli.sys, "platform", platform), \
                    patch.object(cli.shutil, "which", return_value=executable):
                self.assertEqual(cli.codex_command(), [executable, "exec", "--output-last-message", ".ai/result.md", "-"])

    def test_windows_npm_shims_resolve_to_batch_command(self):
        directory = self.root / "npm shims & tools"
        directory.mkdir()
        batch = directory / "codex.cmd"
        batch.touch()
        interpreter = r"C:\Windows\System32\cmd.exe"
        expected = f'{interpreter} /d /s /v:off /c ""{batch}" exec --output-last-message .ai/result.md -"'
        for name in ("codex", "codex.ps1", "codex.cmd", "codex.CMD"):
            with self.subTest(name=name), patch.object(cli.sys, "platform", "win32"), \
                    patch.dict(cli.os.environ, {"COMSPEC": interpreter}), \
                    patch.object(cli.shutil, "which", return_value=str(directory / name)):
                command = cli.codex_command()
                self.assertEqual(command.lower(), expected.lower())

    def test_windows_launcher_fallback_and_useful_errors(self):
        batch = self.root / "codex.cmd"
        interpreter = r"C:\Windows\System32\cmd.exe"
        with patch.object(cli.sys, "platform", "win32"), \
                patch.dict(cli.os.environ, {"COMSPEC": interpreter}), \
                patch.object(cli.shutil, "which", side_effect=[str(self.root / "codex"), str(batch)]) as which:
            self.assertIn(str(batch), cli.codex_command())
            self.assertEqual([call.args[0] for call in which.call_args_list], ["codex", "codex.cmd"])
        with patch.object(cli.sys, "platform", "win32"), \
                patch.object(cli.shutil, "which", side_effect=[str(self.root / "codex"), None, None, None]):
            with self.assertRaisesRegex(cli.RuzaError, "Windows launcher was not found"):
                cli.codex_command()

    def test_windows_extensionless_shim_falls_back_to_native_executable(self):
        for native in ("codex.exe", "codex.com"):
            answers = [str(self.root / "codex"), None]
            if native.endswith(".com"):
                answers.append(None)
            answers.append(str(self.root / native))
            with self.subTest(native=native), \
                    patch.object(cli.sys, "platform", "win32"), \
                    patch.object(cli.shutil, "which", side_effect=answers):
                self.assertEqual(cli.codex_command(), [
                    str(self.root / native), "exec", "--output-last-message", ".ai/result.md", "-",
                ])
    def test_windows_batch_requires_command_interpreter(self):
        batch = self.root / "codex.cmd"
        interpreter = r"C:\Windows\System32\cmd.exe"
        with patch.object(cli.sys, "platform", "win32"), \
                patch.dict(cli.os.environ, {"COMSPEC": ""}), \
                patch.object(cli.shutil, "which", side_effect=[str(batch), interpreter]):
            self.assertTrue(cli.codex_command().startswith(interpreter))
        with patch.object(cli.sys, "platform", "win32"), \
                patch.dict(cli.os.environ, {"COMSPEC": ""}), \
                patch.object(cli.shutil, "which", side_effect=[str(batch), None]):
            with self.assertRaisesRegex(cli.RuzaError, "cmd.exe was not found"):
                cli.codex_command()

    def test_computer_windows_batch_subprocess_is_mocked_and_uses_utf8(self):
        text = self.prepare_computer_task()
        batch = self.root / "codex.cmd"
        interpreter = r"C:\Windows\System32\cmd.exe"

        def codex(command, **kwargs):
            self.assertEqual(command, f'{interpreter} /d /s /v:off /c ""{batch}" exec --output-last-message .ai/result.md -"')
            self.assertEqual(kwargs, dict(cwd=self.root, input=text.encode("utf-8"), shell=False, check=False))
            self.assertFalse((self.root / ".ai/result.md").exists())
            (self.root / ".ai/result.md").write_bytes(text.encode("utf-8"))
            return subprocess.CompletedProcess(command, 0)

        with patch.object(cli.sys, "platform", "win32"), \
                patch.dict(cli.os.environ, {"COMSPEC": interpreter}), \
                patch.object(cli.shutil, "which", return_value=str(batch)), \
                patch.object(cli, "repository_root", return_value=self.root), \
                patch.object(cli.subprocess, "run", side_effect=codex) as run, \
                patch.object(cli, "clipboard") as clipboard:
            code, message = self.run_cli("computer")
            self.assertEqual(code, 0, message)
            run.assert_called_once()
            clipboard.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Requires Windows cmd.exe")
    def test_real_cmd_with_fake_npm_launcher_preserves_arguments_stdin_and_exit(self):
        # A local Python probe replaces Codex completely; no network requests.
        directory = self.root / "npm shims & tools"
        directory.mkdir()
        probe = directory / "probe.py"
        probe.write_text(
            "import pathlib, sys\n"
            "assert sys.argv[1:] == ['exec', '--output-last-message', '.ai/result.md', '-']\n"
            "pathlib.Path('.ai/result.md').write_bytes(sys.stdin.buffer.read())\n"
            "sys.exit(7)\n", encoding="utf-8",
        )
        batch = directory / "codex.cmd"
        batch.write_text(f'@echo off\n"{sys.executable}" "{probe}" %*\n', encoding="utf-8")
        text = self.prepare_computer_task() + '\n& echo injected > unexpected.txt | %PATH% "quoted"\n'
        with patch.object(cli.shutil, "which", return_value=str(directory / "codex")):
            command = cli.codex_command()
        completed = subprocess.run(command, cwd=self.root, input=text.encode("utf-8"), shell=False, check=False)
        self.assertEqual(completed.returncode, 7)
        self.assertEqual((self.root / ".ai/result.md").read_bytes(), text.encode("utf-8"))
        self.assertFalse((self.root / "unexpected.txt").exists())


if __name__ == "__main__":
    unittest.main()
