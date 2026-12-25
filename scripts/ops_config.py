"""Repo-agnostic local profile loader and validator for ops-config.json."""
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import ops_race_config

GITHUB_ITEM_RE = re.compile(
    r'^https://github\.com/([^/]+)/([^/]+)/(issues|pull)/([0-9]+)(?:[/?#].*)?$'
)
DEFAULT_CONFIG_DIR = Path.home() / '.config/herdr'
DEFAULTS = {
    'window_prefix': 'herdr',
    'ops_title': 'HERDR OPS',
    'approvals_name': 'herdr-approvals',
    'approvals_title': 'Herdr Approvals',
    'plugin_id': 'herdr.ops',
    'metadata_source': 'herdr-ops',
    'worktrees_root': '',
    'repos': [],
    'github_viewer': {'allow_all': False},
    'status_feed': None,
    'pipeline': None,
    'trend_cmd': None,
    'custom_urls': {},
    'layouts': {},
    'quick_actions': [],
    'race': None,
}


def config_path():
    override = os.getenv('HERDR_OPS_CONFIG_PATH')
    if override:
        return Path(os.path.expanduser(override))
    return DEFAULT_CONFIG_DIR / 'ops-config.json'


def _require_str(value, field, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(f'{field} must be a {"string" if allow_empty else "non-empty string"}')
    return value


def _validate_repo(entry, index):
    if not isinstance(entry, dict):
        raise ValueError(f'repos[{index}] must be an object')
    owner = _require_str(entry.get('owner'), f'repos[{index}].owner')
    name = _require_str(entry.get('name'), f'repos[{index}].name')
    alias = entry.get('alias', name)
    _require_str(alias, f'repos[{index}].alias')
    local_path = entry.get('local_path', '')
    _require_str(local_path, f'repos[{index}].local_path', allow_empty=True)
    if local_path:
        local_path = os.path.expanduser(local_path)
    default_branch = entry.get('default_branch', '')
    _require_str(default_branch, f'repos[{index}].default_branch', allow_empty=True)
    bootstrap_cmd = entry.get('bootstrap_cmd', '')
    if not (isinstance(bootstrap_cmd, str) or (
            isinstance(bootstrap_cmd, list) and all(isinstance(x, str) for x in bootstrap_cmd))):
        raise ValueError(f'repos[{index}].bootstrap_cmd must be a string or list of strings')
    precheck_cmd = entry.get('precheck_cmd', '')
    _require_str(precheck_cmd, f'repos[{index}].precheck_cmd', allow_empty=True)
    patterns = entry.get('worktree_patterns', [])
    if not isinstance(patterns, list) or not all(isinstance(p, str) and p for p in patterns):
        raise ValueError(f'repos[{index}].worktree_patterns must be a list of non-empty strings')
    worktree_copy = entry.get('worktree_copy', [])
    if not isinstance(worktree_copy, list) or not all(isinstance(p, str) and p for p in worktree_copy):
        raise ValueError(f'repos[{index}].worktree_copy must be a list of non-empty strings')
    worktree_cow_seed = entry.get('worktree_cow_seed', [])
    if not isinstance(worktree_cow_seed, list) or not all(isinstance(p, str) and p for p in worktree_cow_seed):
        raise ValueError(f'repos[{index}].worktree_cow_seed must be a list of non-empty strings')
    return {
        'owner': owner,
        'name': name,
        'key': f'{owner}/{name}',
        'alias': alias,
        'local_path': local_path,
        'default_branch': default_branch,
        'bootstrap_cmd': bootstrap_cmd,
        'precheck_cmd': precheck_cmd,
        'worktree_patterns': patterns,
        'worktree_copy': worktree_copy,
        'worktree_cow_seed': worktree_cow_seed,
    }


def validate(raw):
    if not isinstance(raw, dict):
        raise ValueError('ops-config.json must be a JSON object')
    cfg = json.loads(json.dumps(DEFAULTS))
    unknown = set(raw) - set(DEFAULTS)
    if unknown:
        raise ValueError(f'Unknown ops-config keys: {", ".join(sorted(unknown))}')
    for key in ('window_prefix', 'ops_title', 'approvals_name', 'approvals_title',
                'plugin_id', 'metadata_source'):
        if key in raw:
            cfg[key] = _require_str(raw[key], key)
    if 'worktrees_root' in raw:
        val = _require_str(raw['worktrees_root'], 'worktrees_root', allow_empty=True)
        cfg['worktrees_root'] = os.path.expanduser(val) if val else ''
    if 'repos' in raw:
        if not isinstance(raw['repos'], list):
            raise ValueError('repos must be a list')
        seen = set()
        repos = []
        for idx, entry in enumerate(raw['repos']):
            repo = _validate_repo(entry, idx)
            lowered = repo['key'].lower()
            if lowered in seen:
                raise ValueError(f'Duplicate repo entry: {repo["key"]}')
            seen.add(lowered)
            repos.append(repo)
        cfg['repos'] = repos
    if 'github_viewer' in raw:
        gv = raw['github_viewer']
        if not isinstance(gv, dict) or not isinstance(gv.get('allow_all', False), bool):
            raise ValueError('github_viewer must be an object with optional boolean allow_all')
        cfg['github_viewer'] = {'allow_all': gv.get('allow_all', False)}
    if raw.get('status_feed') is not None:
        sf = raw['status_feed']
        if not isinstance(sf, dict):
            raise ValueError('status_feed must be an object or null')
        _require_str(sf.get('summary_url'), 'status_feed.summary_url')
        cfg['status_feed'] = {
            'summary_url': sf['summary_url'],
            'page_url': _require_str(sf.get('page_url', ''), 'status_feed.page_url', allow_empty=True),
            'repo': _require_str(sf.get('repo', ''), 'status_feed.repo', allow_empty=True),
            'title': _require_str(sf.get('title', 'LIVE STATUS'), 'status_feed.title'),
        }
    if raw.get('pipeline') is not None:
        pl = raw['pipeline']
        if not isinstance(pl, dict):
            raise ValueError('pipeline must be an object or null')
        tools_root = os.path.expanduser(_require_str(pl.get('tools_root'), 'pipeline.tools_root'))
        default_repo = pl.get('default_repo', '')
        _require_str(default_repo, 'pipeline.default_repo', allow_empty=True)
        cfg['pipeline'] = {
            'tools_root': tools_root,
            'assembly_url': _require_str(pl.get('assembly_url', ''), 'pipeline.assembly_url', allow_empty=True),
            'default_repo': os.path.expanduser(default_repo) if default_repo else '',
        }
    if raw.get('trend_cmd') is not None:
        tc = raw['trend_cmd']
        if not isinstance(tc, dict):
            raise ValueError('trend_cmd must be an object or null')
        cmd = tc.get('command')
        if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) and c for c in cmd):
            raise ValueError('trend_cmd.command must be a non-empty list of strings')
        cwd = os.path.expanduser(_require_str(tc.get('cwd', ''), 'trend_cmd.cwd', allow_empty=True))
        cfg['trend_cmd'] = {'cwd': cwd, 'command': cmd}
    if 'custom_urls' in raw:
        urls = raw['custom_urls']
        if not isinstance(urls, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in urls.items()):
            raise ValueError('custom_urls must be a mapping of string to string')
        cfg['custom_urls'] = dict(urls)
    if 'layouts' in raw:
        layouts = raw['layouts']
        if not isinstance(layouts, dict):
            raise ValueError('layouts must be an object')
        for name, spec in layouts.items():
            if not isinstance(name, str) or not isinstance(spec, dict):
                raise ValueError('Each layout must map name to an object')
            panes = spec.get('panes', [])
            if not isinstance(panes, list) or not all(isinstance(p, dict) for p in panes):
                raise ValueError(f'layouts.{name}.panes must be a list of objects')
        cfg['layouts'] = layouts
    if 'quick_actions' in raw:
        qa = raw['quick_actions']
        if not isinstance(qa, list) or not all(
                isinstance(a, dict) and isinstance(a.get('title'), str) and a.get('title')
                and isinstance(a.get('command'), str) and a.get('command') for a in qa):
            raise ValueError('quick_actions must be a list of {title, command} objects')
        cfg['quick_actions'] = qa
    if raw.get('race') is not None:
        cfg['race'] = ops_race_config.validate(raw['race'], {r['key'] for r in cfg['repos']})
    return cfg


def load(path=None):
    target = Path(path) if path else config_path()
    if not target.exists():
        return json.loads(json.dumps(DEFAULTS))
    try:
        raw = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'Failed to read {target}: {exc}') from exc
    return validate(raw)


def load_safe(path=None):
    try:
        return load(path), ''
    except ValueError as exc:
        return json.loads(json.dumps(DEFAULTS)), str(exc)


def repo_map(cfg=None):
    cfg = cfg if cfg is not None else load_safe()[0]
    return {r['key']: r for r in cfg['repos']}


def repo_alias(key, cfg=None):
    cfg = cfg if cfg is not None else load_safe()[0]
    entry = repo_map(cfg).get(key)
    if entry:
        return entry['alias']
    return key.split('/', 1)[-1] if '/' in key else key


def match_github_url(url, cfg=None):
    match = GITHUB_ITEM_RE.match(url or '')
    if not match:
        return False
    cfg = cfg if cfg is not None else load_safe()[0]
    if cfg.get('github_viewer', {}).get('allow_all'):
        return True
    owner, name = match[1].lower(), match[2].lower()
    configured = {r['key'].lower() for r in cfg.get('repos', [])}
    return f'{owner}/{name}' in configured


def _git_remote(path):
    try:
        out = subprocess.run(
            ('git', '-C', str(path), 'remote', 'get-url', 'origin'),
            capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL
        )
        return out.stdout.strip() if out.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def find_repo_for_path(path, cfg=None, remote=''):
    cfg = cfg if cfg is not None else load_safe()[0]
    if not path:
        return None
    norm = os.path.realpath(os.path.expanduser(path))
    remote_val = remote or _git_remote(norm)
    for repo in cfg.get('repos', []):
        local = repo.get('local_path')
        if local:
            real_local = os.path.realpath(local)
            if norm == real_local or norm.startswith(real_local + os.sep):
                return repo
        if remote_val and repo['key'].lower() in remote_val.lower():
            return repo
        for pat in repo.get('worktree_patterns', []):
            if pat in norm or fnmatch.fnmatch(norm, pat):
                return repo
    return None


def _dotget(obj, dotpath):
    cur = obj
    for part in dotpath.split('.'):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _cli(argv):
    cfg = load_safe()[0]
    if not argv:
        print(json.dumps(cfg))
        return 0
    cmd = argv[0]
    if cmd == 'check':
        load()
        print('ops-config: ok')
        return 0
    if cmd == 'match-url' and len(argv) >= 2:
        return 0 if match_github_url(argv[1], cfg) else 1
    if cmd == 'get' and len(argv) >= 2:
        val = _dotget(cfg, argv[1])
        if val is None:
            return 1
        print(val if isinstance(val, str) else json.dumps(val))
        return 0
    if cmd == 'repo-field' and len(argv) >= 3:
        repo = find_repo_for_path(argv[1], cfg)
        if not repo:
            return 1
        val = repo.get(argv[2])
        if not val:
            return 1
        if isinstance(val, list):
            print(' '.join(val))
        else:
            print(val)
        return 0
    if cmd == 'repos-json':
        print(json.dumps(cfg.get('repos', [])))
        return 0
    return 2


if __name__ == '__main__':
    raise SystemExit(_cli(sys.argv[1:]))
