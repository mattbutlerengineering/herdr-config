#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
target="${1:-${HERDR_ACTIVE_PANE_CWD:-$PWD}}"
tool="${HERDR_DIFF_TOOL:-auto}"
if [[ "$tool" == "revdiff" ]] || { [[ "$tool" == "auto" ]] && command -v revdiff >/dev/null 2>&1; }; then
  cd "$target" && exec revdiff
fi
exec python3 -B "$(dirname "$0")/ops_diff.py" "$target"
