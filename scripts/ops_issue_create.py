"""Repo-agnostic GitHub issue creator backend for Herdr.app and Herdr TUI."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ops_config

DEFAULT_LABELS = ['enhancement', 'bug', 'documentation', 'ready']
REPO_RE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
ISSUE_URL_RE = re.compile(r'https://github\.com/[^/\s]+/[^/\s]+/issues/(\d+)')
MAX_TITLE_LEN = 256
MAX_LABELS = 20


def configured_repos(cfg=None):
    """Return configured repositories from ops-config.json."""
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    return [
        {'key': r['key'], 'alias': r['alias'], 'local_path': r.get('local_path', '')}
        for r in cfg.get('repos', [])
    ]


def default_repo_for_cwd(cwd='', cfg=None):
    """Resolve the default repo key from cwd or fall back to the first configured repo."""
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    if cwd:
        matched = ops_config.find_repo_for_path(cwd, cfg)
        if matched:
            return matched['key']
    repos = cfg.get('repos', [])
    return repos[0]['key'] if repos else ''


def validate_issue_request(repo, title, body='', labels=None, cfg=None):
    """Validate and normalize issue creation fields against ops-config.json."""
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    repo = str(repo or '').strip()
    if not REPO_RE.match(repo):
        raise ValueError(f'Invalid repository key: {repo!r} (expected owner/name)')
    configured = cfg.get('repos', [])
    allow_all = bool(cfg.get('github_viewer', {}).get('allow_all'))
    if configured and not allow_all:
        by_lower = {r['key'].lower(): r['key'] for r in configured}
        if repo.lower() not in by_lower:
            raise ValueError(f'Repository {repo!r} is not configured in ops-config.json')
        repo = by_lower[repo.lower()]

    title = str(title or '').strip()
    if not title:
        raise ValueError('Issue title is required')
    if len(title) > MAX_TITLE_LEN:
        raise ValueError(f'Issue title exceeds {MAX_TITLE_LEN} characters')
    if any(ch in title for ch in ('\r', '\n')) or any(ord(ch) < 32 for ch in title):
        raise ValueError('Issue title must be a single line without control characters')

    if not isinstance(body, str):
        raise ValueError('Issue body must be text')
    body = body.replace('\r\n', '\n').replace('\r', '\n')

    clean_labels = []
    seen = set()
    for item in (labels or []):
        lbl = str(item or '').strip()
        if not lbl or lbl.lower() in seen:
            continue
        if any(ord(ch) < 32 for ch in lbl):
            raise ValueError(f'Invalid label: {lbl!r}')
        seen.add(lbl.lower())
        clean_labels.append(lbl)
    if len(clean_labels) > MAX_LABELS:
        raise ValueError(f'Too many labels (max {MAX_LABELS})')
    return repo, title, body, clean_labels


def fetch_labels(repo, run_fn=None):
    """Lazily fetch repository labels via gh CLI, falling back to DEFAULT_LABELS."""
    fallback = [{'name': lbl, 'description': '', 'color': ''} for lbl in DEFAULT_LABELS]
    repo = str(repo or '').strip()
    if not REPO_RE.match(repo):
        return fallback
    cmd = ['gh', 'label', 'list', '--repo', repo, '--limit', '50', '--json', 'name,description,color']
    try:
        if run_fn is not None:
            raw = run_fn(cmd, timeout=8)
        else:
            raw = subprocess.run(
                cmd, capture_output=True, text=True, check=True,
                timeout=8, stdin=subprocess.DEVNULL
            ).stdout.strip()
        parsed = json.loads(raw)
        if not isinstance(parsed, list) or not parsed:
            return fallback
        out = []
        for entry in parsed:
            if isinstance(entry, dict) and entry.get('name'):
                out.append({
                    'name': str(entry['name']),
                    'description': str(entry.get('description') or ''),
                    'color': str(entry.get('color') or ''),
                })
        return out or fallback
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return fallback


def create_issue(repo, title, body='', labels=None, cfg=None, run_fn=None):
    """Validate and submit a GitHub issue via `gh issue create`."""
    repo, title, body, clean_labels = validate_issue_request(repo, title, body, labels, cfg=cfg)
    cmd = ['gh', 'issue', 'create', '--repo', repo, '--title', title, '--body-file', '-']
    for lbl in clean_labels:
        cmd.extend(['--label', lbl])
    if run_fn is not None:
        out = run_fn(cmd, input_text=body, timeout=20)
    else:
        proc = subprocess.run(
            cmd, input=body, capture_output=True, text=True, check=True, timeout=20
        )
        out = proc.stdout.strip()
    match = ISSUE_URL_RE.search(out or '')
    url = match.group(0) if match else (out or '').strip()
    number = int(match.group(1)) if match else None
    return {
        'ok': True,
        'repo': repo,
        'number': number,
        'url': url,
        'title': title,
        'labels': clean_labels,
    }


def _trigger_refresh():
    try:
        from ops_collect import request
        request('refresh')
    except Exception:
        pass


def _edit_body_in_editor():
    editor = os.getenv('VISUAL') or os.getenv('EDITOR') or 'vi'
    with tempfile.NamedTemporaryFile('w+', suffix='.md', delete=False, encoding='utf-8') as tf:
        temp_path = Path(tf.name)
    try:
        subprocess.call([editor, str(temp_path)])
        return temp_path.read_text(encoding='utf-8').strip()
    finally:
        temp_path.unlink(missing_ok=True)


def interactive(cwd=''):
    """Interactive terminal workflow requiring explicit YES confirmation (ADR 0002)."""
    cfg = ops_config.load_safe()[0]
    repos = configured_repos(cfg)
    default_repo = default_repo_for_cwd(cwd, cfg)

    print('CREATE GITHUB ISSUE')
    print('-------------------')
    if repos:
        default_idx = next((i for i, r in enumerate(repos, 1) if r['key'] == default_repo), 1)
        for i, r in enumerate(repos, 1):
            mark = ' (default)' if r['key'] == default_repo else ''
            print(f"  [{i}] {r['alias']} ({r['key']}){mark}")
        choice = input(f'Repository [{default_idx}]: ').strip()
        if not choice:
            repo = repos[default_idx - 1]['key']
        elif choice.isdigit() and 1 <= int(choice) <= len(repos):
            repo = repos[int(choice) - 1]['key']
        else:
            repo = choice
    else:
        repo = input('Repository (owner/name): ').strip()

    title = input('Title: ').strip()
    body = input("Body (optional, or type 'edit' for $EDITOR): ").strip()
    if body.lower() == 'edit':
        body = _edit_body_in_editor()
    labels_raw = input('Labels (comma-separated) [enhancement]: ').strip()
    labels = [s.strip() for s in labels_raw.split(',') if s.strip()] if labels_raw else ['enhancement']

    try:
        repo, title, body, clean_labels = validate_issue_request(repo, title, body, labels, cfg=cfg)
    except ValueError as exc:
        print(f'Error: {exc}')
        return 1

    print('\nPreview:')
    print(f'  Repo:   {repo}')
    print(f'  Title:  {title}')
    print(f"  Labels: {', '.join(clean_labels) if clean_labels else '(none)'}")
    if body:
        print(f'  Body:   {body[:200]}{"..." if len(body) > 200 else ""}')
    confirm = input("\nType YES to create this issue: ").strip()
    if confirm != 'YES':
        print('Cancelled.')
        return 0

    try:
        res = create_issue(repo, title, body, clean_labels, cfg=cfg)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        msg = getattr(exc, 'stderr', '') or str(exc)
        print(f'Failed to create issue: {msg.strip()}')
        return 1

    _trigger_refresh()
    print(f"\nCreated {res['repo']} #{res['number']}: {res['url']}")
    return 0


def _handle_create_json(raw_json):
    try:
        payload = json.loads(raw_json)
        if not isinstance(payload, dict):
            raise ValueError('Expected JSON object')
        res = create_issue(
            payload.get('repo', ''),
            payload.get('title', ''),
            payload.get('body', ''),
            payload.get('labels', []),
        )
        _trigger_refresh()
        print(json.dumps(res))
        return 0
    except subprocess.CalledProcessError as exc:
        err = (exc.stderr or exc.stdout or str(exc)).strip()
        print(json.dumps({'ok': False, 'error': err}))
        return 1
    except (OSError, subprocess.SubprocessError, ValueError, TypeError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}))
        return 1


def main(argv):
    if argv and argv[0] == '--repos-json':
        cwd = argv[1] if len(argv) > 1 else ''
        cfg = ops_config.load_safe()[0]
        print(json.dumps({
            'repos': configured_repos(cfg),
            'default_repo': default_repo_for_cwd(cwd, cfg),
            'default_labels': DEFAULT_LABELS,
        }))
        return 0
    if argv and argv[0] == '--labels-json':
        repo = argv[1] if len(argv) > 1 else ''
        print(json.dumps({'repo': repo, 'labels': fetch_labels(repo)}))
        return 0
    if argv and argv[0] == '--create-json':
        return _handle_create_json(sys.stdin.read())
    if argv and argv[0] == '--create-json-arg':
        if len(argv) < 2:
            print(json.dumps({'ok': False, 'error': 'Missing JSON payload argument'}))
            return 1
        return _handle_create_json(argv[1])
    return interactive(argv[0] if argv else '')


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
