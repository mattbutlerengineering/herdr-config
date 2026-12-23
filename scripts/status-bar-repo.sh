#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

CACHE_DIR="/Users/mbutler/.config/herdr/cache"
mkdir -p "$CACHE_DIR"

cwd="${HERDR_ACTIVE_PANE_CWD:-$PWD}"
if [[ ! -d "$cwd" ]]; then
  exit 0
fi

root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) || exit 0
remote=$(git -C "$cwd" remote get-url origin 2>/dev/null || echo "")

is_fresh() {
  local file="$1" max_age="$2"
  [[ -s "$file" ]] || return 1
  local now mtime
  now=$(date +%s)
  mtime=$(stat -f %m "$file" 2>/dev/null || stat -c %Y "$file" 2>/dev/null || echo 0)
  (( now - mtime < max_age ))
}

case "$remote:$root" in
  *mattbutlerengineering/mattbutlerengineering*|*/mattbutlerengineering|*/mattbutlerengineering/*)
    cache_file="$CACHE_DIR/mbe-gh.txt"
    if ! is_fresh "$cache_file" 120; then
      ready=$(gh issue list -R mattbutlerengineering/mattbutlerengineering --label ready --state open --limit 50 --json number 2>/dev/null | jq 'length' 2>/dev/null || echo "?")
      prs=$(gh pr list -R mattbutlerengineering/mattbutlerengineering --state open --limit 30 --json number 2>/dev/null | jq 'length' 2>/dev/null || echo "?")
      ci_raw=$(gh run list -R mattbutlerengineering/mattbutlerengineering --branch main --workflow CI --limit 1 --json conclusion,status 2>/dev/null || echo "[]")
      ci=$(printf '%s' "$ci_raw" | jq -r '.[0] | if . == null then "?" elif .status != "completed" then "⋯" elif .conclusion == "success" then "✓" else "✗" end' 2>/dev/null || echo "?")
      tmp="$cache_file.tmp.$$"
      printf 'mbe · main:%s · ready:%s · pr:%s\n' "$ci" "$ready" "$prs" > "$tmp"
      mv "$tmp" "$cache_file"
    fi
    cat "$cache_file"
    ;;
  *mattbutlerengineering/skills*|*/skills|*/skills/*)
    cache_file="$CACHE_DIR/skills-gh.txt"
    if ! is_fresh "$cache_file" 120; then
      issues=$(gh issue list -R mattbutlerengineering/skills --state open --limit 50 --json number 2>/dev/null | jq 'length' 2>/dev/null || echo "?")
      prs=$(gh pr list -R mattbutlerengineering/skills --state open --limit 30 --json number 2>/dev/null | jq 'length' 2>/dev/null || echo "?")
      tmp="$cache_file.tmp.$$"
      printf 'skills · issues:%s · pr:%s\n' "$issues" "$prs" > "$tmp"
      mv "$tmp" "$cache_file"
    fi
    cat "$cache_file"
    ;;
  *mattbutlerengineering/status*|*/status|*/status/*)
    echo "status · upptime"
    ;;
  *)
    basename "$root"
    ;;
esac
exit 0
