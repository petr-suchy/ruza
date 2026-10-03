# Ruza

Ruza 0.1 is a small Windows Python CLI for a local, file-based handoff
between ChatGPT ("Růža") and a coding agent ("Computer"). You manually copy
tasks from ChatGPT and paste results back. There is no direct ChatGPT,
Codex API, or VS Code extension integration.

Requires Python 3.10+, Git, and Windows PowerShell (`powershell.exe`) on PATH.
There are no runtime Python dependencies.

## Install locally (PowerShell)

```powershell
cd C:\ruza
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

Activate the environment to use the `ruza` command:

```powershell
.\.venv\Scripts\Activate.ps1
ruza --help
```

If your execution policy prevents activation, run the installed executable
directly, for example `.\.venv\Scripts\ruza.exe init`. No policy change is needed.

## First manual test

Run these from `C:\ruza` with the virtual environment activated:

```powershell
ruza init
Set-Clipboard -Value 'Create a hello-world Python script.'
ruza task
Get-Content .ai\task.md -Encoding UTF8
Get-Content .ai\context.md -Encoding UTF8
'Done: created the hello-world script.' | Set-Content -Encoding utf8 .ai\result.md
ruza result
Get-Clipboard -Raw
```

This exercises the handoff; the example result is manually supplied, so no
coding agent runs or creates a script during this test.

## Workflow

1. Run `ruza init` once inside a Git repository. It creates empty
   `.ai/task.md`, `.ai/result.md`, and `.ai/context.md`, preserving any
   existing contents, and adds `.ai/` to `.gitignore` without duplicates.
2. Copy a task from Růža, then run `ruza task`. It overwrites `task.md`
   and refreshes `context.md` with the repository root, branch, commit,
   dirty status (including untracked files), and local timestamp with UTC offset.
3. Ask Computer to read `.ai/task.md` and `.ai/context.md`, do the work,
   and write a UTF-8 report into `.ai/result.md`.
4. Run `ruza result`, then paste the clipboard into ChatGPT.

Commands work from repository subdirectories and use the Git repository root.
New repositories show `(no commits yet)`; detached HEAD is explicitly labeled.
Ignored files do not affect dirty status. Task import preserves the previous
result; Computer should replace it with the current report before export.
Missing initialization, empty task text, missing/empty results, Git failures,
and clipboard failures produce useful errors and a nonzero exit status.

Files use UTF-8. Windows PowerShell 5.1 defaults to the Windows ANSI code page
when reading files without a byte-order mark. `type` is an alias for
`Get-Content`, so it can display `Růža` as `RĹŻĹľa` even when the file bytes
are correct. Use `Get-Content .ai\task.md -Encoding UTF8` to read it correctly,
or open the file as UTF-8 in VS Code.

## Tests

After installation:

```powershell
python -m unittest discover -s tests -v
```

Tests use temporary Git repositories and clipboard fixtures, leaving your
clipboard untouched. They cover initialization, root discovery, task import,
Git context, result export, and common errors. Czech Unicode regression tests
check exact UTF-8 file bytes; on Windows they also exercise the real PowerShell
output transport with a substituted clipboard data source.
