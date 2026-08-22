# save-kitty

Persistent tab session management for the Kitty terminal. Automatically saves your open tabs, working directories, and Claude Code session IDs so they survive crashes, reboots, and accidental closes.

## Problem

Kitty doesn't persist tab state. Close the window and your tabs are gone. If you're running multiple Claude Code sessions across tabs, losing that layout means losing your workflow.

## Solution

save-kitty polls the running Kitty instance every 5 minutes via remote control, captures the full tab state (titles, layouts, per-window cwds, Claude session IDs), and writes it to a session config file. On next launch, Kitty restores exactly what was open.

## How it works

1. **Systemd timer** runs every 5 minutes
2. **save-tabs.py** queries Kitty via its Unix socket (`kitty @ ls`)
3. Extracts tab titles, layouts, working directories, and Claude session IDs from running processes
4. Writes `~/.config/kitty/claude-session.conf` atomically — a serializer failure or empty result preserves the last known-good snapshot
5. On launch, Kitty reads that config and restores all tabs

## What gets preserved

- **Tab layouts**: `fat`, `stack`, `splits`, etc. are re-emitted as `layout` directives
- **Multiple windows per tab**: every window gets its own `launch` line, with per-window `cd` when the working directory differs
- **Claude session IDs**: read from `--resume` in the running process cmdline; if absent, resolved via Claude Code's canonical `~/.claude/sessions/<pid>.json` PID→sessionId map
- **Full claude argument lists**: flags like `--plugin-dir` are carried over (standard flags are re-emitted rather than copied). `--append-system-prompt` values that can't be inlined (multiline or very long) are cached to a file and re-emitted as `--append-system-prompt-file`
- **claude-x / bun-run builds**: detected and re-launched through a configurable wrapper (see below); falls back to the regular `claude` binary when the wrapper isn't configured

## Configuration

All machine-specific paths are configurable via environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `SAVE_KITTY_CONF` | `~/.config/kitty/claude-session.conf` | Session snapshot path |
| `SAVE_KITTY_SOCK_DIR` / `SAVE_KITTY_SOCK_PATTERN` | `/tmp` / `claude-projects-sock` | Kitty socket discovery (Kitty appends its PID to the socket path, hence the glob) |
| `SAVE_KITTY_INSTANCE` | `claude-projects-session` | Kitty instance-group name |
| `SAVE_KITTY_SERIALIZER` | `src/save-tabs.py` next to the script | Override to use a different serializer |
| `SAVE_KITTY_CLAUDE_BIN` | `~/.local/bin/claude` | Claude binary used on resume |
| `SAVE_KITTY_CLAUDE_X_BIN` | `~/bin/claude-x` | Optional claude-x wrapper (disabled if missing) |
| `SAVE_KITTY_CLAUDE_FLAGS` | `--dangerously-skip-permissions --effort max --verbose` | Flags re-emitted on every resume |
| `SAVE_KITTY_SESSIONS_DIR` | `~/.claude/sessions` | Claude PID→sessionId map directory |
| `SAVE_KITTY_GLOBAL_CLAUDE_MD` | `~/.claude/CLAUDE.md` | Dedup target for append-system-prompt values |
| `SAVE_KITTY_PROMPT_CACHE` | `~/.cache/kitty-session-prompts` | Cache dir for inline-unsafe prompt values |
| `SAVE_KITTY_CODEX_SERIALIZER` | *(unset)* | Optional path to an external Codex session resolver module; Codex tabs restore as login shells when unset |

`relaunch launch` never kills an existing Kitty session: if one is already running it starts a new independent window under a unique instance-group. It also scrubs `CLAUDE_CODE_*` env vars so restored sessions save transcripts normally.

## Install

```bash
git clone https://github.com/sanchez314c/save-kitty.git
cd save-kitty
chmod +x install.sh
./install.sh
```

This installs:
- `~/bin/relaunch-sessions.sh` - main save/launch script
- `~/bin/kitty-save-tabs.py` - tab state capture
- `~/bin/claude-tab-sort.sh` - alphabetical tab sorting (Ctrl+Super+S)
- `~/.config/systemd/user/kitty-autosave.{service,timer}` - auto-save every 5 min
- `~/.config/autostart/claude-session-relaunch.desktop` - launch on login

## Usage

```bash
# Save current tab state now
relaunch-sessions.sh save

# Launch Kitty from saved state
relaunch-sessions.sh launch

# Check status
relaunch-sessions.sh status
```

## Keybindings

Add to your `kitty.conf`:

```conf
map ctrl+super+s launch --type=background /home/YOU/bin/claude-tab-sort.sh
map ctrl+super+t new_tab
map ctrl+super+r set_tab_title
map ctrl+super+x close_tab
```

## Requirements

- Kitty terminal (tested on 0.32.2+)
- Python 3.10+
- Kitty must be launched with:
  - `allow_remote_control=yes`
  - `listen_on=unix:/tmp/claude-projects-sock`
- Claude Code (for session resume, optional)

## Tab sort order

Pipe-prefixed tabs (`|MAINLINE|`, `|JOBS|`) sort to the front. Everything else sorts alphabetically, case-insensitive.

## Uninstall

```bash
./uninstall.sh
```

## License

MIT
