"""Time-boxed autonomous race: the supervisor loop as state transitions.

`tick` takes a state and a world (GitHub, processes, machine) and returns a new
state. All side effects go through the world, so the loop is testable offline.
"""
import json
import os
from pathlib import Path
import subprocess

import ops_race_providers as providers
import ops_race_queue as queue

DAY = 86400
AUTH_COOLDOWN = 3600
JOB_INTERVAL = 1800
LAUNCH_BACKOFF = 600
MAX_LAUNCHES = 10       # per issue, whatever the reason for each retry
MAX_STRIKES = 3         # runs without a pull request before a provider rests
MAX_FIX_RUNS = 3        # per stretch of red main
MERGE_BATCH = 5         # pull requests handed to one merge run
HOST_EXIT_CODES = (97, 126, 127)  # bootstrap failed, not executable, not found
LAUNCH_ERRORS = (OSError, ValueError, subprocess.SubprocessError)
RETRY_KEYS = ('number', 'issue', 'worktree', 'branch')


def empty_state():
    return {'armed': False, 'ends_at': 0.0, 'stopping': '', 'workers': {}, 'retries': {},
            'cooldowns': {}, 'ours': [], 'last_run': {}, 'strikes': {}, 'launches': {},
            'launch_failures': {}, 'backoff': {}, 'fix_runs': 0, 'stall': '', 'steady_since': 0.0, 'merged': [], 'tried': {}}


def arm(state, now, days):
    return {**state, 'armed': True, 'ends_at': now + days * DAY, 'stopping': '', 'launches': {},
            'launch_failures': {}, 'backoff': {}, 'strikes': {}, 'fix_runs': 0, 'steady_since': now}


def request_stop(state, now=False):
    return {**state, 'stopping': 'now' if now else 'drain'}


def load_state(path):
    try:
        return {**empty_state(), **json.loads(Path(path).read_text())}
    except FileNotFoundError:
        return empty_state()


def save_state(path, state):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1))
    os.replace(tmp, path)


def _without(mapping, key):
    return {k: v for k, v in mapping.items() if k != key}


def _with(state, field, key, value):
    return {**state, field: {**state[field], key: value}}


def _drop(state, field, key):
    return {**state, field: _without(state[field], key)}


# --- finishing ------------------------------------------------------------

def _rest(state, provider, now, limits):
    entry = {'limits': limits, 'until': now + providers.backoff_seconds(limits)}
    return _with(state, 'cooldowns', provider, entry)


def _score(state, provider, outcome, now, world):
    """Rest a provider that hit a limit, lost its login or keeps producing nothing."""
    if outcome == 'pr':
        return _drop(_drop(state, 'cooldowns', provider), 'strikes', provider)
    if outcome == 'limited':
        return _rest(state, provider, now, state['cooldowns'].get(provider, {}).get('limits', 0) + 1)
    if outcome in ('auth', 'host'):
        world.notify(f'Race: {provider} needs attention ({outcome})')
        return _with(state, 'cooldowns', provider, {'limits': 0, 'until': now + AUTH_COOLDOWN})
    strikes = state['strikes'].get(provider, 0) + 1
    state = _with(state, 'strikes', provider, strikes)
    if strikes < MAX_STRIKES:
        return state
    world.notify(f'Race: resting {provider} after {strikes} runs without a pull request')
    return _rest(state, provider, now, strikes - MAX_STRIKES + 1)


def _give_up(state, job, number, reason, world):
    world.transition(number, 'agent-failed')
    world.notify(f'Race: gave up on #{number}: {reason}')
    return _drop(state, 'retries', job)


def _outcome(worker, result, world):
    """Return (pull request state or None, outcome name)."""
    pr = world.pr_state(worker['branch']) if 'number' in worker else None
    if pr:
        return pr, 'pr'
    if result['code'] in HOST_EXIT_CODES:
        return None, 'host'
    return None, providers.classify(result['code'], result['output'])


def _finish(state, job, worker, result, world, cfg, now):
    pr, outcome = _outcome(worker, result, world)
    state = _drop(state, 'workers', job)
    if worker.get('batch') and outcome in ('ok', 'failed'):  # it was really attempted
        state = {**state, 'tried': {**state['tried'], **worker['batch']}}
    if 'number' not in worker:
        return state if outcome == 'ok' else _score(state, worker['provider'], outcome, now, world)
    state = _score(state, worker['provider'], outcome, now, world)
    number = worker['number']
    if pr:
        if pr == 'open':
            world.transition(number, 'has-pr')
            state = {**state, 'ours': [*state['ours'], worker['branch']]}
        return _drop(state, 'retries', job)
    attempts = worker['attempts'] + (outcome in ('ok', 'failed'))
    if attempts >= cfg['max_attempts']:
        return _give_up(state, job, number, f'{attempts} failed attempts', world)
    if state['launches'].get(job, 0) >= MAX_LAUNCHES:
        return _give_up(state, job, number, f'{MAX_LAUNCHES} launches without a pull request', world)
    entry = {**{k: worker[k] for k in RETRY_KEYS}, 'attempts': attempts, 'last': worker['provider']}
    return _with(state, 'retries', job, entry)


def _reap(state, world, cfg, now):
    for job, worker in list(state['workers'].items()):
        result = world.poll(worker)
        if result is None and now - worker['started'] > cfg['attempt_seconds']:
            world.kill(worker)
            result = {'code': -1, 'output': 'attempt timed out'}
        if result is not None:
            state = _finish(state, job, worker, result, world, cfg, now)
    return state


def _halt(state, world):
    """Stop now: kill workers, keeping each branch for the next start. Needs no network."""
    for job, worker in list(state['workers'].items()):
        world.kill(worker)
        state = _drop(state, 'workers', job)
        if 'number' in worker:
            entry = {**{k: worker[k] for k in RETRY_KEYS}, 'attempts': worker['attempts']}
            state = _with(state, 'retries', job, entry)
    return state


# --- starting -------------------------------------------------------------

def _available(state, world, cfg, now):
    """Providers outside a cooldown, least busy first."""
    load = [w['provider'] for w in state['workers'].values()]
    ready = [p for p in cfg['providers']
             if state['cooldowns'].get(p, {}).get('until', 0) <= now
             and not world.cooling_until(p, now)]
    return sorted(ready, key=load.count)


def _launch_failed(state, world, job, record, cfg, now):
    """Back off; release a fresh claim, or give the issue up after repeated failures."""
    failures = state['launch_failures'].get(job, 0) + 1
    state = _with(_with(state, 'launch_failures', job, failures), 'backoff', job, now + LAUNCH_BACKOFF)
    if 'number' not in record:
        return {**state, 'last_run': {**state['last_run'], job: now}}
    if failures >= cfg['max_attempts']:
        return _give_up(state, job, record['number'], 'could not start a worker', world)
    if not record.get('branch'):  # no work exists yet, so hand the issue back
        world.transition(record['number'], 'ready')
        return _drop(state, 'retries', job)
    return state


def _start(state, world, job, provider, now, details, record, cfg):
    try:
        launched = world.launch(job, provider, now, details)
    except LAUNCH_ERRORS as error:
        world.notify(f'Race: could not launch {job}: {type(error).__name__}: {error}'[:300])
        return _launch_failed(state, world, job, record, cfg, now)
    worker = {**record, **launched, 'job': job, 'provider': provider, 'started': now}
    state = _drop(_drop(state, 'retries', job), 'launch_failures', job)
    state = _with(state, 'launches', job, state['launches'].get(job, 0) + 1)
    return _with(state, 'workers', job, worker)


def _issue_workers(state):
    return [w for w in state['workers'].values() if 'number' in w]


def _still_wanted(issue):
    if not issue or not issue.get('trusted', True):
        return False
    labels = set(issue['labels'])
    return bool(labels & {'ready', 'in-progress'}) and not labels & (queue.BLOCKING_LABELS - {'in-progress'})


def _prune_retries(state, issues):
    """Forget retries whose issue was closed, held or withdrawn."""
    by_number = {i['number']: i for i in issues}
    keep = {job: r for job, r in state['retries'].items() if _still_wanted(by_number.get(r['number']))}
    return {**state, 'retries': keep}


def _resume(state, world, cfg, provider, now, *, busy, zones, available):
    """Start one waiting retry, preferring a provider other than the one that just ran it."""
    for job, retry in state['retries'].items():
        if state['backoff'].get(job, 0) > now:
            continue
        if retry.get('last') == provider and len(available) > 1:
            continue
        if not queue.allowed(retry['issue'], provider, busy, zones, cfg.get('rules', {})):
            continue
        details = {'issue': retry['issue'], 'resume': retry if retry.get('worktree') else None}
        return _start(state, world, job, provider, now, details, retry, cfg), True
    return state, False


def _claim(state, world, cfg, issues, provider, now, persist, *, open_numbers, busy, zones):
    taken = {w['number'] for w in _issue_workers(state)} | {r['number'] for r in state['retries'].values()}
    taken |= {int(job) for job, until in state['backoff'].items() if until > now and job.isdigit()}
    issue = queue.select(issues, provider=provider, open_numbers=open_numbers, taken=taken,
                         busy=busy + [r['issue'] for r in state['retries'].values()],
                         zones=zones, rules=cfg.get('rules', {}))
    if not issue:
        return state
    job = str(issue['number'])
    record = {'number': issue['number'], 'issue': issue, 'attempts': 0, 'worktree': None, 'branch': None}
    persist(_with(state, 'retries', job, record))  # survives a crash between claim and launch
    if not world.claim(issue['number']):
        return _with(state, 'backoff', job, now + LAUNCH_BACKOFF)
    return _start(state, world, job, provider, now, {'issue': issue}, record, cfg)


def _zones(world, issues):
    try:
        return world.zones(issues)
    except LAUNCH_ERRORS + (AttributeError, TypeError, KeyError) as error:
        world.notify(f'Race: zone command failed ({type(error).__name__}), ignoring zones')
        return {}


def _stall_reason(state, world, cfg, open_prs):
    if not world.has_resources():
        return 'low memory or disk'
    if sum(1 for branch in state['ours'] if branch in open_prs) >= cfg['max_open_prs']:
        return 'open pull request cap reached'
    return ''


def _fill(state, world, cfg, issues, now, persist, *, hold=False):
    """Start retries first, then claim new issues, up to the worker limit."""
    zones = _zones(world, issues)
    open_numbers = {i['number'] for i in issues}
    stall = _stall_reason(state, world, cfg, world.open_prs())
    if stall and stall != state['stall']:
        world.notify(f'Race: paused, {stall}')
    state = {**state, 'stall': stall}
    for _ in range(cfg['max_workers']):
        if len(_issue_workers(state)) >= cfg['max_workers'] or not world.has_resources():
            break
        available = _available(state, world, cfg, now)
        for provider in available:
            busy = [w['issue'] for w in _issue_workers(state)]
            before = len(state['workers'])
            state, resumed = _resume(state, world, cfg, provider, now,
                                     busy=busy, zones=zones, available=available)
            if not resumed and not stall and not hold:
                state = _claim(state, world, cfg, issues, provider, now, persist,
                               open_numbers=open_numbers, busy=busy, zones=zones)
            persist(state)
            if len(state['workers']) > before:
                break
    return state


# --- jobs -----------------------------------------------------------------

def _job_due(state, name, spec, now, claimable, cfg):
    last = state['last_run'].get(name, -1e12)
    if name in state['workers'] or now - last < spec.get('every_seconds', JOB_INTERVAL):
        return False
    return spec.get('when') != 'low_queue' or claimable < 2 * cfg['max_workers']


def _run_job(state, world, name, spec, now, cfg):
    if spec['provider'] not in _available(state, world, {**cfg, 'providers': [spec['provider']]}, now):
        return state
    prompt = spec['prompt']
    if spec.get('when') == 'open_prs':
        open_prs = world.open_prs()
        ours = [f'#{open_prs[b]} ({b})' for b in state['ours'] if b in open_prs]
        if not ours:
            return state
        prompt = prompt.replace('{prs}', ', '.join(ours))
    state = _start(state, world, name, spec['provider'], now, {'prompt': prompt}, {}, cfg)
    return {**state, 'last_run': {**state['last_run'], name: now}}


def _fix_main(state, world, cfg, now):
    fix = cfg.get('jobs', {}).get('fix_main')
    if not fix or state['fix_runs'] >= MAX_FIX_RUNS or not _job_due(state, 'fix_main', fix, now, 0, cfg):
        return state
    state = _run_job(state, world, 'fix_main', fix, now, cfg)
    if 'fix_main' not in state['workers']:
        return state
    if state['fix_runs'] + 1 == MAX_FIX_RUNS:
        world.notify('Race: last automatic attempt to fix main; claims stay paused until it is green')
    return {**state, 'fix_runs': state['fix_runs'] + 1}


def _merge_first(state, world, cfg, now):
    """Run the merge job on pull requests not yet tried. Returns (state, whether to hold new work)."""
    name, spec = next(((n, s) for n, s in cfg.get('jobs', {}).items() if s.get('when') == 'merge_first'),
                      (None, None))
    if not spec:
        return state, False
    if name in state['workers']:
        return state, True
    ready = [c for c in world.merge_candidates(now) if state['tried'].get(str(c['number'])) != c['key']]
    if not ready or state['backoff'].get(name, 0) > now or not world.has_resources():
        return state, False
    batch = ready[:MERGE_BATCH]
    listed = ', '.join(f"#{c['number']} ({c['branch']})" for c in batch)
    state = _run_job(state, world, name, {**spec, 'prompt': spec['prompt'].replace('{prs}', listed)}, now, cfg)
    if name not in state['workers']:  # provider cooling or launch failed: keep working
        return state, False
    worker = {**state['workers'][name], 'batch': {str(c['number']): c['key'] for c in batch}}
    return _with(state, 'workers', name, worker), True


def _release_closed(state, world, now):
    """Record merges and free the disk used by branches whose pull request is no longer open."""
    open_prs = world.open_prs()
    merged = list(state['merged'])
    for branch in state['ours']:
        if branch not in open_prs:
            if world.pr_state(branch) == 'merged':
                merged.append({'branch': branch, 'at': now})
            world.release(branch)
    return {**state, 'ours': [b for b in state['ours'] if b in open_prs], 'merged': merged[-500:]}


def _release_on_exit(state, world, now):
    """A last cleanup that must never keep a stopped race armed."""
    try:
        return _release_closed(state, world, now)
    except LAUNCH_ERRORS:
        return state


def _scaled(state, world, cfg, now):
    """Raise the worker limit once the host has gone long enough without running short."""
    if not cfg.get('scale_to'):
        return state, cfg
    if not world.has_resources():
        return {**state, 'steady_since': now}, cfg
    if now - state['steady_since'] < cfg['scale_after_hours'] * 3600:
        return state, cfg
    return state, {**cfg, 'max_workers': max(cfg['max_workers'], cfg['scale_to'])}


def _sized(state, world, cfg):
    """Fit the worker limit to the memory free right now, never stopping running workers."""
    per_worker = cfg.get('gb_per_worker')
    if not per_worker:
        return cfg
    running = len(_issue_workers(state))
    room = int(max(0, world.free_gb() - cfg['min_free_gb']) // per_worker)
    if not running:
        room = max(1, room)  # has_resources still blocks a launch below the floor
    return {**cfg, 'max_workers': min(cfg['max_workers'], running + room)}


def tick(state, world, cfg, now, persist=lambda state: None):
    """Advance the race by one step and return the new state."""
    if not state['armed']:
        return state
    if state['stopping'] == 'now':  # before anything that needs the network
        state = _halt(state, world)
        persist(state)
    state = _reap(state, world, cfg, now)
    persist(state)
    if now >= state['ends_at'] and not state['stopping']:
        state = request_stop(state)
        world.notify('Race: end date reached, draining')
    if state['stopping']:
        return state if state['workers'] else {**_release_on_exit(state, world, now), 'armed': False}
    state = _release_closed(state, world, now)
    if world.main_is_red():
        return _fix_main(state, world, cfg, now)
    state, cfg = _scaled({**state, 'fix_runs': 0}, world, cfg, now)
    state, hold = _merge_first(state, world, cfg, now)
    persist(state)
    cfg = _sized(state, world, cfg)
    issues = world.issues()
    state = _fill(_prune_retries(state, issues), world, cfg, issues, now, persist, hold=hold)
    open_numbers = {i['number'] for i in issues}
    claimable = sum(queue.is_claimable(i, issues, open_numbers) for i in issues)
    for name, spec in cfg.get('jobs', {}).items():
        if name != 'fix_main' and spec.get('when') != 'merge_first' and not hold and world.has_resources() and _job_due(state, name, spec, now, claimable, cfg):
            state = _run_job(state, world, name, spec, now, cfg)
            persist(state)
    return state
