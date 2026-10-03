"""Command line interface and the small file-based handoff protocol."""

import argparse
import base64
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys


class RuzaError(Exception):
    """An actionable failure suitable for display in the terminal."""


def git(*args: str, cwd: Path | None = None) -> str:
    try:
        result = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True,
            text=True, encoding="utf-8", errors="replace", check=True,
        )
    except FileNotFoundError as exc:
        raise RuzaError("Git was not found. Install Git and add it to PATH.") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or "Git command failed."
        raise RuzaError(detail) from exc
    return result.stdout.strip()


def repository_root() -> Path:
    try:
        return Path(git("rev-parse", "--show-toplevel"))
    except RuzaError as exc:
        if "not a git repository" in str(exc).lower():
            raise RuzaError("Run ruza inside a Git repository (or create one with git init).") from exc
        raise


def clipboard(*, text: str | None = None) -> str:
    if os.name != "nt":
        raise RuzaError("Clipboard commands currently require Windows and PowerShell.")
    script = "$ErrorActionPreference = 'Stop'; "
    script += "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false); "
    if text is None:
        script += "[Console]::Write([string](Get-Clipboard -Raw))"
    else:
        script += "[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false); "
        script += "$value = [Console]::In.ReadToEnd(); Set-Clipboard -Value $value"
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            input=text, capture_output=True, text=True, encoding="utf-8", check=True,
        )
    except FileNotFoundError as exc:
        raise RuzaError("Windows PowerShell was not found. Ensure powershell.exe is on PATH.") from exc
    except subprocess.CalledProcessError as exc:
        raise RuzaError("Could not access the Windows clipboard. Try again when it is available.") from exc
    return result.stdout


def init(root: Path) -> None:
    directory = root / ".ai"
    directory.mkdir(exist_ok=True)
    for name in ("task.md", "result.md", "context.md"):
        (directory / name).touch(exist_ok=True)
    ignore = root / ".gitignore"
    existing = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if not any(line.strip() in (".ai/", "/.ai/") for line in existing.splitlines()):
        with ignore.open("a", encoding="utf-8", newline="") as handle:
            handle.write(("\n" if existing and not existing.endswith("\n") else "") + ".ai/\n")
    print("Initialized .ai/task.md, .ai/result.md, and .ai/context.md.")


def context(root: Path) -> str:
    try:
        branch = git("symbolic-ref", "--short", "HEAD", cwd=root)
    except RuzaError:
        branch = "HEAD (detached)"
    try:
        commit = git("rev-parse", "--verify", "HEAD", cwd=root)
    except RuzaError:
        if branch == "HEAD (detached)":
            raise
        commit = "(no commits yet)"
    dirty = bool(git("status", "--porcelain", "--untracked-files=normal", cwd=root))
    return (
        "# Repository context\n\n"
        f"- Repository root: {root}\n"
        f"- Current branch: {branch}\n"
        f"- Current commit: {commit}\n"
        f"- Working tree dirty: {'yes' if dirty else 'no'}\n"
        f"- Timestamp: {datetime.now().astimezone().isoformat(timespec='seconds')}\n"
    )


def task(root: Path) -> None:
    if not (root / ".ai").is_dir():
        raise RuzaError("The .ai directory does not exist. Run ruza init first.")
    text = clipboard()
    if not text.strip():
        raise RuzaError("The clipboard is empty. Copy a task first.")
    metadata = context(root)
    (root / ".ai" / "task.md").write_text(text, encoding="utf-8", newline="")
    (root / ".ai" / "context.md").write_text(metadata, encoding="utf-8", newline="")
    print("Saved clipboard to .ai/task.md and refreshed .ai/context.md.")


def result(root: Path) -> None:
    path = root / ".ai" / "result.md"
    if not path.is_file():
        raise RuzaError(".ai/result.md does not exist. Run ruza init and have Computer write a result.")
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise RuzaError(".ai/result.md is empty. Have Computer write a result first.")
    clipboard(text=text)
    print("Copied .ai/result.md to the clipboard.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local file-based handoff between Růža and Computer.")
    parser.add_argument("command", choices=("init", "task", "result"))
    args = parser.parse_args(argv)
    try:
        root = repository_root()
        {"init": init, "task": task, "result": result}[args.command](root)
    except (RuzaError, OSError, UnicodeError) as exc:
        print(f"ruza: {exc}", file=sys.stderr)
        return 1
    return 0
