# Computer Use Linux — Harness Setup Matrix

<p><strong>English</strong> · <a href="./HARNESSES.tr.md">Türkçe</a></p>

Each harness uses the adapter that best fits its capabilities.
None depends on the others — if one path is unavailable, another steps in.

| Harness / Client | Adapter | Setup | Notes |
|---|---|---|---|
| **Claude Desktop** | MCP | Add `mcpServers.computer-use-linux` to `claude_desktop_config.json` | 32 tools + resources |
| **Claude Code** | Skill + CLI | Link this repo to `~/.claude/skills/`, ensure `computer-use-linux` is in `PATH` | `/computer-use-linux` skill |
| **Cursor** | MCP | `.cursor/mcp.json` | stdio |
| **Continue / Roo** | MCP | MCP configuration | stdio |
| **Aider** | CLI | `computer-use-linux` in `PATH`; agent runs commands | text |
| **Codex CLI / Gemini CLI** | CLI | Shell access is enough | text |
| **Custom / proxied CLI** | CLI | Run `computer-use-linux ...` commands in shell | universal |
| **HTTP-based remote agent** | HTTP | `CUL_TOKEN=X computer-use-linux-http --port 8788` or `deploy/install-service.sh` | stdlib |
| **Model without tool calling** | Text protocol | `computer-use-linux-agent --model-cmd "..." --goal "..."` | agent loop |
| **Vision model** | CLI + screenshot | `computer-use-linux screenshot /tmp/s.png` | pixels |
| **Headless server (no GUI)** | CLI/HTTP (TUI) | `run`/`screen`/`keys` only | automatic |

## MCP configuration examples

**Claude Desktop** (`~/.config/Claude/claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "computer-use-linux": {
      "command": "/home/USER/bin/computer-use-linux-mcp"
    }
  }
}
```

**Cursor** (`.cursor/mcp.json` at project root):
```json
{ "mcpServers": { "computer-use-linux": { "command": "/home/USER/bin/computer-use-linux-mcp" } } }
```
Find the exact path on your machine with `command -v computer-use-linux-mcp` (MCP clients do not expand `~`).

## Skill setup (Claude Code / Claude Desktop skills)

```bash
mkdir -p ~/.claude/skills/computer-use-linux
cp computer-use-linux/adapters/skill/computer-use-linux.md ~/.claude/skills/computer-use-linux/SKILL.md
```
Then make sure `computer-use-linux` is in `PATH` (`install.sh` sets this up).
The skill teaches the agent when and how to invoke `computer-use-linux` commands.

## Text protocol (any model)

The model interface is universal: **stdin → prompt, stdout → text**. That means:

```bash
# Local ollama
computer-use-linux-agent --model-cmd "ollama run qwen2.5" --goal "Open Firefox and go to duckduckgo"

# simonw/llm
computer-use-linux-agent --model-cmd "llm -m gpt-4o-mini" --goal "..."

# Custom proxied CLI
computer-use-linux-agent --model-cmd "my-internal-llm chat --quiet" --goal "..."

# Mock/test model
computer-use-linux-agent --model-cmd "python3 my_mock.py" --goal "test"
```

The model outputs `computer-use-linux ...` lines in its reply (either prefixed with `TOOL:` or
plain); the wrapper runs the first command, feeds the result back to the model, and stops on
`DONE:`. Even **models without native tool calling become desktop agents.**

## Environment variables

| Variable | Effect |
|---|---|
| `CUL_BIN` | Wrapper directory for `install.sh` (default `~/bin`) |
| `CUL_TOKEN` / `CUL_TOKEN_FILE` | Bearer token (or file containing it) for the HTTP adapter |
| `PYTHONPATH` | Set automatically by wrappers; add `core/` when invoking manually |
| `CUL_SERVICE` | `0`: disable CLI background service; `1`: enable on macOS/Windows too (default on for Linux) |
| `CUL_SERVICE_IDLE` | Idle timeout in seconds before daemon exits (default 300; 120 for named `--agent` instances) |
| `CUL_STRICT` | `1`: disable ref fast path, read the full tree on every action (duplicate element check) |
| `CUL_TRACE` | `1`: print per-step timings to stderr |
| `CUL_CURSOR_MS` | Agent cursor glide duration in ms (default 300; the click fires when the cursor lands) |
| `CUL_CURSOR_THEME` | Agent cursor look: unset = Material Bibata colour themes if installed (Mint by default, one colour per agent), else our own smooth arrow; `arrow` = always our arrow, `tint` = your theme's arrow tinted, `1` = your theme as is |
| `CUL_SETTLE` | UI settle delay before `--after` in seconds (default 0.15) |
| `CUL_TREE_NODES` / `CUL_TREE_MS` | Tree read budget (default 5000 nodes / 10000 ms) |
| `CUL_KWIN_WATCH` | `0`: disable KWin persistent watcher in long-lived processes |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `computer-use-linux caps` → GUI off | `sudo apt install python3-gi gir1.2-atspi-2.0` |
| `type`/`key`/`click X Y` do nothing | `computer-use-linux setup` → Share in KDE dialog; `computer-use-linux caps` shows portal status |
| Buttons inside Electron apps are missing | Close the app and start it with `computer-use-linux launch <program>` |
| No tools in MCP | `pip install mcp`; use the `computer-use-linux-mcp` wrapper |
| `computer-use-linux: command not found` | `export PATH="$HOME/bin:$PATH"` |
