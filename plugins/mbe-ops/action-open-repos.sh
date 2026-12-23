#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"

existing=$("$HERDR_BIN" workspace list 2>/dev/null || echo '{}')
has_label() {
  printf '%s' "$existing" | jq -e --arg lbl "$1" '.result.workspaces[]? | select(.label == $lbl)' >/dev/null 2>&1
}

ensure_ws() {
  local label="$1" dir="$2"
  if [[ ! -d "$dir" ]]; then
    "$HERDR_BIN" notification show --title "MBE Ops" --body "Repo not cloned locally: $dir" >/dev/null 2>&1 || true
    return
  fi
  if ! has_label "$label"; then
    "$HERDR_BIN" workspace create --cwd "$dir" --label "$label" --no-focus >/dev/null 2>&1 || true
  fi
}

ensure_ws "mattbutlerengineering" "/Users/mbutler/github/mattbutlerengineering"
ensure_ws "skills" "/Users/mbutler/github/skills"
ensure_ws "status" "/Users/mbutler/github/status"

/Users/mbutler/.config/herdr/scripts/sync-workspace-meta.sh || true
exit 0
