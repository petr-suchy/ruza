# Ruza MCP on Ubuntu

The server runs over stdio. The SQLite queue is Linux-only. Windows is
unsupported and unverified. To switch from clipboard use, register each
checkout and submit reviewed instructions explicitly. No historical files
are imported or deleted. See [installation and upgrades](installation.md).
Use a dedicated unprivileged account with read access only to approved, trusted
checkouts. Keep its home private and its registry outside the checkouts.

Install prerequisites with `sudo apt install git python3 python3-venv` on Ubuntu
with Python 3.10 or newer. Copy the reviewed source to the server without
credentials, virtual environments or local configuration. From the source
directory as the account that will run tunnel-client, run

```bash
python3 -m venv "$HOME/ruza-env"
source "$HOME/ruza-env/bin/activate"
python -m pip install '.[mcp]'
python -m unittest discover -s tests -v
ruza register demo /srv/projects/demo
command -v ruza-mcp
```

Replace the example path with an approved checkout root. Registration stores
the resolved directory under its name in `~/.config/ruza/projects.json`.
The legacy `ruza-register NAME DIRECTORY` command remains supported.
To revoke access, remove that JSON entry locally. Changes apply on the next
request. Avoid concurrent registry edits.

Before connecting, confirm that test_stdio passes. In the existing tunnel-client
v0.0.23 stdio configuration set the child command to the absolute path printed
above, with no arguments. Preserve the existing authentication setup outside
Git. Restart the client and check ping, list_projects and get_git_status with
`{"project":"demo"}`. No listening port or separate server daemon is needed.
Disconnect by stopping the client or restoring its previous command.

Tools return objects. ping returns ok, get_computer_info reports host and OS
details, get_system_status reports CPU count and load averages, and list_projects
returns names. get_git_status returns porcelain codes and paths. get_git_diff
returns up to 100,000 patch characters and a truncation flag. Pass staged=true
for index changes. Untracked contents and submodule changes are excluded.

`list_project_files(project)` returns committed paths in `files`.
`read_project_file(project, path)` returns `path` and `content` for a literal
repository-relative regular UTF-8 text file. Both use HEAD and ignore staged
and working-tree changes. Symlinks and submodules are listed but cannot be
read. Oversized listings and files fail at the Git output limit.

## Access and limitations

Only register projects whose filenames, committed contents and tracked changes may be disclosed
to the client. Patches can contain secrets. There is no redaction. The server
accepts project names only and exposes no registration or execution tool.
It uses a temporary Git directory to bypass local config and hooks. This can
change results for custom filters, excludes and other repository settings.
Use ordinary SHA-1 checkouts with a .git directory. Linked worktrees, shared
object stores and symlinked Git metadata are unsupported.

These checks assume trusted local writers. They cannot prevent concurrent
filesystem substitution or malicious mounts. Use OS isolation for hostile
workspaces. Metadata scans can consume significant resources
on large repositories. The ten-second Git timeout excludes metadata checks.

Git stdout is limited to 400,000 bytes plus one overflow byte. Oversized
status requests fail instead of returning incomplete entries. Diff responses
retain the 100,000 character limit. Empty results use projects=[], entries=[]
or patch="" with truncated=false. For inspection alone, use read-only filesystem permissions
on the entire checkout including Git metadata.

## Release 0.3.0

This release adds the optional MCP dependency, six read-only tools, the
ruza-mcp stdio entry point and local registration via ruza-register.

Petr installed the MCP dependencies in the ThinkPad virtual environment and
ran `python -m unittest discover -s tests -v`. He reported 33 tests in 1.368 s,
31 passed including test_stdio, zero failures and two Windows-specific skips.
This external verification resolves the earlier installation and integration
testing blockers.

## Persistent Linux tasks in 0.5.1

The experimental Ubuntu server hosts the current MCP service. The ThinkPad
is the primary development machine. Each has independent storage. For this
workflow run MCP and the Linux CLI under the same account on one host with
the same HOME. For ThinkPad work, start a local stdio server there. No worker
polls the Ubuntu server. There is no remote shell, shared network database
or synchronization. The worker needs write access to the selected checkout.

SQLite creates ~/.config/ruza/tasks.sqlite3 beside the registry. Keep this
directory private and outside every checkout. Never commit it, its journals,
credentials or local settings. The tasks table stores task_id (UUID hex key),
execution_id (UUID hex assigned at claim), project, root (registered path), task (instructions), created_at, started_at,
completed_at (UTC ISO timestamps), status, result, exit_code (integer) and
error. Unavailable fields are null. Reports and instructions persist in plain
text without automatic pruning. Revoking or changing a registration hides
its tasks from MCP but does not erase them.

1. Register demo as above and connect the stdio client. Call
   submit_task with `{"project":"demo","task":"Review README links and summarize broken links."}`.
   It returns `{"task_id":"..."}` and leaves the task pending. Each submission
   creates a fresh ID. Instructions must be nonblank and at most 65536 UTF-8 bytes.
2. Run `ruza pending`. Set `id=...` to the full returned ID. Run
   `ruza show "$id"` and review the project and instructions as untrusted input.
   Verify the registered path.
3. Run `ruza run "$id"` and confirm with y or yes only after review.
   Both show and run can omit the ID to select pending work locally.
   See [interactive and scripted approval](../README.md#explicit-ids-and-scripts).
   The worker runs
   `codex exec --ephemeral --json -` at the registered root with shell disabled.
   It sends SQLite instructions over UTF-8 stdin followed by a request to return
   the complete report in the final assistant response. Codex can change files
   and run tools under its own permissions. The worker stores the response
   directly in SQLite. Reports may contain secrets and are visible immediately
   to connected clients with the ID. Use trusted clients and restricted accounts.
4. Call get_task_status with `{"task_id":"..."}` for task_id, execution_id, project, status,
   timestamps, exit_code and error. Call get_task_result with the same argument
   for those fields plus result. Neither returns instructions or root.

Use `ruza cancel TASK_ID` or MCP `cancel_task` with `{"task_id":"..."}` while pending.
Cancellation retains the record and returns task_id, status (`canceled`) and
completed_at through MCP. If a claim wins first, cancellation fails and the
process continues. Existing SQLite status constraints require manual upgrade
if they exclude `canceled`.

An atomic claim changes pending to running. A unique partial index permits
one running task per checkout, including aliases. Linux directory locks also
prevent concurrent execution and recovery. Zero exit with a valid
report means completed. Positive exit or missing, blank or oversized output means failed.
Malformed UTF-8 or JSONL also fails the run. Setup
problems after claiming, signal termination of Codex or a caught interrupt
mean blocked. Before claiming, an inaccessible directory leaves work pending.
After a crash a running record can remain. Confirm the worker and any child
processes have stopped, then run `ruza interrupt "$id"` to mark it blocked.
Terminal states cannot be restarted. Review changes before submitting a new
task.

Task storage and execution require Linux and a trusted local filesystem with
Unix modes and flock. HOME and ~/.config must be owned by the account, real
directories and free of group or other write access. Ruza checks these parents
without changing their permissions. It enforces 0700 on ~/.config/ruza and
0600 on the database and existing journal, WAL and SHM files. SQLite derives
new sidecar modes from the database. Foreign ownership, links and unsafe file
types block access. Permission repairs cannot revoke previous access or open
handles. Stop older workers before upgrading.

Codex inherits the project lock. Recovery requires that lock and the matching
running record. Treat interrupt as a local attestation that all work stopped.
Launchers can close inherited descriptors and detached descendants may outlive
them. If uncertain, leave the record running until you can verify shutdown.
Never remove the database to clear a lock.

## Transport and verification

The queue creates no task or result files and needs no Git ignore changes.
Keep historical reports private. Existing `.ai` directories are left alone.

A live Codex CLI 0.180.0 run confirmed an `item.completed` event with
`item.type=agent_message` and `item.text=RUZA_OK`, followed by `turn.completed`.
The [0.4.1 verification record](release-0.4.1.md) covers the real queue run.
Retrieval of that result after a server restart remains outstanding.

* Expect one turn, newline-terminated UTF-8 JSON objects and a final
  `turn.completed`. The last `item.completed` with `item.type=agent_message`
  supplies `item.text` (nonblank, up to 262144 UTF-8 bytes). Ignore other
  item kinds and unrelated event types. There is no plain text fallback.
  Without a phase field the last message could be progress text.
* `error`, `turn.failed`, malformed input or incomplete output prevents success.
  A previous complete message can survive as partial diagnostics. Check status
  before trusting any result. Only exit zero with valid output succeeds.
* Limit lines to 2 MiB and combined stdout and stderr to 64 MiB per attempt.
  Excess total output kills the direct child and fails the run. The local
  terminal shows only an escaped 4096-byte stderr tail on failure. SQLite
  receives a short error and exit code when available. No raw stream is saved.
  There is no wall-clock timeout. Descendants holding pipes can delay EOF.
  Ephemeral mode disables Codex session files. It cannot prevent independent
  logging, tool writes or disclosure to the model provider.

For native Linux verification run `PYTHONPATH=src python -m unittest discover -s tests -v`
with the MCP extra available. Both protocol tests should run. They use actual
stdio and a simulated Codex worker. In a disposable registered test project
with no .ai or ignore file, inspect `codex --version`, `codex exec --help` and
run `printf '%s\n' 'Reply only RUZA_OK without tools' | codex exec --ephemeral --json -`.
Verify the message shape above and turn completion. Then use the local
development server and CLI with the same HOME and PYTHONPATH. Submit that
prompt, review and approve as above, check completed status, exit 0 and
RUZA_OK via get_task_result after server restart. Verify a second run is
rejected and `git status --short`, `test ! -e .ai` and `test ! -e .gitignore`
show no handoff artifacts.
