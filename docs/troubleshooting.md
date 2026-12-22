# Troubleshooting Ruza

## Clipboard unavailable

Only `ruza task` and `ruza result` require a clipboard. On Ubuntu, check
the environment in the terminal running Ruza.

```bash
printenv XDG_SESSION_TYPE WAYLAND_DISPLAY DISPLAY
```

- A set `WAYLAND_DISPLAY` or session type `wayland` selects Wayland first,
  even if X11 is also available. Install missing `wl-copy` or `wl-paste`
  with `sudo apt install wl-clipboard`.
- Otherwise, a set `DISPLAY` or session type `x11` selects X11.
  Install the helper with `sudo apt install xclip`.
- For “No Wayland or X11 display detected” or a display connection error,
  open a terminal in your logged-in graphical desktop. Headless shells
  without desktop access can't use these commands. Setting a session
  variable alone won't create a clipboard connection.

On Windows, verify `Get-Command powershell.exe`. To check Unicode text
from the repository root, use `Get-Content .ai\task.md -Encoding UTF8`
because Windows PowerShell 5.1 can misread UTF-8 by default.

## Codex executable missing

Run `command -v codex` on Ubuntu or `Get-Command codex.cmd,codex.exe -ErrorAction SilentlyContinue`
on Windows. If neither a suitable executable nor a Windows launcher is
found, check the [Codex installation](installation.md#codex-cli-on-both-platforms).
For npm installations, check `npm prefix -g`. Add its `bin` directory
on Ubuntu or the prefix itself on Windows to your user PATH. Reopen the
terminal and verify `codex --version` and `codex login status`.

## Read-only workspace or incorrect TOML

Check `git rev-parse --show-toplevel` and confirm your user can edit
the intended repository and its `.ai` directory. On Ubuntu inspect
`ls -ld "$(git rev-parse --show-toplevel)"`. Resolve filesystem permissions
or use a writable checkout. Keep requested edits inside the workspace.

If Codex reports read-only access or a TOML parse error, check the
[configuration example](installation.md#codex-cli-on-both-platforms).
Use quoted strings and define each key once. Keys after a header such as
`[projects."/home/me/project"]` belong to that table, even after a blank
line. Move both global settings above all headers. Check for profile
overrides or managed restrictions if the effective settings still differ.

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

### Enable the packaged Bubblewrap profile

For the affected system executable `/usr/bin/bwrap`, install the Ubuntu
extra profiles and activate only `bwrap-userns-restrict`. The copy command
preserves any existing local profile. Review an existing copy before loading it.

```bash
sudo apt update
sudo apt install bubblewrap apparmor-profiles apparmor-utils
dpkg -L apparmor-profiles | grep bwrap-userns-restrict
sudo cp -n /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
sudo aa-enforce /etc/apparmor.d/bwrap-userns-restrict
sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict
sudo aa-status | grep bwrap
```

Check that the profile is enforced. As your normal user, verify that
Bubblewrap can create a namespace and run a command with a read-only mount.

```bash
/usr/bin/bwrap --unshare-user --ro-bind / / /usr/bin/echo "Bubblewrap OK"
sysctl kernel.apparmor_restrict_unprivileged_userns
```

Expect `Bubblewrap OK` and the global value to remain `1`. Keep AppArmor
and the Codex sandbox enabled. Run Codex as your regular user. Retry
`ruza computer` after reviewing the saved task. If it still fails, check
fresh kernel messages and the executable path. The profile targets
`/usr/bin/bwrap` and may not cover a bundled binary. Ask the host
administrator to investigate remaining denials.
