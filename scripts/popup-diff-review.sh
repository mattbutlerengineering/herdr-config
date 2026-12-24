#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
target="${1:-${HERDR_ACTIVE_PANE_CWD:-$PWD}}"
exec python3 -B "$(dirname "$0")/ops_diff.py" "$target"
