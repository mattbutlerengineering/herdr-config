#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="$SCRIPT_DIR/ops_config.py"

GOLD=$'\033[38;2;212;162;58m'
VERDIGRIS=$'\033[38;2;92;196;180m'
TEXT=$'\033[38;2;237;234;229m'
MUTED=$'\033[38;2;168;164;157m'
RESET=$'\033[0m'
BOLD=$'\033[1m'

TOOLS_ROOT=$(python3 -B "$OPS_CONFIG" get pipeline.tools_root 2>/dev/null || echo "")
ASSEMBLY_URL=$(python3 -B "$OPS_CONFIG" get pipeline.assembly_url 2>/dev/null || echo "")
DEFAULT_REPO=$(python3 -B "$OPS_CONFIG" get pipeline.default_repo 2>/dev/null || echo "")

if [[ -z "$TOOLS_ROOT" ]]; then
  clear
  echo
  echo "  ${GOLD}${BOLD}PIPELINE${RESET}"
  echo "  ${MUTED}No pipeline configured in ops-config.json (set pipeline.tools_root).${RESET}"
  echo
  printf "  %sPress any key to close...%s" "$TEXT" "$RESET"
  IFS= read -rsn1 _ || true
  exit 0
fi

TOOLS_ROOT="${TOOLS_ROOT/#\~/$HOME}"
DEFAULT_REPO="${DEFAULT_REPO/#\~/$HOME}"
PIPELINE_PY="$TOOLS_ROOT/tools/pipeline.py"
DOCTOR_PY="$TOOLS_ROOT/tools/doctor.py"
KB_PY="$TOOLS_ROOT/tools/kb.py"

target="${HERDR_ACTIVE_PANE_CWD:-$DEFAULT_REPO}"
if [[ -d "$target" ]]; then
  git_root=$(git -C "$target" rev-parse --show-toplevel 2>/dev/null || echo "")
  if [[ -n "$git_root" ]]; then
    target="$git_root"
  fi
fi
if [[ ! -d "$target/docs" && -n "$DEFAULT_REPO" && -d "$DEFAULT_REPO" ]]; then
  target="$DEFAULT_REPO"
fi

render() {
  clear
  local raw
  raw=$(python3 "$PIPELINE_PY" orient "$target" --json 2>/dev/null || echo '{}')
  python3 - "$target" "$raw" "$TOOLS_ROOT" "$ASSEMBLY_URL" <<'PY'
import json, sys

target, raw, tools_root, assembly_url = sys.argv[1:5]

RESET = "\033[0m"
BOLD = "\033[1m"
GOLD = "\033[38;2;212;162;58m"
VERDIGRIS = "\033[38;2;92;196;180m"
PLUM = "\033[38;2;213;138;196m"
SUCCESS = "\033[38;2;154;170;76m"
TEXT = "\033[38;2;237;234;229m"
MUTED = "\033[38;2;168;164;157m"

try:
    data = json.loads(raw)
except Exception:
    data = {}

repo = data.get("repo") or target.rsplit("/", 1)[-1]
runs = data.get("runs", [])

print()
print(f"  {GOLD}{BOLD}PIPELINE · {repo}{RESET}")
print(f"  {MUTED}{target}{RESET}")
print(f"  {MUTED}{'─' * 78}{RESET}")

stage_order = ["ship", "review", "verify", "implement", "decompose", "architect", "ux-design", "prd"]
stage_color = {
    "ship": VERDIGRIS,
    "review": PLUM,
    "verify": VERDIGRIS,
    "implement": GOLD,
    "decompose": GOLD,
    "architect": TEXT,
    "ux-design": TEXT,
    "prd": MUTED,
}

complete = [r for r in runs if r.get("complete")]
ideas = [r for r in runs if not r.get("complete") and r.get("next_stage") not in stage_order]
active = [r for r in runs if not r.get("complete") and r.get("next_stage") in stage_order]
active.sort(key=lambda r: (stage_order.index(r["next_stage"]), r.get("ref", "")))

if not active:
    print(f"  {MUTED}No runs past the idea stage.{RESET}")
else:
    print(f"  {MUTED}{'STAGE':<11} {'RUN':<34} {'PROGRESS':<28}{RESET}")
    print(f"  {MUTED}{'─' * 78}{RESET}")
    shown = active[:24]
    for r in shown:
        st = r.get("next_stage", "?")
        col = stage_color.get(st, TEXT)
        ref = r.get("ref", "?")
        if len(ref) > 33:
            ref = ref[:32] + "…"
        prog = r.get("progress")
        if isinstance(prog, dict) and prog.get("total"):
            done = int(prog.get("done", 0))
            total = int(prog["total"])
            width = 16
            filled = min(width, round(width * done / total)) if total else 0
            bar = f"{GOLD}{'█' * filled}{MUTED}{'░' * (width - filled)}{RESET}"
            prog_str = f"{bar} {VERDIGRIS}{done:>2}/{total:<2}{RESET}"
        else:
            prog_str = f"{MUTED}{'—':<16}{RESET}"
        print(f"  {col}{st:<11}{RESET} {TEXT}{ref:<34}{RESET} {prog_str}")
    if len(active) > len(shown):
        print(f"  {MUTED}… and {len(active) - len(shown)} more active run(s){RESET}")

print()
print(f"  {MUTED}{'─' * 78}{RESET}")
print(f"  {TEXT}Active past idea: {GOLD}{len(active)}{RESET}   {TEXT}Idea/seed: {MUTED}{len(ideas)}{RESET}   {TEXT}Completed: {SUCCESS}{len(complete)}{RESET}")
print()
extra = f"   {GOLD}[a]{RESET}{TEXT} assembly-line" if assembly_url else ""
print(f"  {GOLD}[r]{RESET}{TEXT} refresh   {GOLD}[d]{RESET}{TEXT} doctor   {GOLD}[k]{RESET}{TEXT} kb drift{extra}   {GOLD}[q/Esc]{RESET}{TEXT} close{RESET}")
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
    d|D)
      clear
      echo "  ${GOLD}${BOLD}DOCTOR · ${target}${RESET}"
      echo "  ${MUTED}──────────────────────────────────────────────────────────────────────────────${RESET}"
      python3 "$DOCTOR_PY" "$target" || true
      wait_key
      ;;
    k|K)
      clear
      echo "  ${GOLD}${BOLD}KB DRIFT${RESET}"
      echo "  ${MUTED}──────────────────────────────────────────────────────────────────────────────${RESET}"
      (cd "$TOOLS_ROOT" && python3 "$KB_PY" drift) || true
      wait_key
      ;;
    a|A)
      [[ -n "$ASSEMBLY_URL" ]] && open "$ASSEMBLY_URL" >/dev/null 2>&1 || true
      ;;
    q|Q|$'\x1b') exit 0 ;;
  esac
done
