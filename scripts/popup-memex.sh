#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v memex >/dev/null 2>&1; then
  exec memex tui
fi
exec python3 -B "$(dirname "$0")/ops_memex.py"
