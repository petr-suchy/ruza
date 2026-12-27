import importlib.util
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
                                       env={"HOME": str(home)})
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as client:
                init = await client.initialize()
                self.assertEqual(init.serverInfo.name, "Ruza")
                tools = await client.list_tools()
                self.assertCountEqual([t.name for t in tools.tools], [
                    "ping", "get_computer_info", "get_system_status", "list_projects",
                    "get_git_status", "get_git_diff"])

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
                self.assertEqual(await call("get_git_status", project="demo"), {"entries": []})
                self.assertEqual(await call("get_git_diff", project="demo"),
                                 {"patch": "", "staged": False, "truncated": False})
