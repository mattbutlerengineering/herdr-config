#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
SYNC_SCRIPT="/Users/mbutler/.config/herdr/scripts/sync-workspace-meta.sh"
ACMM_SCRIPT="/Users/mbutler/github/mattbutlerengineering/plugins/acmm/scripts/audit.js"

GOLD=$'\033[38;2;212;162;58m'
MUTED=$'\033[38;2;168;164;157m'
TEXT=$'\033[38;2;237;234;229m'
RESET=$'\033[0m'
BOLD=$'\033[1m'

render() {
  clear
  local snap mbe_prs skills_prs ready_issues
  snap=$("$HERDR_BIN" api snapshot 2>/dev/null || echo '{}')
  mbe_prs=$(gh pr list -R mattbutlerengineering/mattbutlerengineering --state open --limit 8 --json number,title,statusCheckRollup 2>/dev/null || echo '[]')
  skills_prs=$(gh pr list -R mattbutlerengineering/skills --state open --limit 5 --json number,title,statusCheckRollup 2>/dev/null || echo '[]')
  ready_issues=$(gh issue list -R mattbutlerengineering/mattbutlerengineering --label ready --state open --limit 8 --json number,title 2>/dev/null || echo '[]')

  python3 - "$snap" "$mbe_prs" "$skills_prs" "$ready_issues" <<'PY'
import json, subprocess, sys

snap_raw, mbe_prs_raw, skills_prs_raw, ready_raw = sys.argv[1:5]

RESET = "\033[0m"
BOLD = "\033[1m"
GOLD = "\033[38;2;212;162;58m"
VERDIGRIS = "\033[38;2;92;196;180m"
PLUM = "\033[38;2;213;138;196m"
SUCCESS = "\033[38;2;154;170;76m"
WARNING = "\033[38;2;212;160;48m"
ERROR = "\033[38;2;226;105;90m"
TEXT = "\033[38;2;237;234;229m"
MUTED = "\033[38;2;168;164;157m"

def load(s, default):
    try:
        return json.loads(s)
    except Exception:
        return default

def git_branch(cwd):
    if not cwd:
        return ""
    try:
        r = subprocess.run(["git", "-C", cwd, "branch", "--show-current"], capture_output=True, text=True, timeout=2)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""

def ci_status(pr):
    rollup = pr.get("statusCheckRollup") or []
    for item in rollup:
        name = item.get("name") or item.get("context") or ""
        if name == "CI Gate":
            val = item.get("conclusion") or item.get("state") or item.get("status") or ""
            return val.upper()
    if any((i.get("conclusion") or i.get("state") or "").upper() in ("FAILURE", "ERROR") for i in rollup):
        return "FAILURE"
    if any((i.get("status") or "").upper() == "IN_PROGRESS" for i in rollup):
        return "PENDING"
    return "—"

snap = load(snap_raw, {}).get("result", {}).get("snapshot", {})
ws_labels = {w.get("workspace_id"): w.get("label", "") for w in snap.get("workspaces", [])}
agents = snap.get("agents", [])

print()
print(f"  {GOLD}{BOLD}MBE OPS · LANES, PRS & READY QUEUE{RESET}")
print(f"  {MUTED}{'─' * 80}{RESET}")
print(f"  {VERDIGRIS}{BOLD}LIVE HERDR AGENTS ({len(agents)}){RESET}")
if not agents:
    print(f"  {MUTED}No active coding agents detected.{RESET}")
else:
    sym_map = {
        "working": (GOLD, "●"),
        "blocked": (ERROR, "!"),
        "done": (SUCCESS, "✓"),
        "idle": (MUTED, "○"),
    }
    for a in agents:
        st = a.get("agent_status", "unknown")
        col, sym = sym_map.get(st, (MUTED, "?"))
        name = (a.get("name") or a.get("pane_id") or "?")[:18]
        ws = ws_labels.get(a.get("workspace_id"), "")[:22]
        kind = (a.get("agent") or "?")[:8]
        br = git_branch(a.get("cwd", ""))[:26]
        print(f"  {col}{sym}{RESET} {TEXT}{name:<18}{RESET} {MUTED}{ws:<22}{RESET} {PLUM}{kind:<8}{RESET} {MUTED}{br}{RESET}")

print()
print(f"  {GOLD}{BOLD}OPEN PRS{RESET}")
print(f"  {MUTED}{'─' * 80}{RESET}")
mbe_prs = load(mbe_prs_raw, [])
skills_prs = load(skills_prs_raw, [])
all_prs = [("mbe", p) for p in mbe_prs] + [("skills", p) for p in skills_prs]
if not all_prs:
    print(f"  {MUTED}No open PRs in mattbutlerengineering or skills.{RESET}")
else:
    for repo, pr in all_prs:
        num = pr.get("number", "?")
        title = (pr.get("title") or "")[:48]
        ci = ci_status(pr)
        ci_col = SUCCESS if ci == "SUCCESS" else (ERROR if ci in ("FAILURE", "ERROR") else WARNING)
        print(f"  {MUTED}{repo:<6}{RESET} {GOLD}#{num:<5}{RESET} {TEXT}{title:<49}{RESET} {ci_col}{ci}{RESET}")

print()
print(f"  {PLUM}{BOLD}READY QUEUE (mattbutlerengineering){RESET}")
print(f"  {MUTED}{'─' * 80}{RESET}")
ready = load(ready_raw, [])
if not ready:
    print(f"  {MUTED}No open ready issues.{RESET}")
else:
    for iss in ready[:8]:
        num = iss.get("number", "?")
        title = (iss.get("title") or "")[:68]
        print(f"  {GOLD}#{num:<6}{RESET} {TEXT}{title}{RESET}")

print()
print(f"  {MUTED}{'─' * 80}{RESET}")
print(f"  {GOLD}[r]{RESET}{TEXT} refresh   {GOLD}[m]{RESET}{TEXT} sync sidebar meta   {GOLD}[a]{RESET}{TEXT} acmm trend   {GOLD}[q/Esc]{RESET}{TEXT} close{RESET}")
PY
}

wait_key() {
  echo
  printf "  %sPress any key to return...%s" "$MUTED" "$RESET"
  IFS= read -rsn1 _ || true
}

while true; do
  render
  IFS= read -rsn1 key || exit 0
  case "$key" in
    r|R) continue ;;
    m|M)
      echo
      printf "  %sSyncing sidebar metadata...%s\n" "$GOLD" "$RESET"
      "$SYNC_SCRIPT" || true
      printf "  %sDone.%s\n" "$TEXT" "$RESET"
      sleep 1
      ;;
    a|A)
      clear
      echo "  ${GOLD}${BOLD}ACMM TREND · mattbutlerengineering${RESET}"
      echo "  ${MUTED}────────────────────────────────────────────────────────────────────────────────${RESET}"
      (cd /Users/mbutler/github/mattbutlerengineering && node "$ACMM_SCRIPT" --trend) || true
      wait_key
      ;;
    q|Q|$'\x1b') exit 0 ;;
  esac
done
