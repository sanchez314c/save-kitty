#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  save-kitty: Run from source (dev/CI)
#  Creates venv if missing, installs test deps, runs tests
# ═══════════════════════════════════════════════════════════════

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

if [ ! -d "$VENV_DIR" ]; then
    echo "Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"

pip install --quiet --upgrade pip
pip install --quiet pytest

echo "Running tests..."
python -m pytest tests/ -v

echo ""
echo "All tests passed. Scripts are in src/"
echo "  src/save-tabs.py           — core tab capture"
echo "  src/relaunch-sessions.sh   — CLI (save/launch/status)"
echo "  src/sort-tabs.sh           — tab sorting"
