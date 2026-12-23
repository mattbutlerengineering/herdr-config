#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

CACHE_DIR="/Users/mbutler/.config/herdr/cache"
CACHE_FILE="$CACHE_DIR/status-summary.json"
URL="https://raw.githubusercontent.com/mattbutlerengineering/status/HEAD/history/summary.json"
STATUS_PAGE="https://mattbutlerengineering.github.io/status/"
STATUS_REPO="https://github.com/mattbutlerengineering/status"

mkdir -p "$CACHE_DIR"

# Rialto Dark palette (packages/rialto/src/tokens/colors.dark.json)
RESET=$'\033[0m'
BOLD=$'\033[1m'
GOLD=$'\033[38;2;212;162;58m'
VERDIGRIS=$'\033[38;2;92;196;180m'
PLUM=$'\033[38;2;213;138;196m'
SUCCESS=$'\033[38;2;154;170;76m'
WARNING=$'\033[38;2;212;160;48m'
ERROR=$'\033[38;2;226;105;90m'
TEXT=$'\033[38;2;237;234;229m'
MUTED=$'\033[38;2;168;164;157m'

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

  local incidents
  incidents=$(gh issue list -R mattbutlerengineering/status --state open --limit 5 --json number,title,createdAt 2>/dev/null || echo "[]")

  python3 - "$CACHE_FILE" "$now" "$incidents" <<'PY'
import json, sys

cache_file, now, inc_raw = sys.argv[1], sys.argv[2], sys.argv[3]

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
print(f"  {GOLD}{BOLD}MATT BUTLER ENGINEERING · LIVE STATUS{RESET}")
print(f"  {MUTED}{now} · source: mattbutlerengineering/status (Upptime){RESET}")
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
    print(f"  {MUTED}No open incident issues in mattbutlerengineering/status.{RESET}")
else:
    for inc in incidents:
        num = inc.get("number", "?")
        title = inc.get("title", "")[:56]
        created = (inc.get("createdAt") or "")[:10]
        print(f"  {ERROR}#{num:<5}{RESET} {TEXT}{title:<56}{RESET} {MUTED}{created}{RESET}")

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
    o|O) open "$STATUS_PAGE" >/dev/null 2>&1 || true ;;
    g|G) open "$STATUS_REPO" >/dev/null 2>&1 || true ;;
    q|Q|$'\x1b') exit 0 ;;
  esac
done
