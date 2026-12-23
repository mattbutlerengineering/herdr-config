#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

url="${1:-}"
if [[ -n "$url" ]]; then
  open "$url" >/dev/null 2>&1 || true
fi
exit 0
