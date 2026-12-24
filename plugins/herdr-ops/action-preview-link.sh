#!/usr/bin/env bash
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="${HERDR_OPS_CONFIG_PY:-$SCRIPT_DIR/../../scripts/ops_config.py}"
[[ -f "$OPS_CONFIG" ]] || OPS_CONFIG="$HOME/.config/herdr/scripts/ops_config.py"

url="${1:-${HERDR_PLUGIN_CLICKED_URL:-}}"
if [[ -z "$url" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  url=$(python3 -c 'import json,os; print(json.loads(os.environ["HERDR_PLUGIN_CONTEXT_JSON"]).get("clicked_url") or "")')
fi

python3 -B "$OPS_CONFIG" match-url "$url" || exit 1

plugin_id=$(python3 -B "$OPS_CONFIG" get plugin_id 2>/dev/null || echo "herdr.ops")
export HERDR_PLUGIN_ID="$plugin_id" HERDR_PLUGIN_CLICKED_URL="$url"
export HERDR_PLUGIN_STATE_DIR="$HOME/.config/herdr/cache/ghzinga"
if [[ -z "${HERDR_SOCKET_PATH:-}" ]]; then
  if [[ -n "${HERDR_SESSION:-}" && "$HERDR_SESSION" != default ]]; then
    export HERDR_SOCKET_PATH="$HOME/.config/herdr/sessions/$HERDR_SESSION/herdr.sock"
  else
    export HERDR_SOCKET_PATH="$HOME/.config/herdr/herdr.sock"
  fi
fi
if [[ -n "${HERDR_PANE_ID:-}" ]] && command -v gzg >/dev/null && gzg herdr-plugin open; then
  exit 0
fi
"$HERDR_BIN" plugin pane open --plugin "$plugin_id" --entrypoint link-preview --env "HERDR_PLUGIN_CLICKED_URL=$url" --focus
