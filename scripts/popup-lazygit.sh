#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cwd="${HERDR_ACTIVE_PANE_CWD:-$PWD}"
root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || echo "$cwd")

if command -v lazygit >/dev/null 2>&1; then
  exec lazygit -p "$root"
fi

clear
cat <<'EOF'

  lazygit is not installed in PATH.

  Install it with:
    brew install lazygit

EOF
printf "  Press any key to close..."
IFS= read -rsn1 _ || true
exit 0
