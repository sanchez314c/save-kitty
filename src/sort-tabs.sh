#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  save-kitty: Sort Kitty tabs alphabetically by title
#  Triggered by Ctrl+Super+S keybinding
#
#  Sort order:
#    1. Pipe-prefixed tabs (|MAINLINE|, |JOBS|) — first
#    2. Everything else — alphabetical, case-insensitive
# ═══════════════════════════════════════════════════════════════

SOCK_PATTERN="${SAVE_KITTY_SOCK_PATTERN:-claude-projects-sock}"

SOCK=$(find /tmp -name "${SOCK_PATTERN}*" -type s 2>/dev/null | sort | tail -1)
if [ -z "$SOCK" ]; then
  exit 1
fi

K="kitty @ --to unix:${SOCK}"

$K ls 2>/dev/null | python3 -c "
import json, sys, subprocess, time

data = json.load(sys.stdin)
sock = '$SOCK'
k = ['kitty', '@', '--to', f'unix:{sock}']

tabs = []
for win in data:
    for tab in win.get('tabs', []):
        tabs.append({
            'id': tab['id'],
            'title': tab.get('title', ''),
            'is_focused': tab.get('is_focused', False)
        })

if len(tabs) < 2:
    sys.exit(0)

focused_id = None
for t in tabs:
    if t['is_focused']:
        focused_id = t['id']
        break

def sort_key(i):
    title = tabs[i]['title'].strip()
    has_pipe = title.startswith('|')
    return (0 if has_pipe else 1, title.lower())

sorted_titles = sorted(range(len(tabs)), key=sort_key)

current = list(range(len(tabs)))
pos = {idx: i for i, idx in enumerate(current)}

for target_pos, orig_idx in enumerate(sorted_titles):
    cur_pos = pos[orig_idx]
    if cur_pos == target_pos:
        continue

    subprocess.run(k + ['focus-tab', '--match', f'id:{tabs[orig_idx][\"id\"]}'], capture_output=True)
    time.sleep(0.02)

    moves = cur_pos - target_pos
    action = 'move_tab_backward' if moves > 0 else 'move_tab_forward'
    for _ in range(abs(moves)):
        subprocess.run(k + ['action', action], capture_output=True)
        time.sleep(0.02)

    for idx, p in pos.items():
        if moves > 0 and target_pos <= p < cur_pos:
            pos[idx] = p + 1
        elif moves < 0 and cur_pos < p <= target_pos:
            pos[idx] = p - 1
    pos[orig_idx] = target_pos

if focused_id is not None:
    subprocess.run(k + ['focus-tab', '--match', f'id:{focused_id}'], capture_output=True)
"
