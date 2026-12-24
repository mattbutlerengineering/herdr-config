#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${HERDR_CONFIG_DIR:-$HOME/.config/herdr}"
HERDR_BIN="${HERDR_BIN_PATH:-herdr}"

mkdir -p "$TARGET_DIR" 2>/dev/null || true

version=$("$HERDR_BIN" --version 2>/dev/null | awk '{print $2}' || echo "0.0.0")
major=$(printf '%s' "$version" | cut -d. -f1)
minor=$(printf '%s' "$version" | cut -d. -f2)

render_config() {
  local src="$REPO_DIR/config.toml"
  local out="$1"
  local v9="$REPO_DIR/config.v0.9.toml"
  local force_v9="${2:-0}"
  python3 - "$src" "$out" "$v9" "$HOME" "$major" "$minor" "$force_v9" <<'PY'
import pathlib, re, sys

src, out, v9, home, major, minor, force_v9 = sys.argv[1:]
text = pathlib.Path(src).read_text(encoding='utf-8').replace('$HOME', home)
is_v9 = force_v9 == '1' or (int(major or 0), int(minor or 0)) >= (0, 9)

def merge_section(base, header, additions):
    pat = re.compile(rf'(^\[{re.escape(header)}\]\n.*?)(?=^\[|\Z)', re.M | re.S)
    m = pat.search(base)
    if not m:
        return base.rstrip() + f'\n\n[{header}]\n' + additions.strip() + '\n'
    block = m.group(1).rstrip() + '\n' + additions.strip() + '\n\n'
    return base[:m.start(1)] + block + base[m.end(1):]

def replace_section_body(base, header, new_body):
    pat = re.compile(rf'(^\[{re.escape(header)}\]\n)(.*?)(?=^\[|\Z)', re.M | re.S)
    m = pat.search(base)
    if not m:
        return base.rstrip() + f'\n\n[{header}]\n' + new_body.strip() + '\n'
    return base[:m.start(2)] + new_body.strip() + '\n\n' + base[m.end(2):]

if is_v9 and pathlib.Path(v9).is_file():
    overlay = pathlib.Path(v9).read_text(encoding='utf-8')
    sections = {}
    current = None
    for line in overlay.splitlines():
        hdr = re.match(r'^\[([^\[\]]+)\]\s*$', line)
        if hdr:
            current = hdr.group(1)
            sections.setdefault(current, [])
        elif current is not None and not line.strip().startswith('#'):
            sections[current].append(line)
    for hdr, lines in sections.items():
        body = '\n'.join(lines).strip()
        if not body:
            continue
        if hdr == 'ui.sidebar.spaces':
            text = replace_section_body(text, hdr, 'row_gap = 0\n' + body)
        else:
            text = merge_section(text, hdr, body)

pathlib.Path(out).write_text(text, encoding='utf-8')
PY
}

if [[ "${1:-}" == "--render-only" ]]; then
  out="${2:-$REPO_DIR/cache/config.rendered.toml}"
  force="${3:-0}"
  mkdir -p "$(dirname "$out")"
  render_config "$out" "$force"
  echo "Rendered config to $out"
  exit 0
fi

echo "Detected Herdr version: $version"
mkdir -p "$TARGET_DIR"
if [[ ! -f "$TARGET_DIR/ops-config.json" && -f "$REPO_DIR/ops-config.example.json" ]]; then
  cp "$REPO_DIR/ops-config.example.json" "$TARGET_DIR/ops-config.json"
  echo "Created $TARGET_DIR/ops-config.json from ops-config.example.json (edit it for your repos)."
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
