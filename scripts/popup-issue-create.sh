#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
target="${1:-${HERDR_ACTIVE_PANE_CWD:-$PWD}}"
python3 -B "$(dirname "$0")/ops_issue_create.py" "$target"
rc=$?
printf '\n--- exit %s (press Enter to close) ---\n' "$rc"
read -r _ || true
exit "$rc"
