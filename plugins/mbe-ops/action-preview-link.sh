#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
url="${HERDR_PLUGIN_CLICKED_URL:-}"

if [[ -z "$url" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  url=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("clicked_url") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
fi

if [[ -n "${HERDR_PLUGIN_STATE_DIR:-}" && -n "$url" ]]; then
  mkdir -p "$HERDR_PLUGIN_STATE_DIR"
  printf '%s' "$url" > "$HERDR_PLUGIN_STATE_DIR/last-clicked-url"
fi

"$HERDR_BIN" plugin pane open --plugin mbe.ops --entrypoint link-preview --env "HERDR_PLUGIN_CLICKED_URL=$url" --focus >/dev/null 2>&1 || true
exit 0
