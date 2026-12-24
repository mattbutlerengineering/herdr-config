#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="${HERDR_OPS_CONFIG_PY:-$HOME/.config/herdr/scripts/ops_config.py}"
[[ -f "$OPS_CONFIG" ]] || OPS_CONFIG="$SCRIPT_DIR/../../scripts/ops_config.py"
OPS_WORKTREE="${HERDR_OPS_WORKTREE_PY:-$HOME/.config/herdr/scripts/ops_worktree.py}"
[[ -f "$OPS_WORKTREE" ]] || OPS_WORKTREE="$SCRIPT_DIR/../../scripts/ops_worktree.py"

python3 -B "$HOME/.config/herdr/scripts/ops_collect.py" inventory || true

wt_path=""
if [[ -n "${HERDR_PLUGIN_EVENT_JSON:-}" ]]; then
  wt_path=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d.get("worktree_path") or d.get("path") or d.get("cwd") or "")' "$HERDR_PLUGIN_EVENT_JSON" 2>/dev/null || echo "")
fi

if [[ -z "$wt_path" && -n "${HERDR_PLUGIN_CONTEXT_JSON:-}" ]]; then
  wt_path=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); w=d.get("worktree") or {}; print(w.get("path") or w.get("cwd") or "")' "$HERDR_PLUGIN_CONTEXT_JSON" 2>/dev/null || echo "")
fi

if [[ -n "$wt_path" && -d "$wt_path" ]]; then
  cache_dir="$HOME/.config/herdr/cache"
  mkdir -p "$cache_dir"
  wt_hash=$(python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest()[:12])' "$wt_path")
  log_file="$cache_dir/bootstrap-${wt_hash}.log"
  lock_file="$cache_dir/bootstrap-${wt_hash}.lock"

  if [[ "${HERDR_AUTO_SEED_WORKTREE:-1}" == "1" && -f "$OPS_WORKTREE" ]]; then
    python3 -B "$OPS_WORKTREE" seed "$wt_path" >>"$log_file" 2>&1 || true
  fi

  cmd=$(python3 -B "$OPS_CONFIG" repo-field "$wt_path" bootstrap_cmd 2>/dev/null || echo "")
  if [[ -n "$cmd" ]]; then
    if [[ "${HERDR_AUTO_BOOTSTRAP:-1}" == "1" ]]; then
      "$HERDR_BIN" notification show --title "Worktree bootstrap" --body "Starting bootstrap for $wt_path (log: bootstrap-${wt_hash}.log)." >/dev/null 2>&1 || true
      (
        if python3 - "$lock_file" "$cmd" "$wt_path" >"$log_file" 2>&1 <<'PY'
import fcntl, subprocess, sys
lock_path, cmd, cwd = sys.argv[1:4]
with open(lock_path, 'a') as fh:
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(0)
    raise SystemExit(subprocess.call(['bash', '-lc', cmd], cwd=cwd))
PY
        then
          "$HERDR_BIN" notification show --title "Worktree bootstrap" --body "Completed bootstrap for $wt_path." >/dev/null 2>&1 || true
        else
          "$HERDR_BIN" notification show --title "Worktree bootstrap failed" --body "Bootstrap failed for $wt_path — see $log_file." >/dev/null 2>&1 || true
        fi
      ) >/dev/null 2>&1 &
    fi
  fi
fi
exit 0
