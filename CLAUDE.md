# save-kitty

Persistent tab session management for Kitty terminal + Claude Code.

## Structure

```
src/
  save-tabs.py           — Core: captures live Kitty tab state to session config
  relaunch-sessions.sh   — CLI: save/launch/status commands
  sort-tabs.sh           — Tab sorting script (Ctrl+Super+S keybinding)
systemd/
  kitty-autosave.service — Systemd oneshot: runs save
  kitty-autosave.timer   — Systemd timer: triggers every 5 min
autostart/
  claude-session-relaunch.desktop — GNOME autostart: launches Kitty on login
tests/
  test_save_tabs.py      — Unit tests for save-tabs.py
```

## Key behaviors

- Socket discovery: `find /tmp -name "claude-projects-sock*"` (Kitty appends PID)
- Tab sort: pipe-prefixed tabs (`|NAME|`) first, then alphabetical
- Layouts (`fat`/`stack`/`splits`/…) and multiple windows per tab are preserved; per-window `cd` is emitted when cwds differ
- Session ID extraction: `--resume` in the cmdline (direct claude, claude-x/bun, or bash wrapper), falling back to `~/.claude/sessions/<pid>.json`; full claude arg lists are carried over except the standard flags (re-emitted)
- MCP server processes are ignored when scanning for Claude sessions
- All machine-specific paths are env-configurable via `SAVE_KITTY_*` (see README); the optional Codex serializer (`SAVE_KITTY_CODEX_SERIALIZER`) and claude-x wrapper (`SAVE_KITTY_CLAUDE_X_BIN`) are optional, not required
- Snapshot writes are atomic; serializer failure or empty output preserves the last good snapshot

## Testing

```bash
python -m pytest tests/ -v
```
