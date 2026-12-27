# Ruza 0.5.1

This Linux CLI update builds on [0.5.0](release-0.5.0.md). The SQLite
schema, MCP interface, execution IDs, project locks and recovery procedure
are unchanged. Existing 0.5.0 queues need no migration.

* `ruza show` and `ruza run` accept an optional full ID. Without one they
  report an empty queue, select a single available pending task, or offer
  numbered project previews. Each number refers to the original full ID.
* Review includes the ID, status, project, path and complete instructions.
  Terminal controls are escaped. No project lock is held during input.
  Run checks pending state and registration again before the atomic claim.
* **Script compatibility** — `ruza run TASK_ID` now prompts with a default
  of no. Use `ruza run TASK_ID --yes` only for an explicitly authorized
  ID. Keep review output private. No other command accepts this flag.
  Explicit show retains historical lookup. Interrupt still requires an ID.
* No available work exits 0. Missing terminal input or output when a prompt
  is needed, invalid selection, cancellation, EOF, Ctrl-C during input and
  declined approval exit 1 without execution. Invalid command syntax exits 2.
  There are no automatic retries.

See the [operator guide](../README.md) and [native verification steps](mcp.md#transport-and-verification).
