#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="${HERDR_OPS_CONFIG_PY:-$HOME/.config/herdr/scripts/ops_config.py}"
[[ -f "$OPS_CONFIG" ]] || OPS_CONFIG="$SCRIPT_DIR/../../scripts/ops_config.py"

existing=$("$HERDR_BIN" workspace list 2>/dev/null || echo '{}')
has_label() {
  printf '%s' "$existing" | jq -e --arg lbl "$1" '.result.workspaces[]? | select(.label == $lbl)' >/dev/null 2>&1
}

repos_json=$(python3 -B "$OPS_CONFIG" repos-json 2>/dev/null || echo '[]')
count=$(printf '%s' "$repos_json" | jq 'length' 2>/dev/null || echo 0)
if [[ "$count" -eq 0 ]]; then
  "$HERDR_BIN" notification show --title "Herdr Ops" --body "No repos configured in ops-config.json." >/dev/null 2>&1 || true
  exit 0
fi

printf '%s' "$repos_json" | jq -r '.[] | [.alias, .local_path] | @tsv' | while IFS=$'\t' read -r label dir; do
  [[ -z "$dir" ]] && continue
  if [[ ! -d "$dir" ]]; then
    "$HERDR_BIN" notification show --title "Herdr Ops" --body "Repo not cloned locally: $dir" >/dev/null 2>&1 || true
    continue
  fi
  if ! has_label "$label"; then
    "$HERDR_BIN" workspace create --cwd "$dir" --label "$label" --no-focus >/dev/null 2>&1 || true
  fi
done

"$HOME/.config/herdr/scripts/sync-workspace-meta.sh" || true
exit 0
