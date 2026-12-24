#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${HERDR_CONFIG_DIR:-$HOME/.config/herdr}"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"

mkdir -p "$TARGET_DIR"

if [[ ! -f "$TARGET_DIR/ops-config.json" && -f "$REPO_DIR/ops-config.example.json" ]]; then
  cp "$REPO_DIR/ops-config.example.json" "$TARGET_DIR/ops-config.json"
  echo "Created $TARGET_DIR/ops-config.json from ops-config.example.json (edit it for your repos)."
fi

version=$("$HERDR_BIN" --version 2>/dev/null | awk '{print $2}' || echo "0.0.0")
echo "Detected Herdr version: $version"

major=$(printf '%s' "$version" | cut -d. -f1)
minor=$(printf '%s' "$version" | cut -d. -f2)

render_config() {
  local src="$REPO_DIR/config.toml"
  local out="$1"
  local v9="$REPO_DIR/config.v0.9.toml"
  python3 - "$src" "$out" "$v9" "$HOME" "$major" "$minor" <<'PY'
import pathlib, sys

src, out, v9, home, major, minor = sys.argv[1:]
text = pathlib.Path(src).read_text(encoding='utf-8').replace('$HOME', home)
is_v9 = (int(major or 0), int(minor or 0)) >= (0, 9)
if is_v9 and pathlib.Path(v9).is_file():
    extra = pathlib.Path(v9).read_text(encoding='utf-8').replace('$HOME', home)
    text = text.rstrip() + '\n\n# --- Applied automatically for Herdr >= 0.9.0 ---\n' + extra
pathlib.Path(out).write_text(text, encoding='utf-8')
PY
}

if [[ "${1:-}" == "--render-only" ]]; then
  out="${2:-$REPO_DIR/cache/config.rendered.toml}"
  mkdir -p "$(dirname "$out")"
  render_config "$out"
  echo "Rendered config to $out"
  exit 0
fi

render_config "$TARGET_DIR/config.toml"

if [[ "$REPO_DIR" != "$TARGET_DIR" ]]; then
  ln -sfn "$REPO_DIR/scripts" "$TARGET_DIR/scripts"
  ln -sfn "$REPO_DIR/sounds" "$TARGET_DIR/sounds"
  ln -sfn "$REPO_DIR/plugins" "$TARGET_DIR/plugins"
fi

echo "Validating config..."
HERDR_CONFIG_PATH="$TARGET_DIR/config.toml" "$HERDR_BIN" config check

echo "Linking herdr.ops plugin..."
"$HERDR_BIN" plugin link "$REPO_DIR/plugins/herdr-ops" --enabled || true

echo
echo "Recommended next steps:"
echo "  1. Edit $TARGET_DIR/ops-config.json with your repositories."
echo "  2. Install agent integrations: herdr integration install claude && herdr integration install antigravity-cli"
echo "     (On Herdr >= 0.9.5, Codex intentionally uses screen detection instead of turn hooks.)"
echo "  3. Upgrade Herdr when ready to bounce sessions: herdr update --handoff"
echo "  4. Reload live config: herdr server reload-config"
