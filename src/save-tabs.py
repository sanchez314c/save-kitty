#!/usr/bin/env python3
"""
save-kitty: Capture live Kitty terminal tab state to a session config file.

Reads tab data from Kitty's remote control JSON (via stdin or socket),
extracts tab titles, working directories, and Claude Code session IDs
from running processes, then writes a Kitty session config that can
restore the exact tab layout on next launch.
"""

import json
import os
import re
import sys
import subprocess
import argparse


def find_kitty_socket(sock_pattern="claude-projects-sock"):
    """Find the Kitty remote control socket."""
    result = subprocess.run(
        ["find", "/tmp", "-name", f"{sock_pattern}*", "-type", "s"],
        capture_output=True, text=True
    )
    sockets = sorted(result.stdout.strip().split("\n"))
    sockets = [s for s in sockets if s]
    return sockets[-1] if sockets else None


def get_kitty_state(socket_path):
    """Query Kitty for current tab/window state via remote control."""
    result = subprocess.run(
        ["kitty", "@", "--to", f"unix:{socket_path}", "ls"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"kitty @ ls failed: {result.stderr}")
    return json.loads(result.stdout)


def extract_session_id(foreground_processes):
    """Extract Claude Code session ID from a tab's foreground processes."""
    for proc in foreground_processes:
        cmd = proc.get("cmdline", [])
        if not cmd:
            continue

        binary = cmd[0]

        # Direct claude binary
        if binary.endswith("/claude") or binary == "claude":
            for i, arg in enumerate(cmd):
                if arg == "--resume" and i + 1 < len(cmd):
                    return cmd[i + 1]

        # Bash wrapper: bash -lc "sleep 2 && claude --resume <id> ..."
        cmdstr = " ".join(cmd)
        if "claude --resume" in cmdstr:
            match = re.search(r"--resume\s+([0-9a-f-]{36})", cmdstr)
            if match:
                return match.group(1)

    return None


def build_session_config(kitty_state, claude_flags=""):
    """Build a Kitty session config string from live state."""
    lines = []
    first = True

    for window in kitty_state:
        for tab in window.get("tabs", []):
            title = tab.get("title", "unnamed")
            windows = tab.get("windows", [])
            if not windows:
                continue

            cwd = windows[0].get("cwd", os.path.expanduser("~"))
            fg = windows[0].get("foreground_processes", [])
            sid = extract_session_id(fg)

            if first:
                first = False
            else:
                lines.append(f"new_tab {title}")

            lines.append(f"cd {cwd}")
            lines.append(f"title {title}")

            if sid:
                claude_bin = os.path.expanduser("~/.local/bin/claude")
                flags = f" {claude_flags}" if claude_flags else ""
                lines.append(
                    f'launch bash -lc "sleep 2 && {claude_bin} '
                    f'--resume {sid}{flags}; exec bash"'
                )
            else:
                lines.append("launch bash --login")

            lines.append("")

    return "\n".join(lines)


def save(conf_path, socket_pattern="claude-projects-sock", claude_flags=""):
    """Main save operation: query Kitty, write config."""
    sock = find_kitty_socket(socket_pattern)
    if not sock:
        print("ERROR: No Kitty socket found. Is Kitty running with listen_on?", file=sys.stderr)
        return False

    try:
        state = get_kitty_state(sock)
    except (RuntimeError, json.JSONDecodeError) as e:
        print(f"ERROR: Could not read Kitty state: {e}", file=sys.stderr)
        return False

    config = build_session_config(state, claude_flags)

    if not config.strip():
        print("ERROR: No tabs found in Kitty state.", file=sys.stderr)
        return False

    os.makedirs(os.path.dirname(conf_path), exist_ok=True)
    with open(conf_path, "w") as f:
        f.write(config)

    tab_count = config.count("new_tab") + 1
    print(f"Saved {tab_count} tabs to {conf_path}")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Save live Kitty tab state to a session config file."
    )
    parser.add_argument(
        "-o", "--output",
        default=os.path.expanduser("~/.config/kitty/claude-session.conf"),
        help="Output session config path (default: ~/.config/kitty/claude-session.conf)"
    )
    parser.add_argument(
        "-s", "--socket-pattern",
        default="claude-projects-sock",
        help="Socket name pattern to search for in /tmp (default: claude-projects-sock)"
    )
    parser.add_argument(
        "--claude-flags",
        default="--dangerously-skip-permissions --effort max --verbose",
        help="Flags to pass to claude on resume"
    )
    parser.add_argument(
        "--stdin", action="store_true",
        help="Read Kitty JSON from stdin instead of querying socket"
    )

    args = parser.parse_args()

    if args.stdin:
        state = json.load(sys.stdin)
        config = build_session_config(state, args.claude_flags)
        if config.strip():
            os.makedirs(os.path.dirname(args.output), exist_ok=True)
            with open(args.output, "w") as f:
                f.write(config)
            tab_count = config.count("new_tab") + 1
            print(f"Saved {tab_count} tabs to {args.output}")
        else:
            print("ERROR: No tabs found.", file=sys.stderr)
            sys.exit(1)
    else:
        if not save(args.output, args.socket_pattern, args.claude_flags):
            sys.exit(1)


if __name__ == "__main__":
    main()
