"""One socket-scoped collector. Readers only consume atomic snapshots."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time

from ops_abtop import attach_telemetry, poll_abtop
from ops_attention import DEFAULTS, WAITING, settings, track, transitions
from ops_briefing import record_transitions
import ops_config
from ops_data import (CONFIG, HERDR, TTL, badge, correlate, external_paths, github,
                      inspect_tree, inventory, priority, read, run)

session = os.getenv('HERDR_SESSION')
base = CONFIG / 'sessions' / session if session and session != 'default' else CONFIG
socket = os.getenv('HERDR_SOCKET_PATH') or str(base / 'herdr.sock')
CACHE = CONFIG / 'cache' / ('ops-' + hashlib.sha256(socket.encode()).hexdigest()[:16])
STATE = CACHE / 'snapshot.json'


def request(event=''):
    CACHE.mkdir(parents=True, exist_ok=True)
    if event in ('refresh', 'inventory'):
        (CACHE / event).touch()
    with (CACHE / 'lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with (CACHE / 'collector.log').open('a') as log:
            subprocess.Popen([sys.executable, '-B', __file__, 'serve'],
                             pass_fds=(lock.fileno(),), start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=CACHE)


def summary(data, cfg=None):
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    batches = data.get('repos', {})
    repo_keys = [r['key'] for r in cfg.get('repos', [])]
    allowed = set(repo_keys)
    active_batches = {k: v for k, v in batches.items() if k in allowed} if allowed else batches
    agents = [a for a in data.get('panes', []) if a['kind']]
    waiting = sum(a['state'] in WAITING for a in agents)
    collisions = len(data.get('collisions', []))
    prs = [pr for b in active_batches.values() for pr in b['prs']]
    failed = sum(pr['ci'] in ('ERROR', 'FAILURE') for pr in prs)
    ready = sum(i['ready'] for b in active_batches.values() for i in b['issues'])
    stale = bool(repo_keys) and any(time.time() - batches.get(r, {}).get('at', 0) >= TTL for r in repo_keys)
    prefix = f'{len(agents)} agents · {waiting} waiting'
    if collisions:
        prefix += f' · ⚡{collisions}'
    if time.time() - data.get('at', 0) > 30:
        prefix = 'agents offline'
    if not repo_keys:
        return prefix + ' · no repos configured'
    return prefix + (' · GitHub stale' if stale else
                     f' · {len(prs)} PRs · {failed} failing · {ready} ready')


def tokens(row, tree, batch, cfg=None):
    if not tree:
        return '', ''
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    dirty = tree.get('dirty')
    local = 'dirty ' + str(dirty) if dirty else ('clean' if dirty == 0 else '')
    stage = row['state'] or ('detached' if not tree['branch'] else 'wt')
    if tree.get('collisions'):
        count = sum(c['count'] for c in tree['collisions'])
        return stage, f'⚡ overlap ({count})'
    if time.time() - batch.get('at', 0) >= TTL:
        return stage, local
    prs = [p for p in batch['prs'] if p['number'] in tree['prs']]
    if prs:
        pr = min(prs, key=priority)
        links = tree['issues']
        issue = f'#{links[0]}→' if links else ''
        more = f'+{len(prs)-1}' if len(prs) > 1 else ''
        return issue + '#' + str(pr['number']) + more, badge(pr)
    if tree['issues']:
        return '#' + str(tree['issues'][0]), stage
    repo_entry = ops_config.repo_map(cfg).get(tree['repo'], {})
    local_root = repo_entry.get('local_path')
    if local_root and os.path.realpath(row['path']) == os.path.realpath(local_root):
        sf = cfg.get('status_feed')
        if sf and sf.get('repo') == tree['repo']:
            services = read(CONFIG / 'cache/status-summary.json', [])
            if services:
                return 'prod', f"{sum(s.get('status') == 'up' for s in services)}/{len(services)} up"
        return f"{len(batch['prs'])} PRs", f"{sum(i['ready'] for i in batch['issues'])} ready"
    return stage, local


def report(data, previous, cfg=None):
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    source_name = cfg.get('metadata_source', 'herdr-ops')
    chosen = {}
    for row in sorted(data['panes'], key=lambda r: (r['state'] in WAITING, bool(r['kind']),
                                                   r['focused']), reverse=True):
        chosen.setdefault(row['ws'], row)
    for wid in data['workspaces']:
        row = chosen.get(wid, {})
        tree = data['trees'].get(row.get('path'), {})
        batch = data['repos'].get(tree.get('repo'), {})
        values = tokens(row, tree, batch, cfg)
        activity_parts = []
        if tree.get('collisions'):
            activity_parts.append(f"⚡ overlap ({sum(c['count'] for c in tree['collisions'])})")
        if row.get('phase'):
            activity_parts.append(row['phase'] + ' · ' + row['duration'])
        if row.get('ctx_pct') is not None:
            activity_parts.append(f"ctx {int(round(row['ctx_pct']))}%")
        activity = ' · '.join(activity_parts)
        title = ''.join(c if c.isprintable() else ' ' for c in row.get('task', ''))
        values += (title[:75], activity)
        last, when = previous.get(wid, (None, 0))
        if values == last and time.time() - when < 45:
            continue
        args = [HERDR, 'workspace', 'report-metadata', wid, '--source', source_name,
                '--ttl-ms', '90000']
        for key, value in zip(('stage', 'meta', 'task', 'activity'), values):
            args.extend(['--token', key + '=' + value] if value else ['--clear-token', key])
        try:
            run(*args, timeout=2)
            previous[wid] = values, time.time()
        except (OSError, subprocess.SubprocessError):
            continue


def consume(name):
    try:
        (CACHE / name).unlink()
        return True
    except FileNotFoundError:
        return False


def overrides():
    path = CONFIG / 'ops-links.json'
    if not path.exists():
        return {}
    links = read(path, None)
    if not isinstance(links, dict):
        raise ValueError()
    for entry in links.values():
        if not isinstance(entry, dict) or not isinstance(entry.get('task', ''), str):
            raise ValueError()
        for field in ('issues', 'prs'):
            nums = entry.get(field, [])
            if not isinstance(nums, list) or any(type(n) is not int or n <= 0 for n in nums):
                raise ValueError()
    return links


def publish_results(batches, tasks, errors):
    for repo, task in list(tasks.items()):
        if task.done():
            del tasks[repo]
            try:
                batches[repo] = task.result()
                errors.discard(repo)
            except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError) as exc:
                print(repo, type(exc).__name__, flush=True)
                errors.add(repo)


def serve():
    prior = read(STATE, {})
    batches = prior.get('repos', {})
    trees, previous, tasks, errors = {}, {}, {}, set()
    refresh = scan = failures = 0
    external = set()
    abtop_sessions = []
    scans = {}
    with ThreadPoolExecutor(max_workers=3) as pool, ThreadPoolExecutor(max_workers=3) as local:
        while True:
            cfg, cfg_err = ops_config.load_safe()
            if cfg_err:
                errors.add('ops-config.json')
            else:
                errors.discard('ops-config.json')
            repo_keys = [r['key'] for r in cfg.get('repos', [])]
            allowed = set(repo_keys)
            for old_key in list(batches):
                if old_key not in allowed:
                    del batches[old_key]
                    errors.discard(old_key)
            repo_lookup = ops_config.repo_map(cfg)
            manual = consume('refresh')
            registry = consume('inventory') or manual
            if manual:
                previous.clear()
            publish_results(batches, tasks, errors)
            if manual or time.monotonic() >= refresh:
                for repo in repo_keys:
                    if repo not in tasks:
                        tasks[repo] = pool.submit(github, repo)
                refresh = time.monotonic() + 90
            try:
                snap = json.loads(run(HERDR, 'api', 'snapshot'))['result']['snapshot']
                failures = 0
            except (OSError, subprocess.SubprocessError, ValueError, KeyError):
                failures += 1
                if failures >= 4:
                    return
                time.sleep(3)
                continue
            if registry or not trees:
                try:
                    trees = inventory(cfg)
                    errors.discard('inventory')
                except (OSError, subprocess.SubprocessError):
                    errors.add('inventory')
            try:
                links = overrides()
                errors.discard('ops-links.json')
            except ValueError:
                links = {}
                errors.add('ops-links.json')
            for path, task in list(scans.items()):
                if task.done():
                    del scans[path]
                    if path in trees:
                        trees[path].update(task.result())
            if registry or time.monotonic() >= scan:
                external = external_paths(trees)
                abtop_sessions = poll_abtop()
                correlate(snap, trees, batches, links, external)
                for path, tree in trees.items():
                    if tree['active'] and path not in scans:
                        default_br = repo_lookup.get(tree['repo'], {}).get('default_branch', '')
                        scans[path] = local.submit(inspect_tree, path, {}, 500, default_br)
                scan = time.monotonic() + 20
            panes = correlate(snap, trees, batches, links, external)
            try:
                options = settings()
                errors.discard('ops-settings.json')
            except (OSError, ValueError):
                options = dict(DEFAULTS, notifications=False)
                errors.add('ops-settings.json')
            telemetry_meta = attach_telemetry(panes, trees, abtop_sessions, options.get('context_warn_pct', 80))
            data = dict(at=time.time(), repos=batches, panes=panes, trees=trees,
                        workspaces={w['workspace_id']: w.get('label') for w in snap['workspaces']},
                        fetching=list(tasks), port_collisions=telemetry_meta['port_collisions'])
            data['errors'] = sorted(errors)
            track(data, prior, options)
            notices = transitions(data, prior, options)
            record_transitions(CACHE, data, prior)
            prior = data
            tmp = STATE.with_suffix('.tmp')
            tmp.write_text(json.dumps(data))
            tmp.replace(STATE)
            report(data, previous, cfg)
            if notices:
                body = ' · '.join(notices[:2])
                if len(notices) > 2:
                    body += f' +{len(notices)-2} more'
                try:
                    run(HERDR, 'notification', 'show', cfg.get('ops_title', 'Herdr Ops'), '--body', body,
                        '--sound', 'none', timeout=2)
                except (OSError, subprocess.SubprocessError):
                    print('Notification unavailable', flush=True)
            for _ in range(10):
                if any(task.done() for task in (*tasks.values(), *scans.values())):
                    break
                if any((CACHE / flag).exists() for flag in ('refresh', 'inventory')):
                    break
                time.sleep(.5)


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'serve':
        serve()
    elif mode == 'bar':
        request()
        print(summary(read(STATE, {})))
    else:
        request(mode)
