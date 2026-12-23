#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

/Users/mbutler/.config/herdr/scripts/sync-workspace-meta.sh || true
exit 0
