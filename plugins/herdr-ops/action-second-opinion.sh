#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HOME/.config/herdr/scripts/ops_second_opinion.py"
[[ -f "$PY" ]] || PY="$SCRIPT_DIR/../../scripts/ops_second_opinion.py"
exec python3 -B "$PY" "${1:-}" "${2:-}" "${3:-}"
