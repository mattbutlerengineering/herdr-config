"""Activity estimates and change-only local notifications."""
import json
import time

from ops_data import CONFIG, TTL, priority

WAITING = ('blocked', 'waiting', 'needs_input', 'awaiting_input')
DEFAULTS = dict(stall_minutes=20, abandoned_minutes=120, cooldown_minutes=30,
                quiet_start=22, quiet_end=8, notifications=True)


def settings():
    path = CONFIG / 'ops-settings.json'
    if not path.exists():
        return DEFAULTS
    options = json.loads(path.read_text())
    if not isinstance(options, dict):
        raise ValueError()
    for key, value in options.items():
        if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
            raise ValueError()
        if key.startswith('quiet') and not 0 <= value <= 23:
            raise ValueError()
        if key.endswith('minutes') and value < 1:
            raise ValueError()
    return {**DEFAULTS, **options}


def age(seconds):
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return f'{minutes}m'
    return f'{minutes // 60}h{minutes % 60:02}'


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
        if state in WAITING:
            phase = 'Needs input'
        elif state == 'working' and inactive >= options['stall_minutes'] * 60:
            phase = 'Possible stall'
        elif state in ('done', 'idle') and dirty and inactive >= options['abandoned_minutes'] * 60:
            phase = 'Check idle edits'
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


def inbox(data):
    """Stable keys also identify transitions for notification suppression."""
    result = {}
    for pane in data['panes']:
        phase = pane.get('phase')
        if phase in ('Needs input', 'Possible stall', 'Check idle edits', 'Available'):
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
        if repo != 'agent' and (repo in data['errors'] or now - data['repos'].get(repo, {}).get('at', 0) >= TTL):
            alerts[key] = phase
    for key, (phase, label) in events.items():
        category = key.split('/')[0]
        token = key + '/' + phase
        if (options['notifications'] and not quiet and category in known
                and before.get(key) != phase and token not in sent):
            pending.append(f'{label} · {phase}')
            sent[token] = now
    known.add('agent')
    known.update(r for r, b in data['repos'].items() if now - b['at'] < TTL and r not in data['errors'])
    data.update(alerts=alerts, sent=sent, observed=sorted(known))
    return pending
