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
  local out="$1"
  local force_v9="${2:-0}"
  local src="${3:-$REPO_DIR/config.toml}"
  local v9="$REPO_DIR/config.v0.9.toml"
  python3 - "$src" "$out" "$v9" "$HOME" "$major" "$minor" "$force_v9" <<'PY'
import pathlib, re, sys

src, out, v9, home, major, minor, force_v9 = sys.argv[1:]
text = pathlib.Path(src).read_text(encoding='utf-8').replace('$HOME', home)
is_v9 = force_v9 == '1' or (int(major or 0), int(minor or 0)) >= (0, 9)

def strip_keys_in_section(base, header, keys):
    pat = re.compile(rf'(^\[{re.escape(header)}\]\n)(.*?)(?=^\[|\Z)', re.M | re.S)
    m = pat.search(base)
    if not m or not keys:
        return base
    key_pats = [re.compile(rf'^\s*{re.escape(k)}\s*=') for k in keys]
    kept = [ln for ln in m.group(2).splitlines() if not any(p.match(ln) for p in key_pats)]
    body = '\n'.join(kept).rstrip() + '\n\n'
    return base[:m.start(2)] + body + base[m.end(2):]

def merge_section(base, header, additions):
    lines = [ln for ln in additions.splitlines() if ln.strip() and not ln.strip().startswith('#')]
    keys = []
    for ln in lines:
        km = re.match(r'^\s*([A-Za-z0-9_.-]+)\s*=', ln)
        if km:
            keys.append(km.group(1))
    base = strip_keys_in_section(base, header, keys)
    pat = re.compile(rf'(^\[{re.escape(header)}\]\n.*?)(?=^\[|\Z)', re.M | re.S)
    m = pat.search(base)
    if not m:
        return base.rstrip() + f'\n\n[{header}]\n' + '\n'.join(lines).strip() + '\n'
    block = m.group(1).rstrip() + '\n' + '\n'.join(lines).strip() + '\n\n'
    return base[:m.start(1)] + block + base[m.end(1):]

def replace_section_body(base, header, new_body):
    pat = re.compile(rf'(^\[{re.escape(header)}\]\n)(.*?)(?=^\[|\Z)', re.M | re.S)
    m = pat.search(base)
    if not m:
        return base.rstrip() + f'\n\n[{header}]\n' + new_body.strip() + '\n'
    return base[:m.start(2)] + new_body.strip() + '\n\n' + base[m.end(2):]

if is_v9 and pathlib.Path(v9).is_file():
    # Herdr 0.9+ moved kitty_graphics from [experimental] to [terminal].
    text = strip_keys_in_section(text, 'experimental', ['kitty_graphics'])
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
  src="${4:-$REPO_DIR/config.toml}"
  mkdir -p "$(dirname "$out")"
  render_config "$out" "$force" "$src"
  echo "Rendered config to $out"
  exit 0
fi

configure_core_templates() {
  local core_dir="${HERDR_CORE_CONFIG_DIR:-$HOME/.config/herdr-core}"
  local tpl_src="$REPO_DIR/app/templates"
  if [[ ! -d "$tpl_src" ]]; then
    return 0
  fi
  mkdir -p "$core_dir/templates"
  local f base dst
  for f in "$tpl_src"/*.md; do
    [[ -f "$f" ]] || continue
    base="$(basename "$f")"
    dst="$core_dir/templates/$base"
    if [[ ! -e "$dst" || -L "$dst" ]]; then
      ln -sfn "$f" "$dst"
      echo "Linked herdr-core template: $dst"
    else
      echo "Kept existing herdr-core template: $dst"
    fi
  done
}

configure_app() {
  local app_dir="${HERDR_APP_HOME:-$HOME/.config/herdr-app}"
  local settings_file="$app_dir/settings.json"
  mkdir -p "$app_dir/mods"

  if [[ -d "$REPO_DIR/app/mods" ]]; then
    local mod_dir name dst
    for mod_dir in "$REPO_DIR/app/mods"/*; do
      [[ -d "$mod_dir" ]] || continue
      name="$(basename "$mod_dir")"
      dst="$app_dir/mods/$name"
      if [[ ! -e "$dst" || -L "$dst" ]]; then
        ln -sfn "$mod_dir" "$dst"
        echo "Linked Herdr.app mod: $dst"
      else
        echo "Kept existing Herdr.app mod: $dst"
      fi
      if command -v herdr-app >/dev/null 2>&1; then
        HERDR_APP_HOME="$app_dir" herdr-app check "$dst" || echo "Warning: herdr-app check reported an issue for $name"
      fi
    done
  fi

  if [[ -d "$REPO_DIR/app/layouts" ]]; then
    mkdir -p "$app_dir/layouts"
    local lay_file lay_name lay_dst
    for lay_file in "$REPO_DIR/app/layouts"/*; do
      [[ -f "$lay_file" ]] || continue
      lay_name="$(basename "$lay_file")"
      lay_dst="$app_dir/layouts/$lay_name"
      if [[ ! -e "$lay_dst" || -L "$lay_dst" ]]; then
        ln -sfn "$lay_file" "$lay_dst"
        echo "Linked Herdr.app layout asset: $lay_dst"
      else
        echo "Kept existing Herdr.app layout asset: $lay_dst"
      fi
    done
  fi

  local agents_src="$REPO_DIR/app/AGENTS.local.md"
  local agents_dst="$app_dir/AGENTS.local.md"
  if [[ -f "$agents_src" ]]; then
    if [[ ! -e "$agents_dst" || -L "$agents_dst" ]]; then
      ln -sfn "$agents_src" "$agents_dst"
      echo "Linked Herdr.app AGENTS.local.md: $agents_dst"
    else
      echo "Kept existing user AGENTS.local.md: $agents_dst"
    fi
  fi

  if [[ -f "$settings_file" ]]; then
    python3 - "$settings_file" "$TARGET_DIR/sounds/done.mp3" "$TARGET_DIR/sounds/request.mp3" "$HOME/.herdr/worktrees" <<'PY'
import json, pathlib, sys
settings_path, done_mp3, req_mp3, wt_dir = sys.argv[1:5]
p = pathlib.Path(settings_path)
data = json.loads(p.read_text(encoding='utf-8'))
sounds = dict(data.get('sounds') or {})
sounds['enabled'] = True
sounds['done'] = done_mp3
sounds['blocked'] = req_mp3
data['sounds'] = sounds
worktrees = dict(data.get('worktrees') or {})
if not worktrees.get('directory'):
    worktrees['directory'] = wt_dir
data['worktrees'] = worktrees
tmp = p.with_suffix('.json.tmp')
tmp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
tmp.replace(p)
print(f'Configured Herdr.app settings in {p}')
PY
  else
    echo "Herdr.app settings not found at $settings_file (skipping settings.json update)."
  fi

  configure_core_templates
}

check_companions() {
  echo
  echo "Optional companion tools:"
  local os_name
  os_name="$(uname -s 2>/dev/null || echo unknown)"
  _status() {
    local bin="$1" hint="$2"
    if command -v "$bin" >/dev/null 2>&1; then
      echo "  [ok]      $bin"
    else
      echo "  [missing] $bin — $hint"
    fi
  }
  if [[ "$os_name" == "Darwin" ]]; then
    _status "terminal-notifier" "brew install terminal-notifier (avoids osascript/Script Editor toast fallback)"
  fi
  _status "abtop" "https://github.com/graykode/abtop/releases (live context/token telemetry)"
  _status "lazygit" "brew install lazygit (prefix+alt+g)"
  _status "ghzinga" "cargo install ghzinga --locked --version 0.5.1 (in-split GitHub viewer)"
  _status "revdiff" "https://github.com/umputun/revdiff (enhanced diff/plan annotation)"
  _status "hc" "https://herdr.dev/core/ (herdr-core v2 runtime)"
  _status "herdr-app" "https://herdr.dev/download/ (Herdr v2 desktop app)"
}

if [[ "${1:-}" == "--app" ]]; then
  configure_app
  exit 0
fi

if [[ "${1:-}" == "--core" ]]; then
  configure_core_templates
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

check_companions

echo
echo "Recommended next steps:"
echo "  1. Edit $TARGET_DIR/ops-config.json with your repositories."
echo "  2. Install agent integrations: herdr integration install claude && herdr integration install antigravity-cli"
echo "     (On Herdr >= 0.9.5, Codex intentionally uses screen detection instead of turn hooks.)"
echo "  3. Upgrade Herdr when ready to bounce sessions: herdr update --handoff"
echo "  4. Reload live config: herdr server reload-config"
