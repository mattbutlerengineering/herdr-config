#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_CONFIG="$SCRIPT_DIR/ops_config.py"

URL=$(python3 -B "$OPS_CONFIG" get status_feed.summary_url 2>/dev/null || echo "")
if [[ -z "$URL" ]]; then
  exit 0
fi

CACHE_DIR="$HOME/.config/herdr/cache"
CACHE_FILE="$CACHE_DIR/status-summary.json"
MAX_AGE=55

mkdir -p "$CACHE_DIR"

needs_refresh=1
if [[ -f "$CACHE_FILE" ]]; then
  now=$(date +%s)
  mtime=$(stat -f %m "$CACHE_FILE" 2>/dev/null || stat -c %Y "$CACHE_FILE" 2>/dev/null || echo 0)
  if (( now - mtime < MAX_AGE )); then
    needs_refresh=0
  fi
fi

if (( needs_refresh )); then
  tmp_file="$CACHE_FILE.tmp.$$"
  if curl --max-time 4 -fsSL "$URL" -o "$tmp_file" 2>/dev/null && [[ -s "$tmp_file" ]]; then
    mv "$tmp_file" "$CACHE_FILE"
  else
    rm -f "$tmp_file"
  fi
fi

if [[ ! -s "$CACHE_FILE" ]]; then
  echo "○ prod ?"
  exit 0
fi

python3 - "$CACHE_FILE" <<'PY' 2>/dev/null || echo "○ prod ?"
import json, sys

with open(sys.argv[1], "r", encoding="utf-8") as f:
    data = json.load(f)

if not isinstance(data, list) or not data:
    print("○ prod ?")
    raise SystemExit(0)

total = len(data)
up = [s for s in data if s.get("status") == "up"]
down = [s.get("name", s.get("slug", "?")) for s in data if s.get("status") != "up"]

if not down:
    times = [s["time"] for s in up if isinstance(s.get("time"), (int, float))]
    if times:
        avg_ms = round(sum(times) / len(times))
        print(f"● prod {len(up)}/{total} · {avg_ms}ms")
    else:
        print(f"● prod {len(up)}/{total}")
else:
    names = ", ".join(down)
    print(f"▲ DOWN: {names} ({len(up)}/{total})")
PY
exit 0
