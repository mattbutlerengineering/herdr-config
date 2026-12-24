#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

python3 -B "$HOME/.config/herdr/scripts/ops_collect.py" inventory || true
exit 0
