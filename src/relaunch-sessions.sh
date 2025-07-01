#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  save-kitty: Session Recovery & Auto-Save for Kitty Terminal
#
#  Captures live Kitty tab state (titles, working dirs, Claude
#  session IDs) and restores them on crash, reboot, or relaunch.
#
#  Usage:
#    save-kitty save     — snapshot current tab state
#    save-kitty launch   — relaunch Kitty from last snapshot
#    save-kitty status   — show current save state
#    save-kitty          — launch (default)
# ═══════════════════════════════════════════════════════════════

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF="${SAVE_KITTY_CONF:-$HOME/.config/kitty/claude-session.conf}"
SOCK_DIR="${SAVE_KITTY_SOCK_DIR:-/tmp}"
SOCK_PATTERN="${SAVE_KITTY_SOCK_PATTERN:-claude-projects-sock}"
INSTANCE_GROUP="${SAVE_KITTY_INSTANCE:-claude-projects-session}"
CLAUDE_FLAGS="${SAVE_KITTY_CLAUDE_FLAGS:---dangerously-skip-permissions --effort max --verbose}"

C='\033[0;36m' G='\033[0;32m' Y='\033[0;33m' R='\033[0;31m' N='\033[0m'

find_socket() {
  find "$SOCK_DIR" -name "${SOCK_PATTERN}*" -type s 2>/dev/null | sort | tail -1
}

save_state() {
  echo -e "${C}╔════════════════════════════════════════╗"
  echo "║     SAVING SESSION STATE               ║"
  echo -e "╚════════════════════════════════════════╝${N}"

  SOCK=$(find_socket)
  if [ -z "$SOCK" ]; then
    echo -e "${R}No Kitty socket found. Is Kitty running with listen_on?${N}"
    exit 1
  fi

  python3 "${SCRIPT_DIR}/save-tabs.py" \
    --output "$CONF" \
    --socket-pattern "$SOCK_PATTERN" \
    --claude-flags "$CLAUDE_FLAGS"

  echo -e "${G}Session state saved. Safe to close/reboot.${N}"
}

launch_state() {
  echo -e "${C}╔════════════════════════════════════════╗"
  echo "║  SESSION RECOVERY — Relaunching Kitty  ║"
  echo -e "╚════════════════════════════════════════╝${N}"

  if [ ! -f "$CONF" ]; then
    echo -e "${R}No saved session at ${CONF}${N}"
    echo "Run 'save-kitty save' first."
    exit 1
  fi

  echo -e "${Y}Loading session from: ${CONF}${N}"

  # Kill any existing instance-group instances
  pkill -f "instance-group ${INSTANCE_GROUP}" 2>/dev/null || true
  sleep 1

  kitty --detach --instance-group "$INSTANCE_GROUP" \
    --session "$CONF" \
    -o allow_remote_control=yes \
    -o "listen_on=unix:${SOCK_DIR}/${SOCK_PATTERN}" \
    -o background=#000000 \
    -o background_opacity=0.9 \
    -o cursor_blink_interval=0.5 \
    -o cursor_shape=block \
    -o shell_integration=enabled \
    -o tab_bar_style=powerline \
    -o tab_bar_edge=top \
    -o "active_tab_foreground=#000000" \
    -o "active_tab_background=#00d4aa" \
    -o "inactive_tab_foreground=#888888" \
    -o "inactive_tab_background=#1a1a2e" \
    -o font_size=10.0

  echo -e "\n${G}SESSION RECOVERY COMPLETE${N}"
}

show_status() {
  echo -e "${C}save-kitty status${N}"
  echo ""

  SOCK=$(find_socket)
  if [ -n "$SOCK" ]; then
    echo -e "  Socket:  ${G}${SOCK}${N}"
    TAB_COUNT=$(kitty @ --to "unix:${SOCK}" ls 2>/dev/null | python3 -c "
import json, sys
data = json.load(sys.stdin)
count = sum(len(w.get('tabs',[])) for w in data)
print(count)
" 2>/dev/null || echo "?")
    echo -e "  Live tabs: ${G}${TAB_COUNT}${N}"
  else
    echo -e "  Socket:  ${R}not found${N}"
  fi

  if [ -f "$CONF" ]; then
    SAVED=$(grep -c "^title " "$CONF" 2>/dev/null || echo "0")
    MTIME=$(stat -c "%Y" "$CONF" 2>/dev/null)
    NOW=$(date +%s)
    AGE=$(( (NOW - MTIME) / 60 ))
    echo -e "  Config:  ${G}${CONF}${N}"
    echo -e "  Saved tabs: ${G}${SAVED}${N}"
    echo -e "  Last save:  ${G}${AGE} minutes ago${N}"
  else
    echo -e "  Config:  ${R}not found${N}"
  fi

  TIMER=$(systemctl --user is-active kitty-autosave.timer 2>/dev/null || echo "inactive")
  echo -e "  Timer:   ${G}${TIMER}${N}"
}

case "${1:-launch}" in
  save)   save_state ;;
  launch) launch_state ;;
  status) show_status ;;
  *)
    echo "Usage: save-kitty [save|launch|status]"
    echo "  save   — capture live tab state to config"
    echo "  launch — relaunch Kitty from saved state"
    echo "  status — show current save state"
    ;;
esac
