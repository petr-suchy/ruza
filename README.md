# Ruza 0.5.0

Ruza connects ChatGPT to local Codex through a **Linux-only SQLite queue**.
The MCP server exposes registered projects, Git inspection and task submission.
Only a local operator can authorize execution. Windows is unsupported and unverified.

[Installation](docs/installation.md) · [MCP setup and security](docs/mcp.md) ·
[Troubleshooting](docs/troubleshooting.md) · [0.5.0 release notes](docs/release-0.5.0.md)

## Review and run a task

Use the same host, account and HOME for the MCP server and CLI. Submit
instructions through MCP with `submit_task`. Use the full returned ID.

```bash
ruza pending
id=REPLACE_WITH_TASK_ID
ruza show "$id"
```

Check the instructions and registered checkout. Run `ruza run "$id"` only
if you approve. Codex receives the task over stdin and can modify the checkout.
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
