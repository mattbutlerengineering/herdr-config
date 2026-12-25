#!/usr/bin/env bash
# The race button: status plus start, drain and stop-now controls.
export PATH="$HOME/.local/bin:$HOME/.opencode/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cli="$(dirname "$0")/ops_race_cli.py"

while true; do
  clear
  python3 -B "$cli" status
  printf '\n[s] start  [d] stop (let workers finish)  [x] stop now  [c] check host  [r] refresh  [q] close\n> '
  read -r choice || exit 0
  case "$choice" in
    s) python3 -B "$cli" start ;;
    d) python3 -B "$cli" stop ;;
    x) python3 -B "$cli" stop --now ;;
    c) python3 -B "$cli" doctor ;;
    q) exit 0 ;;
    *) continue ;;
  esac
  printf '\n(press Enter)'
  read -r _ || exit 0
done
