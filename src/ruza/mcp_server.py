"""Stdio tools for Ubuntu."""

import os
import platform
import re
import selectors
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .projects import projects
from .tasks import cancel_task, submit_task, get_task_status, get_task_result


def ping() -> dict[str, Any]:
    """Check server connectivity."""
    return {"ok": True}


def get_computer_info() -> dict[str, Any]:
    """Identify the host and architecture."""
    return {"hostname": platform.node(), "system": platform.system(),
            "release": platform.release(), "machine": platform.machine()}


def get_system_status() -> dict[str, Any]:
    """Return CPU count and one, five and fifteen minute load averages."""
    return {"cpu_count": os.cpu_count(), "load_average": list(os.getloadavg())}


def list_projects() -> dict[str, Any]:
    """List registered project names."""
    return {"projects": sorted(projects())}


def _metadata(project):
    root = Path(projects()[project])
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError
    git = root / ".git"
    if git.is_symlink() or not git.is_dir():
        raise ValueError
    for name in ("HEAD", "index", "packed-refs", "refs", "objects"):
        path = git / name
        if path.is_symlink() or (path.is_dir() and any(p.is_symlink() for p in path.rglob("*"))):
            raise ValueError
    for name in ("commondir", "objects/info/alternates", "objects/info/http-alternates"):
        if (git / name).is_symlink() or (git / name).exists():
            raise ValueError
    return root, git


GIT_TIMEOUT = 10
OUTPUT_LIMIT = 400_000


def _capture(command, root, env, allow_partial, *, errors="replace"):
    deadline = time.monotonic() + GIT_TIMEOUT
    data = bytearray()
    with selectors.DefaultSelector() as selector, subprocess.Popen(
        command, cwd=root, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise TimeoutError
                block = os.read(proc.stdout.fileno(), min(65536, OUTPUT_LIMIT + 1 - len(data)))
                if not block:
                    if proc.wait(timeout=deadline - time.monotonic()):
                        raise ValueError
                    break
                data.extend(block)
                if len(data) > OUTPUT_LIMIT:
                    if not allow_partial:
                        raise ValueError
                    break
        finally:
            if proc.poll() is None:
                proc.kill()
    return data.decode("utf-8", errors=errors)


def _read(project, *args):
    try:
        root, git = _metadata(project)
        # Present only the data Git needs. Local config can install executable
        # filters, redirect the worktree or include files outside the project.
        with TemporaryDirectory() as directory:
            view = Path(directory)
            head = git / "HEAD"
            if not head.is_file() or head.stat().st_size > 4096:
                raise ValueError
            (view / "HEAD").write_bytes(head.read_bytes())
            for name in ("packed-refs", "refs", "objects"):
                if (git / name).exists():
                    (view / name).symlink_to(git / name)
            env = {"PATH": "/usr/bin:/bin", "HOME": directory,
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1",
                   "GIT_OPTIONAL_LOCKS": "0", "GIT_INDEX_FILE": str(git / "index"),
                   "GIT_DIR": directory, "GIT_WORK_TREE": str(root)}
            command = ["/usr/bin/git", "--no-pager", "--no-optional-locks", *args]
            if args[0] in ("status", "diff"):
                command.extend(["--ignore-submodules=all", "--"])
                return _capture(command, root, env, args[0] == "diff")
            env.update(GIT_LITERAL_PATHSPECS="1", GIT_NO_REPLACE_OBJECTS="1")
            return _capture(command, root, env, False, errors="strict")
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        raise ValueError("Unknown, unavailable or unsupported project") from None


def get_git_status(project: str) -> dict[str, Any]:
    """List Git porcelain status codes and paths for a registered name."""
    lines = _read(project, "status", "--porcelain=v1", "--no-renames", "-z")
    return {"entries": [{"code": row[:2], "path": row[3:]}
                        for row in lines.split("\0") if row]}


def get_git_diff(project: str, staged: bool = False) -> dict[str, Any]:
    """Return the unstaged patch, or the staged patch when staged is true."""
    options = ["--cached"] if staged else []
    patch = _read(project, "diff", "--no-ext-diff", "--no-textconv", *options)
    return {"staged": staged, "patch": patch[:100000], "truncated": len(patch) > 100000}


def list_project_files(project: str) -> dict[str, Any]:
    """List committed paths at HEAD for a registered project."""
    names = _read(project, "ls-tree", "-r", "--name-only", "-z", "HEAD")
    return {"files": names.split("\0")[:-1]}


def read_project_file(project: str, path: str) -> dict[str, Any]:
    """Read a regular UTF-8 text file at HEAD by literal project-relative path."""
    if (not isinstance(path, str) or re.match(r"^[A-Za-z]:", path)
            or "\\" in path or "\0" in path
            or any(part in ("", ".", "..") for part in path.split("/"))):
        raise ValueError("Invalid project path")
    path.encode("utf-8")
    entry = _read(project, "ls-tree", "-z", "HEAD", "--", path)
    header, _, name = entry.partition("\t")
    match = re.fullmatch(r"100(?:644|755) blob ([0-9a-f]{40}|[0-9a-f]{64})", header)
    if not match or name != path + "\0":
        raise ValueError("Expected a regular file at HEAD")
    content = _read(project, "cat-file", "blob", match.group(1))
    if re.search(r"[\x00-\x08\x0e-\x1f\x7f]", content):
        raise ValueError("Expected a text file")
    return {"path": path, "content": content}


def main():
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("Ruza")
    for tool in (ping, get_computer_info, get_system_status, list_projects,
                 get_git_status, get_git_diff, list_project_files, read_project_file,
                 submit_task, cancel_task, get_task_status, get_task_result):
        server.tool()(tool)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
