#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HOME/.config/herdr/scripts/ops_layouts.py"
[[ -f "$PY" ]] || PY="$SCRIPT_DIR/../../scripts/ops_layouts.py"
exec python3 -B "$PY" --delegate
