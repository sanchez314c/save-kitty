#!/usr/bin/env python3
"""
save-kitty: Capture live Kitty tab state to a session config file.

Reads tab data from Kitty's remote control JSON (via stdin or socket)
and writes a Kitty session config that can restore the exact tab state.

Features:
- Preserves tab layouts (fat, stack, splits, etc.)
- Preserves multiple windows per tab (emits one launch per window)
- Detects claude session IDs via --resume in the cmdline, or falls back to
  ~/.claude/sessions/<pid>.json (canonical PID -> sessionId map)
- Preserves the full claude argument list (--plugin-dir,
  --append-system-prompt[-file], etc.) minus our standard flags
- Handles claude-x (bun .../cli.js) and rewrites back to the claude-x
  wrapper when configured (SAVE_KITTY_CLAUDE_X_BIN)
- Optionally integrates a Codex serializer (SAVE_KITTY_CODEX_SERIALIZER)
  when one is available; Codex tabs otherwise restore as login shells

All machine-specific paths are configurable via SAVE_KITTY_* env vars.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Optional

HOME = os.path.expanduser("~")

# ── Configurable paths (env-overridable) ────────────────────────────
CLAUDE_BIN = os.environ.get("SAVE_KITTY_CLAUDE_BIN", os.path.join(HOME, ".local/bin/claude"))
# Optional wrapper for local claude builds (e.g. a bun-run cli.js). If it is
# not set or does not exist, claude-x processes fall back to CLAUDE_BIN.
CLAUDE_X_BIN = os.environ.get("SAVE_KITTY_CLAUDE_X_BIN", os.path.join(HOME, "bin/claude-x"))
# Optional path to an external Codex session serializer module.
CODEX_SERIALIZER_PATH = os.environ.get("SAVE_KITTY_CODEX_SERIALIZER", "")
# Claude Code's canonical PID -> sessionId map.
SESSIONS_DIR = Path(os.environ.get("SAVE_KITTY_SESSIONS_DIR", os.path.join(HOME, ".claude", "sessions")))
GLOBAL_CLAUDE_MD = Path(os.environ.get("SAVE_KITTY_GLOBAL_CLAUDE_MD", os.path.join(HOME, ".claude", "CLAUDE.md")))
APPEND_PROMPT_CACHE = Path(os.environ.get("SAVE_KITTY_PROMPT_CACHE", os.path.join(HOME, ".cache", "kitty-session-prompts")))

# Flags re-emitted unconditionally on every resume.
DEFAULT_CLAUDE_FLAGS = os.environ.get(
    "SAVE_KITTY_CLAUDE_FLAGS",
    "--dangerously-skip-permissions --effort max --verbose",
).split()

RESUME_RE = re.compile(r"--resume\s+([0-9a-f-]{36})")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# Args we do NOT carry over from the running cmdline (we re-emit the
# standard flags ourselves).
DROP_ARGS = {"--dangerously-skip-permissions", "--verbose"}
DROP_ARGS_WITH_VALUE = {"--effort"}


# ── Kitty remote-control plumbing ───────────────────────────────────

def find_kitty_socket(sock_pattern="claude-projects-sock"):
    """Find the Kitty remote control socket.

    Kitty appends its PID to the socket path, so we must glob, never
    hardcode.
    """
    result = subprocess.run(
        ["find", "/tmp", "-name", f"{sock_pattern}*", "-type", "s"],
        capture_output=True,
        text=True,
    )
    sockets = sorted(result.stdout.strip().split("\n"))
    sockets = [s for s in sockets if s]
    return sockets[-1] if sockets else None


def get_kitty_state(socket_path):
    """Query Kitty for current tab/window state via remote control."""
    result = subprocess.run(
        ["kitty", "@", "--to", f"unix:{socket_path}", "ls"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"kitty @ ls failed: {result.stderr}")
    return json.loads(result.stdout)


# ── Codex integration (optional) ────────────────────────────────────

def load_codex_serializer():
    """Load an external Codex session resolver module, if configured.

    Returns the module, or None when SAVE_KITTY_CODEX_SERIALIZER is unset
    or the file does not exist.
    """
    if not CODEX_SERIALIZER_PATH or not Path(CODEX_SERIALIZER_PATH).is_file():
        return None
    spec = importlib.util.spec_from_file_location("codex_kitty_save_tabs", CODEX_SERIALIZER_PATH)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def clean_directive(value: str, fallback: str) -> str:
    """Sanitize a value for use as a single-line kitty session directive."""
    cleaned = " ".join(str(value).splitlines()).strip()
    return cleaned or fallback


# ── Claude session detection ────────────────────────────────────────

def normalize_append_prompt(value: str) -> list[str]:
    """Convert --append-system-prompt <value> into a file-ref form when the
    value can't be safely inlined in a kitty session conf.

    Kitty's session config is line-based, so any multi-line value breaks the
    launch directive. Large single-line values also stress the nested bash
    quoting in build_launch(). Fix: dump value to a cache file and emit
    --append-system-prompt-file instead.

    Optimization: if value matches the global CLAUDE.md verbatim, point
    directly at that file rather than caching a duplicate.
    """
    if GLOBAL_CLAUDE_MD.is_file():
        try:
            if GLOBAL_CLAUDE_MD.read_text() == value:
                return ["--append-system-prompt-file", str(GLOBAL_CLAUDE_MD)]
        except OSError:
            pass
    needs_file = "\n" in value or len(value) > 500
    if not needs_file:
        return ["--append-system-prompt", value]
    APPEND_PROMPT_CACHE.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]
    path = APPEND_PROMPT_CACHE / f"{digest}.md"
    if not path.is_file():
        path.write_text(value)
    return ["--append-system-prompt-file", str(path)]


def lookup_active_session(pid: int) -> Optional[str]:
    """Read the canonical session ID for a running claude process.

    Claude Code maintains ~/.claude/sessions/<pid>.json with the active
    sessionId for every running claude. This is authoritative — no need
    for filesystem-time heuristics.
    """
    p = SESSIONS_DIR / f"{pid}.json"
    if not p.is_file():
        return None
    try:
        with open(p) as f:
            data = json.load(f)
        sid = data.get("sessionId")
        if isinstance(sid, str) and UUID_RE.match(sid):
            return sid
    except (OSError, json.JSONDecodeError):
        pass
    return None


def classify(cmdline: list[str]) -> str:
    """Return 'wrapper' | 'direct' | 'claude-x' | '' for a cmdline."""
    if not cmdline:
        return ""
    bin_ = cmdline[0]
    if bin_.endswith("/claude") or bin_ == "claude":
        return "direct"
    if bin_.endswith("/bun") or bin_ == "bun":
        if len(cmdline) >= 2 and cmdline[1].endswith("cli.js"):
            return "claude-x"
    if (bin_.endswith("/bash") or bin_ == "bash") and len(cmdline) >= 3:
        joined = " ".join(cmdline[2:])
        if "claude --resume" in joined or "claude-x --resume" in joined:
            return "wrapper"
    return ""


def parse_claude_args(cmdline: list[str], flavor: str) -> tuple[Optional[str], list[str]]:
    """Return (resume_uuid, extra_args) from a claude cmdline.

    extra_args excludes the binary, --resume <uuid>, and our default flags
    (which we re-emit unconditionally).
    """
    if flavor == "wrapper":
        m = RESUME_RE.search(" ".join(cmdline[2:]))
        return (m.group(1) if m else None), []

    if flavor == "direct":
        start = 1
    elif flavor == "claude-x":
        start = 2
    else:
        return None, []

    resume: Optional[str] = None
    extra: list[str] = []
    i = start
    while i < len(cmdline):
        arg = cmdline[i]
        if arg == "--resume" and i + 1 < len(cmdline):
            resume = cmdline[i + 1]
            i += 2
            continue
        if arg == "--append-system-prompt" and i + 1 < len(cmdline):
            extra.extend(normalize_append_prompt(cmdline[i + 1]))
            i += 2
            continue
        if arg in DROP_ARGS:
            i += 1
            continue
        if arg in DROP_ARGS_WITH_VALUE:
            i += 2
            continue
        extra.append(arg)
        i += 1
    return resume, extra


def find_claude_window_info(window: dict) -> Optional[dict]:
    """Scan window.foreground_processes and return claude metadata or None.

    Does NOT perform session-ID lookup — that happens in resolve_window so
    --resume IDs are claimed first and two windows can't grab the same ID.
    """
    cwd = window.get("cwd", HOME)
    fg = window.get("foreground_processes", [])

    # Prefer the direct claude / claude-x process (unambiguous cmdline)
    for p in fg:
        cmd = p.get("cmdline", [])
        flavor = classify(cmd)
        if flavor in ("direct", "claude-x"):
            resume, extra = parse_claude_args(cmd, flavor)
            return {
                "flavor": flavor,
                "resume": resume,
                "extra": extra,
                "pid": p.get("pid"),
                "cwd": cwd,
            }

    # Fallback: bash wrapper (has --resume embedded in the -lc string)
    for p in fg:
        cmd = p.get("cmdline", [])
        flavor = classify(cmd)
        if flavor == "wrapper":
            resume, extra = parse_claude_args(cmd, flavor)
            return {
                "flavor": flavor,
                "resume": resume,
                "extra": extra,
                "pid": p.get("pid"),
                "cwd": cwd,
            }

    return None


def resolve_window(window: dict) -> Optional[dict]:
    """Find a claude in a window and resolve its session ID.

    First tries --resume in cmdline (unambiguous). Falls back to
    ~/.claude/sessions/<pid>.json (canonical PID->sessionId map).
    """
    info = find_claude_window_info(window)
    if info is None:
        return None
    if not info.get("resume") and info.get("pid"):
        info["resume"] = lookup_active_session(info["pid"])
    return info


def extract_session_id(foreground_processes, pid=None):
    """Compat helper: session ID for a list of foreground processes.

    Returns the --resume ID from the cmdline, or the canonical session ID
    looked up via the PID map when available.
    """
    info = find_claude_window_info({"foreground_processes": foreground_processes})
    if info is None:
        return None
    if info.get("resume"):
        return info["resume"]
    if pid is None:
        pid = info.get("pid")
    if pid:
        return lookup_active_session(pid)
    return None


# ── Serialization ───────────────────────────────────────────────────

def build_launch(info: dict) -> str:
    """Build the launch line for a claude window."""
    flavor = info["flavor"]
    resume = info.get("resume")
    extra = info.get("extra", [])

    binary = CLAUDE_BIN
    if flavor == "claude-x" and CLAUDE_X_BIN and os.path.isfile(CLAUDE_X_BIN) and os.access(CLAUDE_X_BIN, os.X_OK):
        binary = CLAUDE_X_BIN

    parts: list[str] = [binary]
    if resume:
        parts.extend(["--resume", resume])
    parts.extend(extra)
    # Always re-emit our standard flags at the end
    parts.extend(DEFAULT_CLAUDE_FLAGS)

    cmd_str = shlex.join(parts)
    payload = f"sleep 2 && {cmd_str}; exec bash"
    return f"launch bash -lc {shlex.quote(payload)}"


def serialize(data: list[dict]) -> str:
    """Serialize kitty `ls` JSON into a kitty session config string."""
    codex_serializer = load_codex_serializer()
    out: list[str] = []
    first_tab = True

    for os_win in data:
        for tab in os_win.get("tabs", []):
            title = clean_directive(tab.get("title", "unnamed"), "unnamed")
            layout = clean_directive(tab.get("layout", ""), "")
            windows = tab.get("windows", [])
            if not windows:
                continue

            if first_tab:
                first_tab = False
            else:
                out.append(f"new_tab {shlex.quote(title)}")

            current_cwd = clean_directive(windows[0].get("cwd", HOME), HOME)
            out.append(f"cd {shlex.quote(current_cwd)}")
            if layout:
                out.append(f"layout {shlex.quote(layout)}")
            out.append(f"title {shlex.quote(title)}")

            for i, w in enumerate(windows):
                w_cwd = clean_directive(w.get("cwd", current_cwd), current_cwd)
                if i > 0 and w_cwd != current_cwd:
                    out.append(f"cd {shlex.quote(w_cwd)}")
                    current_cwd = w_cwd
                info = resolve_window(w)
                if info and info.get("resume"):
                    out.append(build_launch(info))
                elif codex_serializer is not None and hasattr(codex_serializer, "codex_info"):
                    codex = codex_serializer.codex_info(
                        w, codex_serializer.DEFAULT_DB, Path("/proc"), int(os.sysconf("SC_CLK_TCK"))
                    )
                    if codex:
                        out.append(codex_serializer.launch_line(*codex))
                    else:
                        out.append("launch bash --login")
                else:
                    out.append("launch bash --login")

            out.append("")

    return "\n".join(out) + "\n"


def build_session_config(kitty_state, claude_flags=""):
    """Build a Kitty session config string from live state.

    `claude_flags` (a space-separated string) overrides the standard flags
    re-emitted on every resume; empty means use DEFAULT_CLAUDE_FLAGS.
    """
    global DEFAULT_CLAUDE_FLAGS
    if claude_flags:
        DEFAULT_CLAUDE_FLAGS = claude_flags.split()
    return serialize(kitty_state).rstrip("\n")


def save(conf_path, socket_pattern="claude-projects-sock"):
    """Main save operation: query Kitty, write config atomically."""
    sock = find_kitty_socket(socket_pattern)
    if not sock:
        print(
            "ERROR: No Kitty socket found. Is Kitty running with listen_on?",
            file=sys.stderr,
        )
        return False

    try:
        state = get_kitty_state(sock)
    except (RuntimeError, json.JSONDecodeError) as e:
        print(f"ERROR: Could not read Kitty state: {e}", file=sys.stderr)
        return False

    config = serialize(state)

    if not config.strip():
        print("ERROR: No tabs found in Kitty state.", file=sys.stderr)
        return False

    conf_dir = os.path.dirname(conf_path)
    if conf_dir:
        os.makedirs(conf_dir, exist_ok=True)
    tmp_path = f"{conf_path}.tmp"
    with open(tmp_path, "w") as f:
        f.write(config)
    os.replace(tmp_path, conf_path)

    tab_count = config.count("new_tab") + 1
    print(f"Saved {tab_count} tabs to {conf_path}")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Save live Kitty tab state to a session config file."
    )
    parser.add_argument(
        "-o",
        "--output",
        default=os.path.expanduser("~/.config/kitty/claude-session.conf"),
        help="Output session config path (default: ~/.config/kitty/claude-session.conf)",
    )
    parser.add_argument(
        "-s",
        "--socket-pattern",
        default="claude-projects-sock",
        help="Socket name pattern to search for in /tmp (default: claude-projects-sock)",
    )
    parser.add_argument(
        "--claude-flags",
        default="",
        help="Space-separated flags to pass to claude on resume "
        "(default: $SAVE_KITTY_CLAUDE_FLAGS or "
        "'--dangerously-skip-permissions --effort max --verbose')",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read Kitty JSON from stdin instead of querying socket",
    )

    args = parser.parse_args()

    if args.stdin:
        state = json.load(sys.stdin)
        config = build_session_config(state, args.claude_flags)
        if config.strip():
            out_dir = os.path.dirname(args.output)
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            with open(args.output, "w") as f:
                f.write(config)
            tab_count = config.count("new_tab") + 1
            print(f"Saved {tab_count} tabs to {args.output}")
        else:
            print("ERROR: No tabs found.", file=sys.stderr)
            sys.exit(1)
    else:
        if args.claude_flags:
            global DEFAULT_CLAUDE_FLAGS
            DEFAULT_CLAUDE_FLAGS = args.claude_flags.split()
        if not save(args.output, args.socket_pattern):
            sys.exit(1)


if __name__ == "__main__":
    main()
