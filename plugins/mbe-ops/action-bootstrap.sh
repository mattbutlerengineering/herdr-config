#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
cwd="${HERDR_ACTIVE_PANE_CWD:-$PWD}"

if [[ -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" && -z "${HERDR_ACTIVE_PANE_CWD:-}" ]]; then
  ctx_cwd=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); p=d.get("focused_pane") or {}; print(p.get("cwd") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
  [[ -n "$ctx_cwd" ]] && cwd="$ctx_cwd"
fi

root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || echo "")
remote=$(git -C "$root" remote get-url origin 2>/dev/null || echo "")

if [[ "$remote" != *mattbutlerengineering/mattbutlerengineering* && "$root" != *mattbutlerengineering* && "$root" != *overnight-worktrees* ]]; then
  "$HERDR_BIN" notification show --title "MBE bootstrap" --body "Current workspace is not a mattbutlerengineering checkout." >/dev/null 2>&1 || true
  exit 0
fi

if [[ -n "${HERDR_PANE_ID:-}" ]]; then
  new_pane=$("$HERDR_BIN" pane split --pane "$HERDR_PANE_ID" --direction down --cwd "$root" --no-focus 2>/dev/null | jq -r '.result.pane.pane_id // empty' 2>/dev/null || echo "")
  if [[ -n "$new_pane" ]]; then
    "$HERDR_BIN" pane run "$new_pane" "pnpm bootstrap:worktree" >/dev/null 2>&1 || true
    exit 0
  fi
fi

(cd "$root" && pnpm bootstrap:worktree)
exit 0
