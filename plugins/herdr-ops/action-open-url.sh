#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="${HERDR_OPS_CONFIG_PY:-$HOME/.config/herdr/scripts/ops_config.py}"
[[ -f "$OPS_CONFIG" ]] || OPS_CONFIG="$SCRIPT_DIR/../../scripts/ops_config.py"

target="${1:-}"
if [[ -z "$target" ]]; then
  exit 0
fi

if [[ "$target" == https://* || "$target" == http://* ]]; then
  url="$target"
else
  url=$(python3 -B "$OPS_CONFIG" get "custom_urls.$target" 2>/dev/null || echo "")
fi

if [[ -n "$url" ]]; then
  open "$url" >/dev/null 2>&1 || true
else
  "$HERDR_BIN" notification show --title "Herdr Ops" --body "No URL configured for '$target' in ops-config.json." >/dev/null 2>&1 || true
fi
exit 0
