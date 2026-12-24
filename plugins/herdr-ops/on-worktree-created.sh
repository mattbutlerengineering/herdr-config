#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="${HERDR_OPS_CONFIG_PY:-$HOME/.config/herdr/scripts/ops_config.py}"
[[ -f "$OPS_CONFIG" ]] || OPS_CONFIG="$SCRIPT_DIR/../../scripts/ops_config.py"

python3 -B "$HOME/.config/herdr/scripts/ops_collect.py" inventory || true

wt_path=""
if [[ -n "${HERDR_PLUGIN_EVENT_JSON:-}" ]]; then
  wt_path=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d.get("worktree_path") or d.get("path") or d.get("cwd") or "")' "$HERDR_PLUGIN_EVENT_JSON" 2>/dev/null || echo "")
fi

if [[ -z "$wt_path" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  wt_path=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); w=d.get("worktree") or {}; print(w.get("path") or w.get("cwd") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
fi

if [[ -n "$wt_path" ]]; then
  cmd=$(python3 -B "$OPS_CONFIG" repo-field "$wt_path" bootstrap_cmd 2>/dev/null || echo "")
  if [[ -n "$cmd" ]]; then
    "$HERDR_BIN" notification show --title "Worktree created" --body "Run bootstrap action ($cmd) for $wt_path." >/dev/null 2>&1 || true
  fi
fi
exit 0
