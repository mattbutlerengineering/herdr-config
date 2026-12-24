#!/usr/bin/env bash
set -eu
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ "${1:-}" == --start ]]; then
  if hc get mbe-approvals --json 2>/dev/null | jq -e '.state == "live"' >/dev/null; then
    echo 'MBE Approvals already running'
    exit 0
  fi
  exec hc run --bg --no-parent --no-notify --name mbe-approvals --label 'where=MBE Approvals' --cwd "$HOME/.config/herdr" -- bash "$HOME/.config/herdr/scripts/phone-approvals.sh"
fi
exec python3 -B "$(dirname "$0")/ops_phone.py"
