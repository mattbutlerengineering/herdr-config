#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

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
remote=$(git -C "$root" remote get-url origin 2>/dev/null || echo "")

clear
echo
echo "  ${GOLD}${BOLD}CI PRECHECK${RESET}  ${MUTED}${root}${RESET}"
echo "  ${MUTED}────────────────────────────────────────────────────────────────────────────${RESET}"
echo

rc=0
cd "$root" || exit 1

case "$remote:$root" in
  *mattbutlerengineering/mattbutlerengineering*|*/mattbutlerengineering|*/overnight-worktrees/*)
    echo "  ${VERDIGRIS}→ node scripts/precheck.mjs --skip-install --affected --targeted-tests${RESET}"
    echo
    node scripts/precheck.mjs --skip-install --affected --targeted-tests || rc=$?
    ;;
  *mattbutlerengineering/skills*|*/skills)
    echo "  ${VERDIGRIS}→ python3 tools/lint.py && python3 tools/kb.py drift && python3 tools/run_tests.py${RESET}"
    echo
    (python3 tools/lint.py && python3 tools/kb.py drift && python3 tools/run_tests.py) || rc=$?
    ;;
  *)
    echo "  ${VERDIGRIS}→ git status -sb${RESET}"
    echo
    git status -sb || rc=$?
    ;;
esac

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
