#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"

python3 -B "$HOME/.config/herdr/scripts/ops_collect.py" inventory || true

wt_path=""
if [[ -n "${HERDR_PLUGIN_EVENT_JSON:-}" ]]; then
  wt_path=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d.get("worktree_path") or d.get("path") or d.get("cwd") or "")' "$HERDR_PLUGIN_EVENT_JSON" 2>/dev/null || echo "")
fi

if [[ -z "$wt_path" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  wt_path=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); w=d.get("worktree") or {}; print(w.get("path") or w.get("cwd") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
fi

if [[ "$wt_path" == *mattbutlerengineering* || "$wt_path" == *overnight-worktrees* ]]; then
  "$HERDR_BIN" notification show --title "MBE worktree created" --body "Run pnpm bootstrap:worktree (or plugin action bootstrap-worktree) before typechecking." >/dev/null 2>&1 || true
fi
exit 0
