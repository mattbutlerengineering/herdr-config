#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"

target="${1:-${HERDR_ACTIVE_PANE_CWD:-}}"
if [[ -z "$target" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  target=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); p=d.get("focused_pane") or {}; print(p.get("cwd") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
fi
[[ -z "$target" ]] && target="$PWD"

if [[ ! -d "$target" ]]; then
  "$HERDR_BIN" notification show --title "Open in editor" --body "No local directory found: $target" >/dev/null 2>&1 || true
  exit 1
fi

root=$(git -C "$target" rev-parse --show-toplevel 2>/dev/null || echo "$target")
editor_cmd="${HERDR_EDITOR:-${VISUAL:-${EDITOR:-code}}}"
editor_bin=$(printf '%s' "$editor_cmd" | awk '{print $1}')

if ! command -v "$editor_bin" >/dev/null 2>&1; then
  "$HERDR_BIN" notification show --title "Open in editor" --body "Editor not found in PATH: $editor_bin (set HERDR_EDITOR)." >/dev/null 2>&1 || true
  exit 1
fi

"$editor_bin" "$root" >/dev/null 2>&1 &
exit 0
