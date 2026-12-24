"""Return-to-Desk Catch-Up Briefing backed by a bounded metadata-only events.jsonl."""
import curses
import json
from pathlib import Path
import time

import sys

import os
from ops_attention import age, pr_status
import ops_config
from ops_data import CONFIG, TTL, badge, priority, read

MAX_EVENTS = 500
AWAY_BANNER_SECONDS = 15 * 60


def events_path(cache_dir):
    return Path(cache_dir) / 'events.jsonl'


def watermark_path(cache_dir):
    return Path(cache_dir) / 'briefing-watermark.json'


def read_events(cache_dir):
    path = events_path(cache_dir)
    if not path.exists():
        return []
    items = []
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        return []
    return items


def _write_events(cache_dir, events):
    path = events_path(cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    trimmed = events[-MAX_EVENTS:]
    tmp = path.with_suffix('.jsonl.tmp')
    tmp.write_text('\n'.join(json.dumps(e, separators=(',', ':')) for e in trimmed) + ('\n' if trimmed else ''),
                   encoding='utf-8')
    tmp.replace(path)


def read_watermark(cache_dir):
    data = read(watermark_path(cache_dir), {})
    ts = data.get('last_seen_at')
    return float(ts) if isinstance(ts, (int, float)) else 0.0


def ack_watermark(cache_dir, ts=None):
    path = watermark_path(cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    value = float(ts if ts is not None else time.time())
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps({'last_seen_at': value}), encoding='utf-8')
    tmp.replace(path)
    return value


def _status_map(cache_dir=None):
    path = (Path(cache_dir).parent if cache_dir else CONFIG / 'cache') / 'status-summary.json'
    if not path.exists():
        path = CONFIG / 'cache/status-summary.json'
    data = read(path, [])
    if not isinstance(data, list):
        return {}
    return {str(s.get('name') or s.get('slug') or '?'): str(s.get('status') or 'unknown') for s in data if isinstance(s, dict)}


def record_transitions(cache_dir, data, previous):
    """Append metadata-only phase/status transitions (never transcripts, logs, or comment text)."""
    if not previous:
        return []
    now = data['at']
    new_events = []

    old_panes = {p.get('identity'): p for p in previous.get('panes', []) if p.get('identity')}
    for pane in data.get('panes', []):
        ident = pane.get('identity')
        if not ident or not pane.get('kind'):
            continue
        old_phase = old_panes.get(ident, {}).get('phase', '')
        cur_phase = pane.get('phase', '')
        if cur_phase and cur_phase != old_phase:
            tree = data.get('trees', {}).get(pane.get('path', ''), {})
            new_events.append({
                'at': now, 'kind': 'agent', 'key': f'agent/{ident}',
                'label': str(pane.get('name') or pane.get('kind') or ident)[:40],
                'repo': tree.get('repo', ''), 'pane': pane.get('pane', ''),
                'old': old_phase, 'new': cur_phase,
            })

    old_prs = {}
    for repo, batch in previous.get('repos', {}).items():
        for pr in batch.get('prs', []):
            old_prs[(repo, pr['number'])] = pr_status(pr)
    for repo, batch in data.get('repos', {}).items():
        if now - batch.get('at', 0) >= TTL or repo in data.get('errors', []):
            continue
        for pr in batch.get('prs', []):
            cur = pr_status(pr)
            prev = old_prs.get((repo, pr['number']), '')
            if prev and cur != prev:
                new_events.append({
                    'at': now, 'kind': 'pr', 'key': f"{repo}/{pr['number']}",
                    'label': f"{repo} #{pr['number']}", 'repo': repo,
                    'pr': pr['number'], 'old': prev, 'new': cur,
                })

    old_col = {c['key'] for c in previous.get('collisions', [])}
    for col in data.get('collisions', []):
        if col['key'] not in old_col:
            new_events.append({
                'at': now, 'kind': 'collision', 'key': f"collision/{col['key']}",
                'label': f"{col['repo']} overlap ({col['count']})",
                'repo': col['repo'], 'old': '', 'new': 'Collision',
            })

    old_status = previous.get('status_states') or {}
    cur_status = _status_map(cache_dir)
    data['status_states'] = cur_status
    for svc, state in cur_status.items():
        prev = old_status.get(svc)
        if prev and prev != state:
            new_events.append({
                'at': now, 'kind': 'status', 'key': f'status/{svc}',
                'label': svc[:40], 'repo': '', 'old': prev, 'new': state,
            })

    if new_events:
        events = read_events(cache_dir)
        events.extend(new_events)
        _write_events(cache_dir, events)
    return new_events


def collapse_events(events):
    """Collapse rapid flaps on the same key into one summary transition."""
    grouped = {}
    order = []
    for ev in events:
        key = ev.get('key', '')
        if key not in grouped:
            grouped[key] = {'first': ev, 'last': ev, 'count': 1}
            order.append(key)
        else:
            grouped[key]['last'] = ev
            grouped[key]['count'] += 1
    collapsed = []
    for key in order:
        info = grouped[key]
        first, last, count = info['first'], info['last'], info['count']
        collapsed.append({
            'key': key,
            'kind': last.get('kind', ''),
            'label': last.get('label', key),
            'repo': last.get('repo', ''),
            'pane': last.get('pane', ''),
            'pr': last.get('pr'),
            'from': first.get('old', ''),
            'to': last.get('new', ''),
            'at': last.get('at', 0),
            'flaps': count,
        })
    return sorted(collapsed, key=lambda item: item['at'], reverse=True)


def top_actions(data, limit=3):
    """Rank top unblocking actions across agents, collisions, and PRs."""
    candidates = []
    for col in data.get('collisions', []):
        candidates.append((0, f"Collision · {col['repo']} ({col['count']} shared)", col))
    for pane in data.get('panes', []):
        phase = pane.get('phase', '')
        if phase in ('Needs input', 'Possible stall', 'High context'):
            rank = 0 if phase == 'Needs input' else 1
            candidates.append((rank, f"{phase} · {pane.get('name')} ({pane.get('duration', '0m')})",
                               {'pane': pane.get('pane', ''), 'kind': 'agent', 'repo': ''}))
    for repo, batch in data.get('repos', {}).items():
        if data.get('at', 0) - batch.get('at', 0) >= TTL or repo in data.get('errors', []):
            continue
        for pr in batch.get('prs', []):
            phase = pr_status(pr)
            if phase in ('Conflict', 'CI failed'):
                candidates.append((1, f"{phase} · {repo} #{pr['number']}",
                                   {'repo': repo, 'pr': pr['number'], 'kind': 'pr'}))
            elif phase == 'Ready to ship':
                candidates.append((2, f"Ready to ship · {repo} #{pr['number']}",
                                   {'repo': repo, 'pr': pr['number'], 'kind': 'pr'}))
    candidates.sort(key=lambda item: item[0])
    return [{'rank': r, 'label': lbl, 'meta': meta} for r, lbl, meta in candidates[:limit]]


def summarize(events, data, since_ts=0.0, now=None):
    now = time.time() if now is None else now
    filtered = [e for e in events if e.get('at', 0) >= since_ts]
    timeline = collapse_events(filtered)
    finished = sum(1 for e in timeline if e['to'] in ('done', 'Available'))
    blocked = sum(1 for e in timeline if e['to'] == 'Needs input')
    ready = sum(1 for e in timeline if e['to'] == 'Ready to ship')
    ci_regressed = sum(1 for e in timeline if e['to'] in ('CI failed', 'Conflict'))
    away = age(now - since_ts) if since_ts > 0 else 'all'
    header = (f'WHILE YOU WERE AWAY ({away}) · {finished} finished · '
              f'{blocked} blocked · {ready} ready to ship · {ci_regressed} CI regressed')
    return {
        'header': header,
        'away': away,
        'counts': {'finished': finished, 'blocked': blocked, 'ready': ready, 'ci_regressed': ci_regressed},
        'top': top_actions(data),
        'timeline': timeline,
    }


def should_banner(cache_dir, now=None):
    now = time.time() if now is None else now
    wm = read_watermark(cache_dir)
    if wm <= 0:
        return False
    return (now - wm) >= AWAY_BANNER_SECONDS


def show_briefing(win, cache_dir, data, navigate_fn=None, inspect_fn=None):
    events = read_events(cache_dir)
    wm = read_watermark(cache_dir)
    pos = 0
    message = ''
    while True:
        report = summarize(events, data, wm)
        entries = []
        for act in report['top']:
            entries.append(('TOP  ' + act['label'], act['meta']))
        for ev in report['timeline']:
            flap = f' ({ev["flaps"]}x)' if ev['flaps'] > 1 else ''
            arrow = f"{ev['from']} → {ev['to']}" if ev['from'] else ev['to']
            entries.append((f"Δ    {ev['label']} · {arrow}{flap}", ev))
        pos = max(0, min(pos, max(0, len(entries) - 1)))
        height, width = win.getmaxyx()
        win.erase()

        def draw(y, text, attr=0):
            if 0 <= y < height:
                try:
                    win.addnstr(y, 0, ''.join(c if c.isprintable() else ' ' for c in text),
                                max(0, width - 1), attr)
                except curses.error:
                    pass

        draw(0, report['header'], curses.A_BOLD)
        if not entries:
            draw(2, 'No transitions recorded since last catch-up.')
        count = max(1, height - 5)
        start = max(0, min(pos - count // 2, max(0, len(entries) - count)))
        for idx, (label, _) in enumerate(entries[start:start + count], start):
            draw(2 + idx - start, ('› ' if idx == pos else '  ') + label,
                 curses.A_REVERSE if idx == pos else 0)
        draw(height - 3, message or f'{len(entries)} items · watermark {age(time.time() - wm) if wm else "unset"}')
        draw(height - 2, '↑↓ move  j agent  c checks  g GitHub  a mark caught up  q back')
        try:
            key = win.get_wch()
        except curses.error:
            continue
        message = ''
        if key in ('q', 'Q', '\x1b'):
            return message
        if key in (curses.KEY_UP, curses.KEY_DOWN) and entries:
            pos = max(0, min(len(entries) - 1, pos + (1 if key == curses.KEY_DOWN else -1)))
        elif key in ('a', 'A'):
            wm = ack_watermark(cache_dir)
            message = 'Marked caught up'
        elif entries and key in ('j', 'c', 'g'):
            meta = entries[pos][1]
            if key == 'c' and inspect_fn and meta.get('repo') and meta.get('pr'):
                message = inspect_fn(win, data, meta['repo'], meta['pr']) or ''
            elif key in ('j', 'g') and navigate_fn:
                from ops_dashboard import Row
                row = Row(0, '', meta.get('repo', ''), pane=meta.get('pane', ''),
                          prs=(meta['pr'],) if meta.get('pr') else ())
                if navigate_fn(row, key):
                    return ''
                message = 'No matching target'


def latest_cache_dir(default_dir=None):
    """Return default_dir if it has snapshot.json, else the freshest ops-*/ cache dir."""
    if default_dir and (Path(default_dir) / 'snapshot.json').exists():
        return Path(default_dir)
    root = CONFIG / 'cache'
    if root.is_dir():
        candidates = sorted(root.glob('ops-*/snapshot.json'), key=lambda p: p.stat().st_mtime, reverse=True)
        if candidates:
            return candidates[0].parent
    return Path(default_dir) if default_dir else root


def summary_payload(cache_dir, now=None):
    """Build JSON-serializable briefing and collision radar summary from local cache only."""
    now = time.time() if now is None else now
    cdir = Path(cache_dir)
    data = read(cdir / 'snapshot.json', {})
    events = read_events(cdir)
    wm = read_watermark(cdir)
    report = summarize(events, data, wm, now=now)
    return {
        **report,
        'collisions': data.get('collisions', []),
        'watermark': wm,
        'should_banner': should_banner(cdir, now=now),
    }


def spaces_payload(cache_dir, cfg=None, now=None):
    """Build repo-grouped spaces, worktrees, PRs, collisions, and agent metadata from local cache only."""
    now = time.time() if now is None else now
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    cdir = Path(cache_dir)
    data = read(cdir / 'snapshot.json', {})
    events = read_events(cdir)
    wm = read_watermark(cdir)
    report = summarize(events, data, wm, now=now)

    repo_entries = ops_config.repo_map(cfg)
    batches = data.get('repos', {}) or {}
    trees = data.get('trees', {}) or {}

    repo_keys = list(dict.fromkeys([
        *repo_entries.keys(),
        *[t.get('repo') for t in trees.values() if t.get('repo')],
        *batches.keys(),
    ]))

    trees_by_repo = {}
    for path, tree in trees.items():
        rkey = tree.get('repo')
        if not rkey:
            continue
        local_root = (repo_entries.get(rkey) or {}).get('local_path') or ''
        is_primary = bool(local_root and os.path.realpath(path) == os.path.realpath(local_root))
        trees_by_repo.setdefault(rkey, []).append({
            'path': path,
            'name': Path(path).name,
            'is_primary': is_primary,
            'branch': tree.get('branch', ''),
            'sha': tree.get('sha', ''),
            'dirty': tree.get('dirty'),
            'touched_count': tree.get('touched_count', 0),
            'active': bool(tree.get('active')),
            'prs': list(tree.get('prs') or []),
            'issues': list(tree.get('issues') or []),
            'task': tree.get('task', ''),
            'collisions': list(tree.get('collisions') or []),
        })

    repos_out = []
    for rkey in repo_keys:
        rcfg = repo_entries.get(rkey) or {}
        batch = batches.get(rkey) or {}
        batch_at = batch.get('at', 0)
        stale = (now - batch_at) >= TTL if batch_at else True
        prs_out = []
        for pr in sorted(batch.get('prs') or [], key=priority):
            prs_out.append({
                'number': pr.get('number'),
                'title': pr.get('title', ''),
                'headRefName': pr.get('headRefName', ''),
                'ci': pr.get('ci', '—'),
                'badge': badge(pr),
                'status': pr_status(pr),
                'threads': pr.get('threads', 0),
                'more_threads': bool(pr.get('more_threads')),
                'isDraft': bool(pr.get('isDraft')),
                'links': list(pr.get('links') or []),
                'priority': priority(pr),
            })
        ready_issues = [
            {'number': i.get('number'), 'title': i.get('title', '')}
            for i in (batch.get('issues') or []) if i.get('ready')
        ]
        recent_merged = [
            {'number': m.get('number'), 'title': m.get('title', ''), 'mergedAt': m.get('mergedAt', '')}
            for m in (batch.get('recent') or [])[:5]
        ]
        repo_trees = sorted(
            trees_by_repo.get(rkey, []),
            key=lambda t: (not t['is_primary'], not t['active'], t['name'].lower()),
        )
        repos_out.append({
            'key': rkey,
            'alias': ops_config.repo_alias(rkey, cfg),
            'local_path': rcfg.get('local_path', ''),
            'default_branch': rcfg.get('default_branch', ''),
            'stale': stale,
            'prs': prs_out,
            'ready_issues': ready_issues,
            'recent_merged': recent_merged,
            'trees': repo_trees,
        })

    panes_by_path = {}
    for pane in data.get('panes') or []:
        if not pane.get('kind'):
            continue
        p = pane.get('path') or ''
        key = os.path.realpath(p) if p else ''
        panes_by_path.setdefault(key, []).append({
            'pane': pane.get('pane', ''),
            'identity': pane.get('identity', ''),
            'name': pane.get('name', ''),
            'kind': pane.get('kind', ''),
            'state': pane.get('state', ''),
            'phase': pane.get('phase', ''),
            'task': pane.get('task', ''),
            'duration': pane.get('duration', ''),
            'quiet': pane.get('quiet', ''),
            'ctx_pct': pane.get('ctx_pct'),
            'high_context': bool(pane.get('high_context')),
            'cache_remaining': pane.get('cache_remaining'),
            'cache_expiring': bool(pane.get('cache_expiring')),
            'ports': list(pane.get('ports') or []),
            'runtime': pane.get('runtime', 'tui'),
            'machine': pane.get('machine', 'local'),
        })

    snap_at = data.get('at', 0)
    return {
        'at': snap_at,
        'snapshot_age_seconds': max(0, int(now - snap_at)) if snap_at else None,
        'keep_awake_active': bool(data.get('keep_awake_active')),
        'errors': list(data.get('errors') or []),
        'collisions': list(data.get('collisions') or []),
        'repos': repos_out,
        'panes_by_path': panes_by_path,
        'briefing': {
            'header': report['header'],
            'counts': report['counts'],
            'should_banner': should_banner(cdir, now=now),
        },
    }


if __name__ == '__main__':
    from ops_collect import CACHE, STATE
    cdir = latest_cache_dir(CACHE)
    if '--summary-json' in sys.argv[1:]:
        print(json.dumps(summary_payload(cdir)))
        raise SystemExit(0)
    if '--spaces-json' in sys.argv[1:]:
        print(json.dumps(spaces_payload(cdir)))
        raise SystemExit(0)
    if '--ack' in sys.argv[1:]:
        ts = ack_watermark(cdir)
        print(json.dumps({'ok': True, 'last_seen_at': ts}))
        raise SystemExit(0)

    def _main(win):
        data = read(cdir / 'snapshot.json', read(STATE, {}))
        show_briefing(win, cdir, data)
    curses.wrapper(_main)
