#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  save-kitty uninstaller
# ═══════════════════════════════════════════════════════════════

set -euo pipefail

echo "Uninstalling save-kitty..."

systemctl --user stop kitty-autosave.timer 2>/dev/null || true
systemctl --user disable kitty-autosave.timer 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/kitty-autosave.service"
rm -f "$HOME/.config/systemd/user/kitty-autosave.timer"
systemctl --user daemon-reload

rm -f "$HOME/.config/autostart/claude-session-relaunch.desktop"
rm -f "$HOME/bin/kitty-save-tabs.py"
rm -f "$HOME/bin/claude-tab-sort.sh"
# NOTE: does not remove relaunch-sessions.sh (may be used by other tools)

echo "save-kitty uninstalled."
