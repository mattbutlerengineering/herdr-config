#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

GOLD=$'\033[38;2;212;162;58m'
VERDIGRIS=$'\033[38;2;92;196;180m'
ERROR=$'\033[38;2;226;105;90m'
TEXT=$'\033[38;2;237;234;229m'
MUTED=$'\033[38;2;168;164;157m'
RESET=$'\033[0m'
BOLD=$'\033[1m'

url="${HERDR_PLUGIN_CLICKED_URL:-${1:-}}"
if [[ -z "$url" && -n "${HERDR_PLUGIN_STATE_DIR:-}" && -f "$HERDR_PLUGIN_STATE_DIR/last-clicked-url" ]]; then
  url=$(cat "$HERDR_PLUGIN_STATE_DIR/last-clicked-url")
fi

clear
echo
if [[ -z "$url" ]]; then
  echo "  ${ERROR}No GitHub URL provided.${RESET}"
  printf "\n  %sPress any key to close...%s" "$MUTED" "$RESET"
  IFS= read -rsn1 _ || true
  exit 0
fi

if [[ "$url" =~ ^https://github\.com/([^/]+/[^/]+)/(issues|pull)/([0-9]+) ]]; then
  repo="${BASH_REMATCH[1]}"
  kind="${BASH_REMATCH[2]}"
  num="${BASH_REMATCH[3]}"
  label="ISSUE"
  subcmd="issue"
  if [[ "$kind" == "pull" ]]; then
    label="PR"
    subcmd="pr"
  fi
  echo "  ${GOLD}${BOLD}${label} #${num}${RESET}  ${VERDIGRIS}${repo}${RESET}"
  echo "  ${MUTED}${url}${RESET}"
  echo "  ${MUTED}────────────────────────────────────────────────────────────────────────────${RESET}"
  echo
  gh "$subcmd" view "$num" -R "$repo" || true
else
  echo "  ${GOLD}${BOLD}LINK${RESET}  ${TEXT}${url}${RESET}"
fi

echo
echo "  ${MUTED}────────────────────────────────────────────────────────────────────────────${RESET}"
echo "  ${GOLD}[o]${RESET}${TEXT} open in browser   ${GOLD}[q/Esc]${RESET}${TEXT} close${RESET}"

while IFS= read -rsn1 key; do
  case "$key" in
    o|O) open "$url" >/dev/null 2>&1 || true ;;
    q|Q|$'\x1b') exit 0 ;;
  esac
done
