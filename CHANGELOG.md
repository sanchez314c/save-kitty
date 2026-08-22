# Changelog

All notable changes to save-kitty will be documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] - 2026-05-04

### Added
- Core tab state capture via Kitty remote control socket (`save-tabs.py`)
- CLI with save/launch/status commands (`relaunch-sessions.sh`)
- Alphabetical tab sorting with pipe-prefix priority (`sort-tabs.sh`)
- Systemd user timer for 5-minute auto-save
- GNOME autostart entry for session restore on login
- Installer and uninstaller scripts
- Unit test suite with pytest
- GitHub Actions CI (Python 3.10/3.11/3.12 + shellcheck)
- Claude Code session ID extraction from running processes
- Environment variable configuration for all paths and patterns
