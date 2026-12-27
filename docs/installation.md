# Install or upgrade Ruza 0.5.1

Use Linux with Python 3.10+, Git, a private HOME and local storage supporting
Unix permissions and directory locks. Ubuntu is the example platform.
Windows is unsupported and unverified. No desktop or clipboard utilities are needed.

## Upgrade safely

Let active workers finish and stop the stdio server. Keep a private, consistent
backup of the registry and database before upgrading. Keep the same account
and HOME to reuse the 0.4.1 or 0.5.0 registry and queue. Update scripts
for [explicit authorization](release-0.5.1.md) before resuming work. Older tables missing
`execution_id` require a separately reviewed upgrade. Ruza will stop without
converting them. Leave historical `.ai` files and ignore entries in place.
Replace clipboard scripts with MCP submission and local approval. Review
old instructions before manually resubmitting any unfinished work.

## Set up on Linux

From the reviewed source directory, use a dedicated environment. The MCP
extra enables the stdio server. The local CLI uses the standard library.

```bash
python3 -m venv "$HOME/ruza-env"
source "$HOME/ruza-env/bin/activate"
python -m pip install '.[mcp]'
ruza --help
command -v ruza-mcp
```

Install and authenticate the [Codex CLI](https://github.com/openai/codex)
separately under the worker account. Check `codex login status` and confirm
`codex exec --help` lists `--ephemeral` and `--json`. Ruza supplies no
permission overrides. Review the existing sandbox policy before authorizing work.

Follow [MCP setup](mcp.md) to register trusted roots, configure stdio and
verify the queue with a disposable project. Point any existing client at
the new environment's executable before restarting it.
