# Ruza 0.5.0 release candidate

## Breaking changes

Ruza now uses the Linux SQLite queue exclusively. Windows is unsupported and
unverified. The init, task, computer and result commands, clipboard backends,
file templates and file-based Codex launcher have been removed. No desktop
utilities are required.

The MCP registry and Git inspection remain available. Submit through MCP,
review locally with `ruza pending` and `ruza show TASK_ID`, then authorize
with `ruza run TASK_ID`. Codex returns JSONL over stdout. SQLite holds the
report. Project locks and manual recovery with `ruza interrupt TASK_ID`
remain in effect. See [MCP usage and security](mcp.md).

## Upgrade and rollback

Follow the [installation guide](installation.md). Preserve the registry,
database, journals and historical files. The 0.4.1 queue format is unchanged.
Older tables missing execution_id now require manual review before use.
No clipboard content or historical `.ai` files are imported or removed.
Resubmit unfinished instructions manually after review.

For rollback to 0.4.1, finish active runs, stop the server and switch both
CLI and server back to the prior environment under the same account.
Verify registration and task status before approving further work.

## Verification

On Linux with Python 3.14.4, 26 local tests passed using
`PYTHONPATH=src:tests python3 -m unittest test_cli test_tasks test_mcp.ProjectTests -v`.
A temporary queue created with 0.4.1 retained its completed report and
execution ID when read by 0.5.0. CLI help and whitespace checks passed.

Pending checks include installation in a fresh environment, both MCP stdio
protocol tests and a live Codex run with result retrieval after server restart.
Follow the [native Linux verification steps](mcp.md#transport-and-verification).
Earlier [0.4.1 results](release-0.4.1.md) are historical.
