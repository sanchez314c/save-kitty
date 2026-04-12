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
- Session ID extraction: checks both direct `claude --resume` args and bash wrapper commands
- MCP server processes are ignored when scanning for Claude sessions

## Testing

```bash
python -m pytest tests/ -v
```
