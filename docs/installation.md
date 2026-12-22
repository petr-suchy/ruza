# Install Ruza

Start in a checkout of Ruza containing `pyproject.toml`. Both procedures
install an editable copy, so keep the checkout in place.

## Windows PowerShell

Install Python 3.10 or later and Git for Windows on PATH. Ruza uses Windows
PowerShell (`powershell.exe`) for clipboard access.

```powershell
python --version
git --version
Get-Command powershell.exe
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\Activate.ps1
ruza --help
```

Activate the environment again in new terminals. If activation is blocked,
use the full path to the executable, for example
`C:\ruza\.venv\Scripts\ruza.exe init` from your target repository.

## Ubuntu desktop

These instructions target Ubuntu 24.04. Install Git, Python 3.10+ and pipx.
Run the pipx commands as your desktop user.

```bash
sudo apt update
sudo apt install git python3 python3-venv pipx
python3 --version
git --version
pipx --version
pipx install --editable .
pipx ensurepath
```

Open a new desktop terminal so PATH changes take effect.

```bash
pipx list
command -v ruza
ruza --help
echo "$XDG_SESSION_TYPE"
```

For Wayland, install and check both clipboard utilities.

```bash
sudo apt install wl-clipboard
command -v wl-copy wl-paste
```

For X11, install and check xclip.

```bash
sudo apt install xclip
command -v xclip
```

## Codex CLI on both platforms

Install [Node.js LTS with npm](https://nodejs.org/) for your user, then
install the [Codex CLI](https://github.com/openai/codex) separately.
Run these commands in Bash or PowerShell and follow the browser sign-in prompt.

```text
node --version
npm --version
npm install -g @openai/codex
codex --version
codex login
codex login status
```

Create or edit `~/.codex/config.toml` (Windows
`$HOME\.codex\config.toml`). Place these keys at the **top level, before
the first TOML section header**. Move or update existing entries to avoid
duplicates.

```toml
sandbox_mode = "workspace-write"
approval_policy = "on-request"
```

This allows workspace edits and lets Codex request approval for operations
outside its permissions. Ruza runs Codex non-interactively and supplies no
permission overrides. Don't rely on an interactive prompt during a task.

## Check the handoff

In a test Git repository, run `ruza init`. Copy the sentence
“Do not change any files. Reply with Hello from Computer.” and run
`ruza task`. Verify `.ai/task.md` at the repository root. Run
`ruza computer` to make a real Codex request. Check `.ai/result.md`,
then run `ruza result` and paste into a text editor to verify export.

See the [workflow](../README.md#workflow) or
[troubleshooting guide](troubleshooting.md) if a step fails.
