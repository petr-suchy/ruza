# Ruza 0.4.1

## Linux queue

After local approval with `ruza run`, the worker sends the task and final
response instructions to `codex exec --ephemeral --json -` over stdin. It
reads JSONL from stdout and saves the report directly in SQLite. This removes
the execution-specific output path that could fail if replaced during a run.
Queue handoff needs no `ruza init`, clipboard, `.ai` or `.gitignore` changes.
Existing handoff files remain in place. Codex can still edit the checkout.

The [legacy clipboard commands](../README.md#clipboard-workflow) remain
supported on Windows and Linux, including `.ai/result.md` and
`--output-last-message`. Clipboard-only users need no MCP extra.

## Verified on native Linux

* The regression suite ran 49 tests in 5.046 s. 47 passed, two Windows-specific
  tests skipped, and there were no failures or errors. No sandbox workaround
  was needed.
* Live Codex CLI 0.180.0 JSONL included `item.completed` with
  `item.type=agent_message` and `item.text=RUZA_OK`, followed by `turn.completed`.
* Real database-only task `3d0d13c8ddfa44e08395267ce8df2642` completed
  with exit code 0 in 5.172 s. The existing 0.4.0 MCP server interoperated
  with the development worker and returned `RUZA_OK` via MCP. Git status
  was clean. The user verified that neither `.ai` nor `.gitignore` was created.

**Still open** — Retrieve that real result after restarting the MCP server.
Automated restart coverage uses a simulated Codex child. Native Windows
regression testing also remains pending.

## Upgrade from 0.4.0 on Linux

1. Finish active runs, pause submissions and stop the stdio client and server.
   Record the previous worker and server paths. Keep the 0.4.0 environment
   and a private backup of the entire idle `~/.config/ruza` directory,
   including the registry, database and any SQLite sidecars.
2. From reviewed 0.4.1 source, use a separate environment under the same
   account and HOME. The queue schema and registration format are unchanged.

   ```bash
   python3 -m venv "$HOME/ruza-env-0.4.1"
   source "$HOME/ruza-env-0.4.1/bin/activate"
   python -m pip install '.[mcp]'
   python -c 'from importlib.metadata import version; assert version("ruza") == "0.4.1"'
   python -m unittest discover -s tests -v
   command -v ruza ruza-mcp
   codex --version
   codex exec --help
   ruza pending
   ```

3. Confirm both protocol tests pass and Codex supports ephemeral JSONL and
   stdin. Use the new `ruza` for local approval. Set the stdio client command
   to the new absolute `ruza-mcp` path and restart the client. Verify
   `ping` and `list_projects`. On the original host with the same registration,
   call `get_task_result` with the ID above and check for `completed`, exit
   code 0 and `RUZA_OK`. This check requires no new execution.

## Rollback

Drain runs and stop the client and server again. Restore the previous
worker environment and stdio command, retain the current database and
registry, then restart and check projects, pending tasks and a known result.
Restoring an older backup can discard newer tasks. The 0.4.0 worker resumes
file handoff under `.ai/<execution_id>/`. Review pending tasks for compatibility
before approval. Switching versions does not undo checkout edits.

## Limits and caveats

Tasks allow 65,536 UTF-8 bytes. Each agent message is limited to 262,144
UTF-8 bytes, each JSONL line to 2 MiB and combined stdout and stderr to
64 MiB. Success requires exit zero, a complete newline-terminated stream,
`turn.completed` and a nonblank last completed agent message. That message
could be progress text. Malformed or incomplete streams and reported errors
fail the run. Failed runs can retain partial text, so check status first.

Only the last 4,096 stderr bytes are available locally on failure. There is
no timeout. Output overflow kills the direct child and descendants may
survive or hold pipes open. Tasks and results persist in plaintext without
automatic pruning. Ephemeral mode does not prevent independent logging.
See [MCP operations](mcp.md) for permissions, locks and crash recovery.
