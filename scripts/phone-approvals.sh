#!/usr/bin/env bash
set -eu
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="$SCRIPT_DIR/ops_config.py"
NAME=$(python3 -B "$OPS_CONFIG" get approvals_name 2>/dev/null || echo "herdr-approvals")
TITLE=$(python3 -B "$OPS_CONFIG" get approvals_title 2>/dev/null || echo "Herdr Approvals")
if [[ "${1:-}" == --start ]]; then
  if hc get "$NAME" --json 2>/dev/null | jq -e '.state == "live"' >/dev/null; then
    echo "$TITLE already running"
    exit 0
  fi
  exec hc run --bg --no-parent --no-notify --name "$NAME" --label "where=$TITLE" --cwd "$HOME/.config/herdr" -- bash "$HOME/.config/herdr/scripts/phone-approvals.sh"
fi
exec python3 -B "$SCRIPT_DIR/ops_phone.py"
