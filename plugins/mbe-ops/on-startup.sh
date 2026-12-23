#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

python3 -B "$HOME/.config/herdr/scripts/ops_collect.py" inventory || true
exit 0
