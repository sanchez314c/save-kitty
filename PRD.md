# Product Requirements Document: save-kitty

## Overview

**save-kitty** is a persistent tab session manager for the Kitty terminal emulator. It captures live tab state (titles, working directories, and Claude Code session IDs) via Kitty's remote control protocol and restores them on next launch.

## Problem Statement

Kitty terminal does not persist tab state across sessions. Closing the window, crashing, or rebooting loses all open tabs. For workflows involving multiple Claude Code sessions across tabs, this means losing both the terminal layout and the ability to resume AI sessions.

## Solution

A timer-driven background service that polls the running Kitty instance every 5 minutes, captures its complete tab state via the Unix socket remote control interface, and writes a session config file that Kitty can load on next launch to restore the exact tab layout.

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    save-kitty                            │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  ┌───────────────┐    ┌──────────────────────────────┐  │
│  │ systemd timer │───▶│ relaunch-sessions.sh save    │  │
│  │ (5 min)       │    └──────────────┬───────────────┘  │
│  └───────────────┘                   │                  │
│                                      ▼                  │
│  ┌───────────────┐    ┌──────────────────────────────┐  │
│  │ Kitty socket  │◀───│ save-tabs.py                 │  │
│  │ (unix:/tmp/)  │    │   • kitty @ ls               │  │
│  └───────────────┘    │   • extract session IDs      │  │
│                       │   • write session config     │  │
│                       └──────────────┬───────────────┘  │
│                                      │                  │
│                                      ▼                  │
│  ┌───────────────┐    ┌──────────────────────────────┐  │
│  │ GNOME auto-   │───▶│ relaunch-sessions.sh launch  │  │
│  │ start (.dsk)  │    │   • kitty --session conf     │  │
│  └───────────────┘    └──────────────────────────────┘  │
│                                                         │
│  ┌───────────────┐    ┌──────────────────────────────┐  │
│  │ Keybinding    │───▶│ sort-tabs.sh                 │  │
│  │ Ctrl+Super+S  │    │   • pipe-prefix first        │  │
│  └───────────────┘    │   • then alphabetical        │  │
│                       └──────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```

## Stack

| Component | Technology |
|-----------|-----------|
| Core logic | Python 3.10+ (save-tabs.py) |
| CLI/launch | Bash (relaunch-sessions.sh) |
| Tab sorting | Bash + inline Python (sort-tabs.sh) |
| Auto-save | systemd user timer (5 min interval) |
| Auto-launch | XDG autostart (.desktop) |
| Tests | pytest (unittest-style) |
| CI | GitHub Actions (Python 3.10/3.11/3.12 + shellcheck) |
| License | MIT |

## Components

### save-tabs.py (Core)
- Discovers Kitty socket in `/tmp` by name pattern
- Queries `kitty @ ls` for full window/tab/process state (JSON)
- Extracts Claude Code `--resume <session-id>` from foreground processes
- Handles both direct binary invocation and bash wrapper commands
- Generates Kitty session config format (new_tab/cd/title/launch directives)
- Supports stdin mode for piped JSON and socket mode for live query

### relaunch-sessions.sh (CLI)
- Three subcommands: `save`, `launch`, `status`
- Environment variable configuration (SAVE_KITTY_CONF, SAVE_KITTY_SOCK_PATTERN, etc.)
- On launch: kills existing instance group, starts fresh Kitty with saved session config
- On status: shows socket state, live/saved tab counts, timer status, save age

### sort-tabs.sh (Utility)
- Sorts Kitty tabs in-place via remote control
- Pipe-prefixed tabs (`|NAME|`) sort to front
- Remaining tabs sort alphabetically, case-insensitive
- Triggered by keybinding (Ctrl+Super+S)

### systemd timer
- User-level timer, 5 min interval, 30s accuracy
- Starts 60s after boot
- Runs oneshot service that calls `relaunch-sessions.sh save`

### GNOME autostart
- Runs `relaunch-sessions.sh launch` on login with 5s delay
- Restores previous tab state automatically

## Configuration

All via environment variables with sensible defaults:

| Variable | Default | Purpose |
|----------|---------|---------|
| SAVE_KITTY_CONF | ~/.config/kitty/claude-session.conf | Session config output path |
| SAVE_KITTY_SOCK_DIR | /tmp | Socket search directory |
| SAVE_KITTY_SOCK_PATTERN | claude-projects-sock | Socket name pattern |
| SAVE_KITTY_INSTANCE | claude-projects-session | Kitty instance group |
| SAVE_KITTY_CLAUDE_FLAGS | --dangerously-skip-permissions --effort max --verbose | Claude resume flags |

## Requirements

- Kitty terminal 0.32.2+
- Python 3.10+
- Kitty launched with `allow_remote_control=yes` and `listen_on=unix:/tmp/claude-projects-sock`
- systemd user session (for timer)
- GNOME or XDG-compatible desktop (for autostart)
- Claude Code (optional, for session resume)

## Installation

Single script (`install.sh`) copies scripts to `~/bin/`, installs systemd units, enables timer, adds autostart entry. Paired uninstaller (`uninstall.sh`) reverses all changes.

## Test Coverage

- Unit tests for session ID extraction (direct binary, bash wrapper, MCP ignored, empty)
- Unit tests for session config generation (titles, cwd, new_tab logic, flags, edge cases)
- Socket discovery failure case
- CI runs on Python 3.10/3.11/3.12 with shellcheck for bash scripts

## Scope Boundaries

- Does NOT manage Kitty configuration beyond session restore
- Does NOT interact with Claude Code API, only reads process arguments
- Does NOT persist scroll history or terminal output
- Single-instance model (one Kitty instance group per socket pattern)
