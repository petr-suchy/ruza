# Ruza 0.4.0

## Release notes

The six inspection tools remain available. Three new MCP tools submit tasks
and retrieve status and reports. A private Linux SQLite queue survives restarts.
Local operators review and launch each task. Atomic claims, checkout locks,
execution IDs and isolated attempt directories protect against duplicate runs
and stale results. Registry checks keep task storage outside registered projects.
The clipboard commands remain available.

Petr ran `python -m unittest discover -s tests -v` on his ThinkPad outside
the sandbox. Of 45 tests, 43 passed, zero failed and two Windows-specific
tests skipped in 4.051 seconds. No workaround was required. This closes the
native Linux verification blocker. Tests use substitutes for Codex.

## Ubuntu Server upgrade after publication

Use the existing tunnel-client account and HOME. The following Bash procedure
assumes the documented 0.3.0 installation. Record the current absolute stdio
command first. Preserve authentication and registry entries. On the ThinkPad
from the published checkout, supply the existing SSH destination when prompted.

```bash
read -rp 'Ubuntu account@host: ' server
git archive --format=tar.gz -o "$HOME/ruza-v0.4.0.tar.gz" v0.4.0
sha256sum "$HOME/ruza-v0.4.0.tar.gz"
scp "$HOME/ruza-v0.4.0.tar.gz" "$server:ruza-v0.4.0.tar.gz"
ssh "$server"
```

On Ubuntu compare the digest before extracting. Stop the existing tunnel-client
and wait for workers to exit. Use its existing supervisor or Ctrl-C for a
foreground client. The service name and startup command are site-specific.
Run each step only after the previous one succeeds.

```bash
cd "$HOME"
sha256sum ruza-v0.4.0.tar.gz
umask 077
cp -a .config/ruza "ruza-backup-$(date +%Y%m%d-%H%M%S)"
mkdir ruza-0.4.0
tar -xzf ruza-v0.4.0.tar.gz -C ruza-0.4.0
cd ruza-0.4.0
python3 -m venv "$HOME/ruza-env-0.4.0"
source "$HOME/ruza-env-0.4.0/bin/activate"
python -m pip install '.[mcp]'
python -m pip check
python -c 'from importlib.metadata import version; assert version("ruza") == "0.4.0"'
python -m unittest discover -s tests -v
ruza pending
command -v ruza-mcp
```

If no registry exists yet, skip the backup of the absent directory.
Confirm stdio tests passed. Set the tunnel-client child command to the
printed absolute path with no arguments. Restart via the same supervisor.
Refresh the client's tools, call ping and list_projects with `{}`, then
get_git_status with a registered project. Verify all nine tools appear.
To roll back, stop the client and workers, restore the previous child command
and restart. Leave the queue intact. Version 0.3.0 cannot service queued tasks.

## Disposable C++17 trial and manual execution

Use the same Linux account, active environment and host as MCP. For a later
live trial ensure Codex is authenticated and on PATH. Install the compiler
with `sudo apt install g++` if needed. Create a fresh checkout.

```bash
mkdir -p "$HOME/ruza-trials"
repo=$(mktemp -d "$HOME/ruza-trials/hello-XXXXXXXX")
cd "$repo"
git init -q --object-format=sha1
printf '.ai/\n/hello\n' > .gitignore
git add .gitignore
git -c user.name=Trial -c user.email=trial@example.invalid commit -m 'Initialize trial'
git check-ignore -v .ai/example/result.md
ruza-register "$(basename "$repo")" "$repo"
basename "$repo"
```

In MCP call list_projects with `{}`. Replace PROJECT with the printed name.
Call submit_task with this JSON.

```json
{"project":"PROJECT","task":"Create only main.cpp, a C++17 program that prints Hello, World! followed by a newline. Summarize the change. Do not commit."}
```

Copy the full task_id from the response. In the same shell run

```bash
ruza pending
read -rp 'Full task_id: ' id
ruza show "$id"
git status --short
```

Check the project, registry path and full instructions. Stop here until live
execution is explicitly approved. The following command launches real Codex.

```bash
ruza run "$id"
```

Ruza invokes `codex exec --output-last-message .ai/<execution_id>/result.md -`
from the checkout with task.md content on stdin. MCP get_task_status and
get_task_result both take `{"task_id":"ID"}` with ID replaced by the full
task_id. Check for completed, exit code 0 and a nonempty result. Review
untracked files locally before compiling.

```bash
git status --short
cat main.cpp
set -o pipefail
g++ -std=c++17 -Wall -Wextra -pedantic-errors main.cpp -o hello &&
  ./hello | diff -u <(printf 'Hello, World!\n') -
```

A successful comparison prints nothing. For a stale running task only,
verify all processes stopped before `ruza interrupt "$id"`. This marks it
blocked without killing processes. Failed, blocked and completed tasks require
fresh submissions for another run. Remove only the trial entry from
~/.config/ruza/projects.json after testing, then discard the reviewed temporary
directory. Stored reports persist. See [storage and recovery](mcp.md).

The separate clipboard sequence inside a checkout is `ruza init`, `ruza task`,
`ruza computer` (live execution), then `ruza result`. It takes no task IDs.
