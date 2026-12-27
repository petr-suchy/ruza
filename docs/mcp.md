# Ruza MCP on Ubuntu

The optional server runs over stdio. The existing clipboard CLI remains available.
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
ruza-register demo /srv/projects/demo
command -v ruza-mcp
```

Replace the example path with an approved checkout root. Registration stores
the resolved directory under its name in `~/.config/ruza/projects.json`.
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

## Access and limitations

Only register projects whose filenames and tracked changes may be disclosed
to the client. Patches can contain secrets. There is no redaction. The server
accepts project names only and exposes no registration, shell or task tool.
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
or patch="" with truncated=false. Run with read-only filesystem permissions
on the entire checkout including Git metadata.

## Release 0.3.0

This release adds the optional MCP dependency, six read-only tools, the
ruza-mcp stdio entry point and local registration via ruza-register.

Petr installed the MCP dependencies in the ThinkPad virtual environment and
ran `python -m unittest discover -s tests -v`. He reported 33 tests in 1.368 s,
31 passed including test_stdio, zero failures and two Windows-specific skips.
This external verification resolves the earlier installation and integration
testing blockers.
