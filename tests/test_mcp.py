import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ruza import mcp_server as server, projects


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        registry = patch.object(projects, "registry_path", return_value=home / "projects.json")
        registry.start()
        self.addCleanup(registry.stop)
        self.root = home / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        projects.register("demo", self.root)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True)

    def test_tools(self):
        self.assertTrue(server.ping()["ok"])
        self.assertIn("machine", server.get_computer_info())
        self.assertEqual(len(server.get_system_status()["load_average"]), 3)
        self.assertEqual(server.list_projects(), {"projects": ["demo"]})
        file = self.root / "example"
        file.write_text("first\n")
        self.git("add", "example")
        file.write_text("second version\n")
        self.git("config", "core.fsmonitor", "touch marker")
        self.assertEqual(server.get_git_status("demo")["entries"],
                         [{"code": "AM", "path": "example"}])
        self.assertIn("+second version", server.get_git_diff("demo")["patch"])
        self.assertIn("+first", server.get_git_diff("demo", True)["patch"])
        self.assertFalse((self.root / "marker").exists())
        self.git("config", "--unset", "core.fsmonitor")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "initial")
        self.assertEqual(server.get_git_diff("demo", True)["patch"], "")

    def commit_files(self):
        self.git("add", "-A")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "files")

    def test_head_files(self):
        (self.root / "dir").mkdir()
        paths = ["--help", "dir/a *\n", "dir/a b", "é"]
        for path in paths:
            (self.root / path).write_text(path)
        self.commit_files()
        (self.root / "é").unlink()
        (self.root / "--help").write_text("changed")
        self.git("add", "-A")
        (self.root / "extra").touch()
        self.assertEqual(server.list_project_files("demo")["files"], paths)
        for path in paths:
            self.assertEqual(server.read_project_file("demo", path),
                             {"path": path, "content": path})

    def test_head_boundaries(self):
        (self.root / "dir").mkdir()
        (self.root / "dir/file").write_text("x" * 200)
        (self.root / "link").symlink_to("dir/file")
        (self.root / "binary").write_bytes(b"a\0b")
        (self.root / "invalid").write_bytes(b"\xff")
        self.commit_files()
        self.git("update-index", "--add", "--cacheinfo", "160000", "1" * 40, "module")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "gitlink")
        for path in ("", ".", "../file", "dir/../link", "dir//file", "./dir/file",
                     "/etc/passwd", "C:\\file", "dir/file/", "dir", "link", "module",
                     "binary", "invalid", "dir/*", ":(glob)**", "dir/file\0", "missing"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                server.read_project_file("demo", path)
        for attr, value in (("OUTPUT_LIMIT", 100), ("GIT_TIMEOUT", 0)):
            with patch.object(server, attr, value), self.assertRaises(ValueError):
                server.read_project_file("demo", "dir/file")
        with patch.object(server, "OUTPUT_LIMIT", 2), self.assertRaises(ValueError):
            server.list_project_files("demo")
        with self.assertRaises(ValueError):
            server.list_project_files(str(self.root))
        with self.assertRaises(ValueError):
            server.read_project_file("unknown", "dir/file")

    def test_boundary(self):
        child = self.root / "child"
        child.mkdir()
        projects.register("child", child)
        for key in ("child", "../demo", str(self.root), "unknown", "--help", "-c", "--output=marker"):
            with self.assertRaises(ValueError):
                server.get_git_status(key)
        (self.root / ".git/index").symlink_to(self.root.parent / "projects.json")
        with self.assertRaises(ValueError):
            server.get_git_diff("demo")


    def test_empty(self):
        self.assertEqual(server.get_git_status("demo"), {"entries": []})
        self.assertEqual(server.get_git_diff("demo"),
                         {"patch": "", "staged": False, "truncated": False})
        with patch.object(server, "projects", return_value={}):
            self.assertEqual(server.list_projects(), {"projects": []})

    def test_worktree(self):
        self.git("-c", "user.name=Test", "-c", "user.email=t@example.org",
                 "commit", "--allow-empty", "-qm", "base")
        linked = self.root.parent / "linked"
        self.git("worktree", "add", "-q", "--detach", str(linked))
        projects.register("linked", linked)
        with self.assertRaises(ValueError):
            server.get_git_status("linked")

    def test_helpers_and_writes(self):
        file = self.root / "file"
        file.write_text("before\n")
        self.git("add", "file")
        file.write_text("after\n")
        helper = self.root.parent / "helper"
        marker = self.root.parent / "marker"
        helper.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
        helper.chmod(0o700)
        self.git("config", "diff.external", str(helper))
        self.git("config", "filter.bad.clean", str(helper))
        self.git("config", "diff.bad.textconv", str(helper))
        (self.root / ".gitattributes").write_text("file filter=bad diff=bad\n")

        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.root.rglob("*")}

        before = snapshot()
        with patch.dict("os.environ", GIT_EXTERNAL_DIFF=str(helper)):
            server.get_git_status("demo")
            self.assertIn("+after", server.get_git_diff("demo")["patch"])
            server.get_git_diff("demo", True)
        self.assertFalse(marker.exists())
        self.assertEqual(before, snapshot())

    def test_limits(self):
        file = self.root / "large"
        file.write_text("a" * 500000)
        self.git("add", "large")
        result = server.get_git_diff("demo", True)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["patch"]), 100000)
        with patch.object(server, "OUTPUT_LIMIT", 2):
            with self.assertRaises(ValueError):
                server.get_git_status("demo")
        with patch.object(server, "GIT_TIMEOUT", 0.05):
            with self.assertRaises(TimeoutError):
                server._capture(["/bin/sleep", "5"], self.root, {}, False)


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install Ruza's mcp extra")
class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        root = home / "repo"
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        params = StdioServerParameters(command=sys.executable, args=["-m", "ruza.mcp_server"],
                                       env={"PYTHONPATH": os.environ.get("PYTHONPATH", ""), "HOME": str(home)})
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as client:
                init = await client.initialize()
                self.assertEqual(init.serverInfo.name, "Ruza")
                tools = await client.list_tools()
                self.assertCountEqual([t.name for t in tools.tools], [
                    "ping", "get_computer_info", "get_system_status", "list_projects",
                    "get_git_status", "get_git_diff", "list_project_files", "read_project_file",
                    "submit_task", "cancel_task", "get_task_status", "get_task_result"])

                async def call(name, **args):
                    result = await client.call_tool(name, args)
                    self.assertFalse(result.isError, result)
                    return result.structuredContent

                self.assertEqual(await call("ping"), {"ok": True})
                self.assertIn("machine", await call("get_computer_info"))
                self.assertEqual(len((await call("get_system_status"))["load_average"]), 3)
                self.assertEqual(await call("list_projects"), {"projects": []})
                with patch.dict("os.environ", HOME=str(home)):
                    projects.register("demo", root)
                self.assertEqual(await call("list_projects"), {"projects": ["demo"]})
                other = await call("submit_task", project="demo", task="discard")
                self.assertEqual((await call("cancel_task", **other))["status"], "canceled")
                self.assertEqual((await call("get_task_status", **other))["status"], "canceled")
                self.assertTrue((await client.call_tool("cancel_task", other)).isError)
                key = await call("submit_task", project="demo", task="review")
                self.assertEqual((await call("get_task_status", **key))["status"], "pending")
                self.assertIsNone((await call("get_task_result", **key))["result"])
                from ruza import tasks
                with patch.dict("os.environ", HOME=str(home)):
                    attempt = tasks.claim(**key)
                    tasks.finish(**key, execution_id=attempt, status="completed", result="reviewed", code=0)
                self.assertEqual((await call("get_task_result", **key))["result"], "reviewed")
                self.assertEqual(await call("get_git_status", project="demo"), {"entries": []})
                self.assertEqual(await call("get_git_diff", project="demo"),
                                 {"patch": "", "staged": False, "truncated": False})

    @unittest.skipUnless(sys.platform == "linux", "Linux queue")
    async def test_local_worker_and_restart(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        root = home / "repo"
        subprocess.run(["git", "init", "-q", root], check=True)
        with patch.dict(os.environ, HOME=str(home)):
            projects.register("demo", root)
        launcher = home / "codex"
        launcher.write_text("""#!/bin/sh
set -eu
[ "$#" = 4 ] && [ "$1" = exec ] && [ "$2" = --ephemeral ] &&
[ "$3" = --json ] && [ "$4" = - ] || exit 99
report() {
    echo '{"type":"item.completed","item":{"type":"agent_message","text":"'"$1"'"}}'
    echo '{"type":"turn.completed"}'
}
read -r action
echo "$action" >> calls
case "$action" in
    crash)
        exec >/dev/null 2>&1
        kill -9 "$PPID"
        i=0
        while [ ! -f release ] && [ "$i" -lt 500 ]; do
            /bin/sleep 0.02
            i=$((i+1))
        done
        printf late > done
        ;;
    fail) report partial; exit 7;;
    stop) kill -TERM "$$";;
    empty) exit 0;;
    *) report "$action";;
esac
""")
        launcher.chmod(0o700)
        env = dict(os.environ, HOME=str(home), PATH=str(home))
        params = StdioServerParameters(command=sys.executable, args=["-m", "ruza.mcp_server"],
                                       env={"PYTHONPATH": os.environ.get("PYTHONPATH", ""), "HOME": str(home), "PATH": str(home)})

        def cli(command, key, expected=0):
            argv = [sys.executable, "-m", "ruza", command, key["task_id"]]
            if command == "run":
                argv.append("--yes")
            proc = subprocess.run(argv,
                                  env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, expected, proc.stderr)
            return proc.stdout

        async def call(name, **args):
            response = await client.call_tool(name, args)
            self.assertFalse(response.isError, response)
            return response.structuredContent

        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            self.assertTrue((await client.call_tool("submit_task", dict(project="bad", task="x"))).isError)
            prompt = "--help; $(touch injected)"
            for action, rc, status, result in [
                (prompt, 0, "completed", prompt), ("empty", 1, "failed", None),
                ("fail", 1, "failed", "partial"), ("stop", 1, "blocked", None),
                ("crash", -9, "running", None)
            ]:
                key = await call("submit_task", project="demo", task=action+"\n")
                self.assertEqual((await call("get_task_status", **key))["status"], "pending")
                self.assertIn(action, cli("show", key))
                if action == prompt:
                    self.assertFalse((root / "calls").exists())
                    completed = key
                cli("run", key, rc)
                self.assertEqual((await call("get_task_status", **key))["status"], status)
                self.assertEqual((await call("get_task_result", **key))["result"], result)
                cli("run", key, 1)
            pending = await call("submit_task", project="demo", task="waiting")
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            self.assertEqual((await call("get_task_result", **completed))["result"], prompt)
            self.assertEqual((await call("get_task_status", **key))["status"], "running")
            cli("run", pending, 1)
            import time
            cli("interrupt", key, 1)
            (root / "release").touch()
            attempt = (await call("get_task_status", **key))["execution_id"]
            self.assertTrue(attempt)
            self.assertFalse((root / ".ai").exists())
            self.assertFalse((root / ".gitignore").exists())
            late = root / "done"
            for _ in range(200):
                if late.exists():
                    break
                time.sleep(0.01)
            self.assertEqual(late.read_text(), "late")
            cli("interrupt", key)
            self.assertIsNone((await call("get_task_result", **key))["result"])
            cli("run", key, 1)
            self.assertEqual((await call("get_task_status", **key))["status"], "blocked")
            self.assertEqual((await call("get_task_status", **pending))["status"], "pending")
            config = home / ".config/ruza"
            self.assertEqual(config.stat().st_mode & 0o777, 0o700)
            self.assertEqual((config / "tasks.sqlite3").stat().st_mode & 0o777, 0o600)
            (config / "projects.json").write_text("{}")
            cli("run", pending, 1)
            self.assertEqual((root / "calls").read_text().splitlines(),
                             [prompt, "empty", "fail", "stop", "crash"])
