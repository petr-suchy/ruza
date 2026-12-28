# Ruza 0.5.1

Ruza connects ChatGPT to local Codex through a **Linux-only SQLite queue**.
The MCP server exposes registered projects, Git inspection and task submission.
Only a local operator can authorize execution. Windows is unsupported and unverified.

[Installation](docs/installation.md) · [MCP setup and security](docs/mcp.md) ·
[Troubleshooting](docs/troubleshooting.md) · [0.5.1 release notes](docs/release-0.5.1.md)

## Review and run a task

Use the same host, account and HOME for the MCP server and CLI. Register each
trusted checkout with `ruza register NAME DIRECTORY`, for example
`ruza register demo /srv/projects/demo`. Submit
instructions through MCP with `submit_task`. Use `ruza show` to review or
`ruza run` to review and authorize. Each command selects independently.
With no available pending tasks the command prints a message and exits
successfully. One task is selected automatically. For several, enter the
number beside the project and preview, or press Enter or q to cancel.

Check the full ID, project, checkout path and instructions. Control characters
are escaped for display. Only y or yes (case insensitive) authorizes a run.
Enter defaults to no. Invalid selections, cancellation, EOF and Ctrl-C at
either prompt stop without claiming work. Selection and confirmation require
both terminal input and terminal output.

### Explicit IDs and scripts

```bash
ruza pending
id=REPLACE_WITH_FULL_TASK_ID
ruza show "$id"
ruza run "$id"    # still asks for confirmation
```

For a script running a specific task you already reviewed and authorized,
use `ruza run "$id" --yes`. This replaces the old unprompted invocation.
Only run accepts `--yes` and it requires an explicit full ID. Piped answers
cannot approve a task. Protect stdout logs because even scripted runs print
the complete review. Explicit show also works for historical tasks.

Codex receives the task over stdin and can modify the checkout.
Ruza reads JSONL and stores the final response in `~/.config/ruza/tasks.sqlite3`.
Check `get_task_status` and `get_task_result` through MCP and review the Git diff.
Reports may contain secrets. Use `ruza interrupt "$id"` only for a stale running
record after confirming all processes stopped.

## Moving from the clipboard

The init, task, computer and result commands have been removed. Retire scripts
that invoke them. Register the checkout and manually submit any still-needed
instructions after review. Ruza leaves existing `.ai` directories, reports
and ignore rules alone. There is no automatic import or cleanup. Existing
0.4.1 queues continue in place. See the [upgrade instructions](docs/installation.md).

Historical releases include [0.4.1](docs/release-0.4.1.md) and
[0.4.0](docs/release-0.4.0.md).
