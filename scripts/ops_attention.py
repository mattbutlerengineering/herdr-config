"""Activity estimates, collision radar, and change-only local notifications."""
import json
import time

from ops_data import CONFIG, TTL, priority

WAITING = ('blocked', 'waiting', 'needs_input', 'awaiting_input')
DEFAULT_ZONES = [
    'prisma/migrations/',
    'prisma/schema.prisma',
    'pnpm-lock.yaml',
    'package-lock.json',
    'yarn.lock',
    'package.json',
]
DEFAULT_REVIEWER_MAP = {
    'claude': 'codex',
    'codex': 'claude',
    'agy': 'codex',
    '': 'codex',
}
DEFAULTS = dict(
    stall_minutes=20,
    abandoned_minutes=120,
    cooldown_minutes=30,
    quiet_start=22,
    quiet_end=8,
    notifications=True,
    context_warn_pct=80,
    keep_awake='agent',
    keep_awake_linger_seconds=30,
    cache_ttl_seconds=300,
    cache_warn_seconds=60,
    push_url='',
    push_headers={},
    push_events=[],
    exclusive_zones=list(DEFAULT_ZONES),
    reviewer_map=dict(DEFAULT_REVIEWER_MAP),
)
KEEP_AWAKE_MODES = ('agent', 'always', 'off')


def settings():
    path = CONFIG / 'ops-settings.json'
    if not path.exists():
        return json.loads(json.dumps(DEFAULTS))
    options = json.loads(path.read_text())
    if not isinstance(options, dict):
        raise ValueError()
    for key, value in options.items():
        if key not in DEFAULTS:
            raise ValueError()
        if key == 'exclusive_zones':
            if not isinstance(value, list) or not all(isinstance(z, str) and z for z in value):
                raise ValueError()
            continue
        if key == 'reviewer_map':
            if not isinstance(value, dict) or not all(
                    isinstance(k, str) and isinstance(v, str) and v for k, v in value.items()):
                raise ValueError()
            continue
        if key == 'push_headers':
            if not isinstance(value, dict) or not all(
                    isinstance(k, str) and k and isinstance(v, str)
                    and '\r' not in k and '\n' not in k
                    and '\r' not in v and '\n' not in v
                    for k, v in value.items()):
                raise ValueError()
            continue
        if key == 'push_events':
            if not isinstance(value, list) or not all(isinstance(e, str) and e for e in value):
                raise ValueError()
            continue
        if type(value) is not type(DEFAULTS[key]):
            raise ValueError()
        if key == 'keep_awake' and value not in KEEP_AWAKE_MODES:
            raise ValueError()
        if key == 'push_url' and value:
            if not value.startswith(('http://', 'https://')) or any(ch.isspace() or ord(ch) < 32 for ch in value):
                raise ValueError()
        if key in ('keep_awake_linger_seconds', 'cache_ttl_seconds', 'cache_warn_seconds') and value < 0:
            raise ValueError()
        if key.startswith('quiet') and not 0 <= value <= 23:
            raise ValueError()
        if key.endswith('minutes') and value < 1:
            raise ValueError()
        if key == 'context_warn_pct' and not 1 <= value <= 100:
            raise ValueError()
    merged = json.loads(json.dumps(DEFAULTS))
    merged.update(options)
    return merged


def age(seconds):
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return f'{minutes}m'
    return f'{minutes // 60}h{minutes % 60:02}'


def format_ttl(seconds):
    secs = max(0, int(seconds))
    if secs >= 60:
        return f'{secs // 60}m{secs % 60:02d}s'
    return f'{secs}s'


def pr_status(pr):
    if pr['mergeable'] == 'CONFLICTING':
        return 'Conflict'
    if pr['ci'] in ('ERROR', 'FAILURE'):
        return 'CI failed'
    if pr.get('threads') or pr.get('more_threads'):
        return 'Review threads'
    if pr['reviewDecision'] == 'CHANGES_REQUESTED':
        return 'Changes requested'
    if pr['ci'] in ('PENDING', 'EXPECTED'):
        return 'Verifying'
    if priority(pr) == 2:
        return 'Ready to ship' if pr.get('mergeStateStatus') == 'CLEAN' and pr['mergeable'] == 'MERGEABLE' else 'Approved'
    return 'Implementing' if pr['isDraft'] else 'Review'


def _matched_zones(paths, zones):
    matched = set()
    for p in paths:
        for zone in zones:
            if (zone.endswith('/') and p.startswith(zone)) or p == zone:
                matched.add(zone)
    return matched


def detect_collisions(data, options=None):
    """Detect exact-file and exclusive-zone overlaps across active worktrees in each repo."""
    zones = (options or DEFAULTS).get('exclusive_zones', DEFAULT_ZONES)
    by_repo = {}
    for path, tree in data.get('trees', {}).items():
        tree['collisions'] = []
        if not tree.get('active'):
            continue
        touched = tree.get('touched') or []
        if not touched:
            continue
        by_repo.setdefault(tree['repo'], []).append((path, tree, set(touched)))
    collisions = []
    for repo, entries in by_repo.items():
        entries.sort(key=lambda item: item[0])
        for i in range(len(entries)):
            path_a, tree_a, files_a = entries[i]
            zones_a = _matched_zones(files_a, zones)
            for j in range(i + 1, len(entries)):
                path_b, tree_b, files_b = entries[j]
                shared_files = sorted(files_a.intersection(files_b))
                shared_zones = sorted(zones_a.intersection(_matched_zones(files_b, zones)))
                if not shared_files and not shared_zones:
                    continue
                key = f'{repo}:{path_a}|{path_b}'
                record = {
                    'key': key,
                    'repo': repo,
                    'paths': [path_a, path_b],
                    'branches': [tree_a.get('branch') or tree_a.get('sha', '')[:8],
                                 tree_b.get('branch') or tree_b.get('sha', '')[:8]],
                    'files': shared_files[:50],
                    'zones': shared_zones,
                    'count': len(shared_files) + len(shared_zones),
                }
                collisions.append(record)
                tree_a['collisions'].append({'with': path_b, 'branch': record['branches'][1],
                                             'files': record['files'], 'zones': shared_zones,
                                             'count': record['count']})
                tree_b['collisions'].append({'with': path_a, 'branch': record['branches'][0],
                                             'files': record['files'], 'zones': shared_zones,
                                             'count': record['count']})
    data['collisions'] = collisions
    return collisions


def track(data, previous, options):
    now = data['at']
    # A gap in observation cannot establish inactivity.
    old = {p.get('identity'): p for p in previous.get('panes', [])} if 0 <= now - previous.get('at', 0) < 60 else {}
    for pane in data['panes']:
        if not pane['kind']:
            continue
        tree = data['trees'].get(pane['path'], {})
        last = old.get(pane['identity'], {})
        state = pane['state']
        signal = [state, pane['revision'], pane['path'], tree.get('sha'), tree.get('branch')]
        # Registry refreshes briefly omit dirty counts while status runs.
        dirty = tree.get('dirty')
        if dirty is None:
            dirty = last.get('last_dirty')
        pane['last_dirty'] = dirty
        pane['edited'] = tree.get('edited', last.get('edited'))
        signal.extend((dirty, pane['edited'], pane.get('scroll')))
        pane['signal'] = signal
        pane['since'] = last['since'] if state == last.get('state') and 'since' in last else now
        pane['activity'] = last['activity'] if signal == last.get('signal') else now
        inactive = now - pane['activity']
        batch = data['repos'].get(tree.get('repo'), {})
        fresh = now - batch.get('at', 0) < TTL
        prs = [p for p in batch.get('prs', []) if p['number'] in tree['prs']] if fresh else []
        pr = min(prs, key=priority) if prs else None
        issues = tree.get('issues', [])
        issue = next((i for i in batch.get('issues', []) if i['number'] in issues), None) if fresh else None
        task = issue or pr
        pane['task'] = tree.get('task') or (f"#{task['number']} {task['title']}" if task else '')
        warn_pct = options.get('context_warn_pct', 80)
        ctx = pane.get('ctx_pct')
        high_ctx = ctx is not None and ctx >= warn_pct
        pane['high_context'] = high_ctx
        if state in WAITING:
            phase = 'Needs input'
        elif state == 'working' and inactive >= options['stall_minutes'] * 60:
            phase = 'Possible stall'
        elif state in ('done', 'idle') and dirty and inactive >= options['abandoned_minutes'] * 60:
            phase = 'Check idle edits'
        elif high_ctx:
            phase = 'High context'
        elif pr:
            phase = pr_status(pr)
        elif (state in ('done', 'idle') and fresh and dirty == 0 and not tree['prs']
              and tree['repo'] not in data['errors'] and not pane['task']):
            phase = 'Available'
        else:
            phase = 'Implementing' if state == 'working' else state
        pane['phase'] = phase
        pane['duration'] = age(now - pane['since'])
        pane['quiet'] = age(inactive)
        cache_ref = now if state == 'working' else last.get('cache_ref_at')
        pane['cache_ref_at'] = cache_ref
        cache_ttl = options.get('cache_ttl_seconds', 300)
        cache_warn = options.get('cache_warn_seconds', 60)
        if cache_ttl > 0 and state != 'working' and cache_ref:
            remaining = int(cache_ttl - (now - cache_ref))
            if remaining > 0:
                pane['cache_remaining'] = remaining
                pane['cache_expiring'] = remaining <= cache_warn
            else:
                pane['cache_remaining'] = None
                pane['cache_expiring'] = False
        else:
            pane['cache_remaining'] = None
            pane['cache_expiring'] = False
    detect_collisions(data, options)


def inbox(data):
    """Stable keys also identify transitions for notification suppression."""
    result = {}
    for col in data.get('collisions', []):
        result['collision/' + col['key']] = ('Collision', f"{col['repo']} overlap ({col['count']})")
    for pane in data['panes']:
        phase = pane.get('phase')
        if phase in ('Needs input', 'Possible stall', 'Check idle edits', 'High context', 'Available'):
            result['agent/' + pane['identity']] = (phase, pane['name'])
    for repo, batch in data['repos'].items():
        if data['at'] - batch['at'] >= TTL or repo in data['errors']:
            continue
        for pr in batch['prs']:
            phase = pr_status(pr)
            if priority(pr) in (0, 1) or phase == 'Ready to ship':
                result[f"{repo}/{pr['number']}"] = (phase, f"{repo} #{pr['number']}")
    return result


def transitions(data, previous, options):
    now = data['at']
    start, end = options['quiet_start'], options['quiet_end']
    hour = time.localtime(now).tm_hour
    quiet = start <= hour < end if start <= end else hour >= start or hour < end
    events = inbox(data)
    before = previous.get('alerts', {})
    alerts = {key: phase for key, (phase, _) in events.items()}
    pending = []
    window = options['cooldown_minutes'] * 60
    sent = {k: t for k, t in previous.get('sent', {}).items() if now - t < window}
    # Preserve baselines during outages and suppress the initial load of each repo.
    known = set(previous.get('observed', [])) if 0 <= now - previous.get('at', 0) < 60 else set()
    for key, phase in before.items():
        repo = key.split('/')[0]
        if repo not in ('agent', 'collision') and (repo in data['errors'] or now - data['repos'].get(repo, {}).get('at', 0) >= TTL):
            alerts[key] = phase
    for key, (phase, label) in events.items():
        category = key.split('/')[0]
        token = key + '/' + phase
        if (options['notifications'] and not quiet and category in known
                and before.get(key) != phase and token not in sent):
            pending.append(f'{label} · {phase}')
            sent[token] = now
    known.add('agent')
    known.add('collision')
    known.update(r for r, b in data['repos'].items() if now - b['at'] < TTL and r not in data['errors'])
    data.update(alerts=alerts, sent=sent, observed=sorted(known))
    return pending
