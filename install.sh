#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  save-kitty installer
#  Installs scripts, systemd timer, and GNOME autostart entry
# ═══════════════════════════════════════════════════════════════

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

C='\033[0;36m' G='\033[0;32m' R='\033[0;31m' N='\033[0m'

echo -e "${C}Installing save-kitty...${N}"

# Scripts
cp "$SCRIPT_DIR/src/save-tabs.py" "$HOME/bin/kitty-save-tabs.py"
cp "$SCRIPT_DIR/src/relaunch-sessions.sh" "$HOME/bin/relaunch-sessions.sh"
cp "$SCRIPT_DIR/src/sort-tabs.sh" "$HOME/bin/claude-tab-sort.sh"
chmod +x "$HOME/bin/kitty-save-tabs.py"
chmod +x "$HOME/bin/relaunch-sessions.sh"
chmod +x "$HOME/bin/claude-tab-sort.sh"
echo -e "  ${G}Scripts installed to ~/bin/${N}"

# Systemd user units
mkdir -p "$HOME/.config/systemd/user"
cp "$SCRIPT_DIR/systemd/kitty-autosave.service" "$HOME/.config/systemd/user/"
cp "$SCRIPT_DIR/systemd/kitty-autosave.timer" "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable kitty-autosave.timer
systemctl --user start kitty-autosave.timer
echo -e "  ${G}Systemd timer enabled (saves every 5 min)${N}"

# GNOME autostart
mkdir -p "$HOME/.config/autostart"
cp "$SCRIPT_DIR/autostart/claude-session-relaunch.desktop" "$HOME/.config/autostart/"
echo -e "  ${G}GNOME autostart entry installed${N}"

echo -e "\n${G}save-kitty installed successfully.${N}"
echo ""
echo "Commands:"
echo "  relaunch-sessions.sh save    — save current tab state"
echo "  relaunch-sessions.sh launch  — relaunch Kitty from saved state"
echo "  relaunch-sessions.sh status  — show save status"
echo ""
echo "Auto-save runs every 5 minutes via systemd timer."
echo "Kitty auto-launches on login via GNOME autostart."
