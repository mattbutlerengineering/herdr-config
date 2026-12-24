#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="${HERDR_OPS_CONFIG_PY:-$HOME/.config/herdr/scripts/ops_config.py}"
[[ -f "$OPS_CONFIG" ]] || OPS_CONFIG="$SCRIPT_DIR/../../scripts/ops_config.py"

cwd="${HERDR_ACTIVE_PANE_CWD:-$PWD}"
if [[ -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" && -z "${HERDR_ACTIVE_PANE_CWD:-}" ]]; then
  ctx_cwd=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); p=d.get("focused_pane") or {}; print(p.get("cwd") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
  [[ -n "$ctx_cwd" ]] && cwd="$ctx_cwd"
fi

root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || echo "$cwd")
cmd=$(python3 -B "$OPS_CONFIG" repo-field "$root" bootstrap_cmd 2>/dev/null || echo "")

if [[ -z "$cmd" ]]; then
  "$HERDR_BIN" notification show --title "Worktree bootstrap" --body "No bootstrap_cmd configured for $root in ops-config.json." >/dev/null 2>&1 || true
  exit 0
fi

if [[ -n "${HERDR_PANE_ID:-}" ]]; then
  new_pane=$("$HERDR_BIN" pane split --pane "$HERDR_PANE_ID" --direction down --cwd "$root" --no-focus 2>/dev/null | jq -r '.result.pane.pane_id // empty' 2>/dev/null || echo "")
  if [[ -n "$new_pane" ]]; then
    "$HERDR_BIN" pane run "$new_pane" "$cmd" >/dev/null 2>&1 || true
    exit 0
  fi
fi

(cd "$root" && bash -lc "$cmd")
exit 0
