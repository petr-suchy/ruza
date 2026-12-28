# Troubleshooting Ruza 0.5.1

## Unknown command or missing task

The Linux-only queue replaces the clipboard commands. Windows is unsupported
and unverified. Check `ruza --help` for pending, show, run, interrupt and cancel.
Existing `.ai` files stay private on disk and are never imported automatically.
Follow [installation](installation.md) to submit reviewed work through MCP.

Check that the server and CLI share the same Linux host, HOME, account and
registry. Compare the project name and resolved checkout path. Use the full
task ID. Only pending work appears in `ruza pending`. For storage errors,
check [ownership and filesystem requirements](mcp.md). If the schema lacks
execution_id, stop and arrange a reviewed upgrade. Preserve the database.

## Selection or confirmation stopped

Use an interactive terminal for both stdin and stdout. Run `ruza pending`
again if the queue changed. Menu numbers apply only to that prompt and
only registered pending tasks are selectable. A full ID still requires
confirmation. For previously approved scripted work, use `ruza run TASK_ID --yes`.
Protect logs containing the full review. Never automatically retry a run.

## Busy project or interrupted run

Check for active workers and descendants. Only after all have stopped, use
`ruza interrupt TASK_ID` for a stale running record. It does not kill processes.
Never delete a database or journal to unlock a project.

## Failed or blocked run

Check `command -v codex`, `codex login status`, checkout access and sandbox
policy under the worker account. Review the local stderr tail and MCP status.
The worker expects newline-delimited JSON from `codex exec --ephemeral --json -`.
A partial response or zero exit alone cannot establish success. Review the
checkout for changes before submitting a fresh task.

## Ubuntu 24.04 sandbox initialization fails

Codex may start but fail to run even simple commands with
`Operation not permitted` or `bwrap: No permissions to create new namespace`.
Ubuntu's AppArmor restrictions on unprivileged user namespaces can block
Bubblewrap before the command runs.

### Diagnose on the host

Run these in a normal Ubuntu desktop terminal outside Codex. An enclosing
sandbox or container can independently prevent nested namespaces.

```bash
command -v bwrap
unshare --user --map-root-user id
sysctl kernel.apparmor_restrict_unprivileged_userns
sudo dmesg | grep -Ei 'apparmor.*(userns|namespace|bwrap|unshare)' | tail -30
```

A value of `1` means the global restriction is enabled. Look for
`apparmor="DENIED"` with `userns_create` or a capability denial for
`bwrap`. A failed `unshare` alone doesn't identify the cause and may
persist after Bubblewrap works.

Ask the host administrator to review confirmed denials before retrying.
Keep sandbox protections enabled.
