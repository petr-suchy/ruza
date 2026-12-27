"""Local administration of the project allowlist."""

import argparse
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile


def registry_path():
    return Path.home() / ".config" / "ruza" / "projects.json"


def projects():
    try:
        data = json.loads(registry_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Invalid registry")
    return data


def register(name, directory):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("Use letters, digits, underscores or hyphens")
    root = Path(directory).resolve(strict=True)
    if registry_path().parent.resolve().is_relative_to(root):
        raise ValueError("Project contains Ruza configuration")
    if not root.is_dir():
        raise ValueError("Expected a directory")
    data = projects()
    if name in data and data[name] != str(root):
        raise ValueError("Name already registered")
    data[name] = str(root)
    path = registry_path()
    path.parent.parent.mkdir(mode=0o700, exist_ok=True)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp, indent=2)
    Path(tmp.name).replace(path)


def main():
    parser = argparse.ArgumentParser(description="Register a local Ruza project")
    parser.add_argument("name")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        register(args.name, args.directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
