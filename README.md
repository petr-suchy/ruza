# Ruza

Ruza 0.2 is a small Windows Python CLI for a local, file-based handoff
between ChatGPT ("Růža") and a coding agent ("Computer"). You manually copy
tasks from ChatGPT, run them through the locally installed OpenAI Codex CLI,
and paste results back. Ruza uses Codex's non-interactive CLI, with no direct
OpenAI API or VS Code extension integration.

Requires Python 3.10+, Git, and Windows PowerShell (`powershell.exe`) on PATH.
There are no runtime Python dependencies.
`ruza computer` also requires an installed, authenticated Codex CLI available
as `codex` on PATH. Ruza does not install or sign in to Codex for you.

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
codex --version
codex login
Set-Clipboard -Value 'Do not modify files. Reply with exactly: Růža: příliš žluťoučký kůň'
ruza task
Get-Content .ai\task.md -Encoding UTF8
Get-Content .ai\context.md -Encoding UTF8
ruza computer
if ($LASTEXITCODE -ne 0) { throw 'ruza computer failed; review its output before continuing.' }
Get-Content .ai\result.md -Encoding UTF8
ruza result
Get-Clipboard -Raw
```

This makes a real Codex request using your configured account and model.
Skip `codex login` if already authenticated. Review the saved final response
before explicitly running `ruza result` to copy it to the clipboard.

## Workflow

1. Run `ruza init` once inside a Git repository. It creates empty
   `.ai/task.md`, `.ai/result.md`, and `.ai/context.md`, preserving any
   existing contents, and adds `.ai/` to `.gitignore` without duplicates.
2. Copy a task from Růža, then run `ruza task`. It overwrites `task.md`
   and refreshes `context.md` with the repository root, branch, commit,
   dirty status (including untracked files), and local timestamp with UTC offset.
3. Run `ruza computer`. It reads `.ai/task.md` as UTF-8, runs Codex from the
   repository root, and saves its final response to `.ai/result.md`.
4. Review `.ai/result.md`, then run `ruza result` and paste into ChatGPT.

```powershell
ruza task
ruza computer
ruza result
```

`ruza computer` resolves `codex` on PATH and invokes the equivalent of:

```text
codex exec --output-last-message .ai/result.md -
```

Python passes the task as UTF-8 bytes through stdin, using `subprocess.run`
with `shell=False` and the repository root as `cwd`. Codex's stdout and
stderr remain visible. On Windows, npm's `codex.cmd` launcher runs through
`cmd.exe /d /s /v:off /c`, still with `shell=False`; native executables run
directly. Only the task text is supplied; `.ai/context.md` is
not appended automatically. Codex's own configuration controls authentication,
model, and sandbox permissions; Ruza adds no permission overrides. Configure
Codex separately if your tasks require repository writes.

After validating the task and locating Codex, Ruza removes the previous result
before launching. A nonzero Codex exit, missing result, empty result, or invalid
UTF-8 result is an error. A failed run can leave a partial result: review the
error and rerun before copying it. Ruza never copies a result automatically.

Commands work from repository subdirectories and use the Git repository root.
New repositories show `(no commits yet)`; detached HEAD is explicitly labeled.
Ignored files do not affect dirty status. Task import preserves the previous
result; `ruza computer` replaces it with the current report before export.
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
The computer-command tests mock Codex's subprocess and make no Codex requests;
they cover UTF-8 stdin, repository-root execution, stale-result removal,
executable discovery, launch/exit failures, and output validation.
