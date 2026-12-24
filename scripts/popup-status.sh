#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="$SCRIPT_DIR/ops_config.py"

CACHE_DIR="$HOME/.config/herdr/cache"
CACHE_FILE="$CACHE_DIR/status-summary.json"
URL=$(python3 -B "$OPS_CONFIG" get status_feed.summary_url 2>/dev/null || echo "")
STATUS_PAGE=$(python3 -B "$OPS_CONFIG" get status_feed.page_url 2>/dev/null || echo "")
STATUS_REPO=$(python3 -B "$OPS_CONFIG" get status_feed.repo 2>/dev/null || echo "")
TITLE=$(python3 -B "$OPS_CONFIG" get status_feed.title 2>/dev/null || echo "LIVE STATUS")

RESET=$'\033[0m'
BOLD=$'\033[1m'
GOLD=$'\033[38;2;212;162;58m'
TEXT=$'\033[38;2;237;234;229m'
MUTED=$'\033[38;2;168;164;157m'

if [[ -z "$URL" ]]; then
  clear
  echo
  echo "  ${GOLD}${BOLD}${TITLE}${RESET}"
  echo "  ${MUTED}No status_feed configured in ops-config.json (set status_feed.summary_url).${RESET}"
  echo
  printf "  %sPress any key to close...%s" "$TEXT" "$RESET"
  IFS= read -rsn1 _ || true
  exit 0
fi

mkdir -p "$CACHE_DIR"

fetch_and_render() {
  clear
  local now tmp
  now=$(date '+%Y-%m-%d %H:%M:%S %Z')
  tmp="$CACHE_FILE.tmp.$$"
  if curl --max-time 6 -fsSL "$URL" -o "$tmp" 2>/dev/null && [[ -s "$tmp" ]]; then
    mv "$tmp" "$CACHE_FILE"
  else
    rm -f "$tmp"
  fi

  local incidents="[]"
  if [[ -n "$STATUS_REPO" ]]; then
    incidents=$(gh issue list -R "$STATUS_REPO" --state open --limit 5 --json number,title,createdAt 2>/dev/null || echo "[]")
  fi

  python3 - "$CACHE_FILE" "$now" "$incidents" "$TITLE" "$STATUS_REPO" <<'PY'
import json, sys

cache_file, now, inc_raw, title, status_repo = sys.argv[1:6]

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

print()
print(f"  {GOLD}{BOLD}{title}{RESET}")
src = f" · source: {status_repo}" if status_repo else ""
print(f"  {MUTED}{now}{src}{RESET}")
print(f"  {MUTED}{'─' * 74}{RESET}")

try:
    data = json.loads(open(cache_file, "r", encoding="utf-8").read())
except Exception as e:
    print(f"  {ERROR}Unable to load status summary: {e}{RESET}\n")
    raise SystemExit(0)

down = [s for s in data if s.get("status") != "up"]
if not down:
    print(f"  {VERDIGRIS}{BOLD}● ALL SYSTEMS OPERATIONAL{RESET}  {MUTED}({len(data)}/{len(data)} endpoints healthy){RESET}")
else:
    print(f"  {ERROR}{BOLD}▲ DEGRADED — {len(down)} endpoint(s) down{RESET}  {MUTED}({len(data)-len(down)}/{len(data)} up){RESET}")

print()
print(f"  {MUTED}{'SERVICE':<22} {'STATE':<10} {'24H':>8} {'7D':>8} {'30D':>8} {'LATENCY':>10}{RESET}")
print(f"  {MUTED}{'─' * 74}{RESET}")

for s in data:
    name = s.get("name", "?")[:21]
    st = s.get("status", "unknown")
    if st == "up":
        state_str = f"{SUCCESS}● UP{RESET}    "
    else:
        state_str = f"{ERROR}▲ DOWN{RESET}  "
    d1 = s.get("uptimeDay", "—")
    d7 = s.get("uptimeWeek", "—")
    d30 = s.get("uptimeMonth", "—")
    lat = s.get("time")
    if isinstance(lat, (int, float)):
        lat_color = SUCCESS if lat < 250 else (WARNING if lat < 600 else ERROR)
        lat_str = f"{lat_color}{int(lat):>6}ms{RESET}"
    else:
        lat_str = f"{MUTED}{'—':>8}{RESET}"
    print(f"  {TEXT}{name:<22}{RESET} {state_str} {TEXT}{d1:>8} {d7:>8} {d30:>8}{RESET}   {lat_str}")

print()
print(f"  {PLUM}{BOLD}OPEN INCIDENTS{RESET}")
print(f"  {MUTED}{'─' * 74}{RESET}")
try:
    incidents = json.loads(inc_raw)
except Exception:
    incidents = []

if not incidents:
    print(f"  {MUTED}No open incident issues.{RESET}")
else:
    for inc in incidents:
        num = inc.get("number", "?")
        inc_title = inc.get("title", "")[:56]
        created = (inc.get("createdAt") or "")[:10]
        print(f"  {ERROR}#{num:<5}{RESET} {TEXT}{inc_title:<56}{RESET} {MUTED}{created}{RESET}")

print()
print(f"  {MUTED}{'─' * 74}{RESET}")
print(f"  {GOLD}[r]{RESET}{TEXT} refresh   {GOLD}[o]{RESET}{TEXT} open status page   {GOLD}[g]{RESET}{TEXT} open repo   {GOLD}[q/Esc]{RESET}{TEXT} close{RESET}")
PY
}

while true; do
  fetch_and_render
  IFS= read -rsn1 key || exit 0
  case "$key" in
    r|R) continue ;;
    o|O) [[ -n "$STATUS_PAGE" ]] && open "$STATUS_PAGE" >/dev/null 2>&1 || true ;;
    g|G) [[ -n "$STATUS_REPO" ]] && open "https://github.com/$STATUS_REPO" >/dev/null 2>&1 || true ;;
    q|Q|$'\x1b') exit 0 ;;
  esac
done
