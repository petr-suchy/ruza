# Ruza

Ruza is a Python CLI for handing tasks from ChatGPT (Růža) to the
local Codex CLI (Computer) and bringing the results back to ChatGPT.
You approve each run locally. Ruza uses no direct OpenAI API
or editor integration.

[Ruza 0.4.1 release notes, upgrade and rollback](docs/release-0.4.1.md).

Linux users can queue tasks via MCP and approve each run locally. The current
queue uses SQLite and Codex JSONL. It needs no clipboard, `.ai` or ignore rules.
The [0.4.0 notes](docs/release-0.4.0.md) cover the earlier handoff and C++17 trial.

See [MCP setup and persistent tasks](docs/mcp.md) for the optional Ubuntu stdio server.

[Install on Windows or Ubuntu and configure Codex](docs/installation.md).
Running tasks requires Python 3.10+, Git and an authenticated Codex CLI.
Only the clipboard workflow requires a desktop clipboard.

## Clipboard workflow

Open a terminal anywhere inside the Git repository you want Codex to work on.
Run each command separately.

```bash
ruza init
ruza task
ruza computer
ruza result
```

1. **Initialize once.** Ruza creates missing UTF-8 files in `.ai/` at the
   repository root and adds `.ai/` to `.gitignore`. Existing content is preserved.
2. **Import the task.** Ask Růža to write the task, review it and copy it.
   Run `ruza task` to replace `.ai/task.md` and refresh `.ai/context.md`
   with the root, branch, commit, dirty status and timestamp.
3. **Run Computer.** Check the saved task before running `ruza computer`.
   Ruza sends only the task text via stdin to
   `codex exec --output-last-message .ai/result.md -` at the repository root.
   Codex works under its own permissions and writes its final reply to
   `.ai/result.md`. Context is available on disk but isn't appended to the prompt.
4. **Return the report.** After a successful run, review the changes and
   `.ai/result.md`. Run `ruza result` to copy the report, then paste it into
   ChatGPT for Růža to review.

Importing a task leaves the old report in place. Ruza removes it just before
launching Codex. A failed run can leave a partial report. Resolve the
[error](docs/troubleshooting.md) and rerun before exporting.

## Validation

Native Linux verification for 0.4.1 ran 49 tests in 5.046 s with 47 passes,
two Windows-specific skips and no failures or errors. No sandbox workaround
was needed. The [release notes](docs/release-0.4.1.md) record the live Codex
and MCP checks. Real result retrieval after server restart remains pending.

Earlier Ubuntu support checks recorded 24 unit tests passed, 2 Windows-only
tests skipped and 0 failures. Simulated Wayland and X11 integration tests
passed, as did a native Ubuntu Wayland end-to-end run. The workflow built
a C++17 application with CMake and ran it successfully. Native Windows
regression testing remains pending.

From the Ruza checkout, run `PYTHONPATH=src python3 -m unittest discover -s tests -v`
on Ubuntu or `python -m unittest discover -s tests -v` in the installed
Windows virtual environment. The suite uses temporary repositories,
clipboard fixtures and mocked Codex calls.
