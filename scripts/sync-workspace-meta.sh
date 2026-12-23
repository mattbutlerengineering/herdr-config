#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"
exec python3 -B "$(dirname "$0")/ops_collect.py" "refresh"
