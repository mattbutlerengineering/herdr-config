#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
exec python3 -B "$(dirname "$0")/ops_collect.py" "refresh"
