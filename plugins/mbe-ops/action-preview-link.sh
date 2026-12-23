#!/usr/bin/env bash
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
url="${1:-${HERDR_PLUGIN_CLICKED_URL:-}}"
if [[ -z "$url" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  url=$(python3 -c 'import json,os; print(json.loads(os.environ["HERDR_PLUGIN_CONTEXT_JSON"]).get("clicked_url") or "")')
fi
[[ "$url" =~ ^https://github\.com/mattbutlerengineering/(mattbutlerengineering|skills|status)/(issues|pull)/[0-9]+([/?#].*)?$ ]] || exit 1
export HERDR_PLUGIN_ID=mbe.ops HERDR_PLUGIN_CLICKED_URL="$url"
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
"$HERDR_BIN" plugin pane open --plugin mbe.ops --entrypoint link-preview --env "HERDR_PLUGIN_CLICKED_URL=$url" --focus
