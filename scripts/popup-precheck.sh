#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="$SCRIPT_DIR/ops_config.py"

GOLD=$'\033[38;2;212;162;58m'
VERDIGRIS=$'\033[38;2;92;196;180m'
SUCCESS=$'\033[38;2;154;170;76m'
ERROR=$'\033[38;2;226;105;90m'
MUTED=$'\033[38;2;168;164;157m'
TEXT=$'\033[38;2;237;234;229m'
RESET=$'\033[0m'
BOLD=$'\033[1m'

cwd="${HERDR_ACTIVE_PANE_CWD:-$PWD}"
root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || echo "$cwd")
cmd=$(python3 -B "$OPS_CONFIG" repo-field "$root" precheck_cmd 2>/dev/null || echo "")

clear
echo
echo "  ${GOLD}${BOLD}CI PRECHECK${RESET}  ${MUTED}${root}${RESET}"
echo "  ${MUTED}────────────────────────────────────────────────────────────────────────────${RESET}"
echo

rc=0
cd "$root" || exit 1

if [[ -n "$cmd" ]]; then
  echo "  ${VERDIGRIS}→ ${cmd}${RESET}"
  echo
  bash -lc "$cmd" || rc=$?
else
  echo "  ${VERDIGRIS}→ git status -sb${RESET}"
  echo
  git status -sb || rc=$?
fi

echo
echo "  ${MUTED}────────────────────────────────────────────────────────────────────────────${RESET}"
if (( rc == 0 )); then
  echo "  ${SUCCESS}${BOLD}✓ PRECHECK PASSED (exit 0)${RESET}"
else
  echo "  ${ERROR}${BOLD}✗ PRECHECK FAILED (exit ${rc})${RESET}"
fi
echo
printf "  %sPress any key to close...%s" "$TEXT" "$RESET"
IFS= read -rsn1 _ || true
exit 0
