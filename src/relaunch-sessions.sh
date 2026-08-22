#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  save-kitty: Session Recovery & Auto-Save for Kitty Terminal
#
#  Captures live Kitty tab state (titles, layouts, working dirs,
#  Claude session IDs) and restores them on crash, reboot, or
#  relaunch.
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
# Serializer lives next to this script by default; override to use a
# deployed copy (e.g. SAVE_KITTY_SERIALIZER=~/bin/kitty-save-tabs.py).
SERIALIZER="${SAVE_KITTY_SERIALIZER:-${SCRIPT_DIR}/save-tabs.py}"
# Optional external Codex serializer module (passed through to save-tabs.py).
# Auto-detected at the conventional deployed location when present.
CODEX_DEFAULT=""
[ -f "$HOME/bin/codex-kitty-save-tabs.py" ] && CODEX_DEFAULT="$HOME/bin/codex-kitty-save-tabs.py"
export SAVE_KITTY_CODEX_SERIALIZER="${SAVE_KITTY_CODEX_SERIALIZER:-$CODEX_DEFAULT}"

C='\033[0;36m' G='\033[0;32m' Y='\033[0;33m' R='\033[0;31m' N='\033[0m'

find_socket() {
  # Kitty appends its PID to the socket path, so we must glob.
  find "$SOCK_DIR" -name "${SOCK_PATTERN}*" -type s 2>/dev/null | sort | tail -1
}

save_state() {
  echo -e "${C}╔════════════════════════════════════════╗"
  echo "║     SAVING SESSION STATE — Pre-Reboot  ║"
  echo -e "╚════════════════════════════════════════╝${N}"

  SOCK=$(find_socket)
  if [ -z "$SOCK" ]; then
    echo -e "${R}No kitty session found. Is Kitty running with listen_on?${N}"
    exit 1
  fi

  K="kitty @ --to unix:${SOCK}"

  # Get tab data as JSON
  TAB_JSON=$($K ls 2>/dev/null)
  if [ -z "$TAB_JSON" ]; then
    echo -e "${R}Could not read kitty state.${N}"
    exit 1
  fi

  # Build session conf (atomic write; preserve last good snapshot on failure)
  mkdir -p "$(dirname "$CONF")"

  temp=$(mktemp "${CONF}.tmp.XXXXXX")
  trap 'rm -f -- "$temp"' RETURN
  if ! printf '%s' "$TAB_JSON" | python3 "$SERIALIZER" --stdin --output "$temp" >/dev/null; then
    echo -e "${R}Serializer failed; preserved the last good snapshot at ${CONF}.${N}" >&2
    return 1
  fi
  if [ ! -s "$temp" ]; then
    echo -e "${R}Serializer produced an empty snapshot; preserved ${CONF}.${N}" >&2
    return 1
  fi
  if ! grep -q '^launch ' "$temp"; then
    echo -e "${R}Serializer produced no launch directives; preserved ${CONF}.${N}" >&2
    return 1
  fi
  mv -- "$temp" "$CONF"
  trap - RETURN

  count=$(grep -c "^new_tab\|^title" "$CONF" | head -1)
  echo -e "${G}Saved $count tabs to ${CONF}${N}"
  echo -e "${G}Session IDs captured. Safe to reboot.${N}"
  cat "$CONF"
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
  cat "$CONF"
  echo ""

  # Detect if a session kitty is already running.
  # If yes → spawn a NEW independent window with a unique instance-group,
  # leaving the existing one untouched.
  # If no  → use the canonical instance-group + socket path.
  if pgrep -f "instance-group ${INSTANCE_GROUP}" >/dev/null 2>&1; then
    STAMP=$(date +%s)
    RUN_INSTANCE_GROUP="${INSTANCE_GROUP}-${STAMP}"
    SOCK_PATH="${SOCK_DIR}/${SOCK_PATTERN}-new-${STAMP}"
    echo -e "${Y}Existing kitty session detected — launching as independent window (instance: ${RUN_INSTANCE_GROUP})${N}"
  else
    RUN_INSTANCE_GROUP="$INSTANCE_GROUP"
    SOCK_PATH="${SOCK_DIR}/${SOCK_PATTERN}"
  fi

  # Launch kitty with the saved session.
  # env -u: when this runs from inside a Claude session, kitty inherits
  # CLAUDE_CODE_CHILD_SESSION=1 and every claude in the window (and every
  # future tab of the instance-group) disables transcript saving.
  env -u CLAUDE_CODE_CHILD_SESSION -u CLAUDE_CODE_SESSION_ID \
    -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CODE_EXECPATH -u CLAUDECODE -u AI_AGENT \
    kitty --detach --instance-group "$RUN_INSTANCE_GROUP" \
    --session "$CONF" \
    -o allow_remote_control=yes \
    -o "listen_on=unix:${SOCK_PATH}" \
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
