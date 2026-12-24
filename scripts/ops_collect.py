"""One socket-scoped collector. Readers only consume atomic snapshots."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

from ops_abtop import attach_telemetry, poll_abtop
from ops_attention import DEFAULTS, WAITING, format_ttl, settings, track, transitions
from ops_briefing import record_transitions
import ops_config
import ops_core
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
        if str(wid).startswith('hc:'):
            continue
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
        if row.get('cache_remaining'):
            activity_parts.append(f"cache {format_ttl(row['cache_remaining'])}")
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


class KeepAwake:
    """Manage a single PID-bound OS sleep inhibitor while agents are working."""

    def __init__(self, platform=None, which_fn=shutil.which, popen_fn=subprocess.Popen, pid=None):
        self.platform = sys.platform if platform is None else platform
        self.which_fn = which_fn
        self.popen_fn = popen_fn
        self.pid = os.getpid() if pid is None else pid
        self.proc = None
        self.last_active = None

    def _command(self):
        if self.platform == 'darwin' and self.which_fn('caffeinate'):
            return ['caffeinate', '-i', '-w', str(self.pid)]
        if self.platform.startswith('linux') and self.which_fn('systemd-inhibit'):
            return ['systemd-inhibit', '--what=idle', '--who=herdr-ops',
                    '--why=Herdr agents working', 'sleep', 'infinity']
        return None

    @property
    def active(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if self.active:
            return True
        cmd = self._command()
        if not cmd:
            return False
        try:
            self.proc = self.popen_fn(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return True
        except OSError:
            self.proc = None
            return False

    def stop(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
        except (OSError, subprocess.SubprocessError):
            pass

    def update(self, working_count, mode='agent', linger_seconds=30, now=None):
        now = time.monotonic() if now is None else now
        if mode == 'off':
            self.last_active = None
            self.stop()
            return False
        if mode == 'always':
            self.start()
            return self.active
        if working_count > 0:
            self.last_active = now
            self.start()
            return self.active
        if self.active and (self.last_active is None or now - self.last_active >= linger_seconds):
            self.stop()
        return self.active


def filter_push_notices(notices, allowlist):
    if not allowlist:
        return list(notices)
    allowed = set(allowlist)
    selected = []
    for notice in notices:
        phase = notice.rsplit(' · ', 1)[-1] if ' · ' in notice else notice
        if phase in allowed:
            selected.append(notice)
    return selected


def send_push(title, notices, options, urlopen_fn=urllib.request.urlopen, async_send=True):
    """Send metadata-only transition notices to an opt-in ntfy/webhook URL."""
    url = (options or {}).get('push_url') or ''
    if not url or not notices:
        return False
    selected = filter_push_notices(notices, options.get('push_events') or [])
    if not selected:
        return False
    body = ' · '.join(selected[:4])
    if len(selected) > 4:
        body += f' +{len(selected) - 4} more'
    headers = {'Content-Type': 'text/plain; charset=utf-8', 'Title': title}
    for k, v in (options.get('push_headers') or {}).items():
        headers[k] = v

    def _deliver():
        try:
            req = urllib.request.Request(url, data=body.encode('utf-8'), headers=headers, method='POST')
            with urlopen_fn(req, timeout=3):
                pass
        except (OSError, ValueError):
            pass

    if async_send:
        threading.Thread(target=_deliver, daemon=True).start()
    else:
        _deliver()
    return True


def serve():
    prior = read(STATE, {})
    batches = prior.get('repos', {})
    trees, previous, tasks, errors = {}, {}, {}, set()
    refresh = scan = failures = 0
    external = set()
    abtop_sessions = []
    scans = {}
    inhibitor = KeepAwake()
    try:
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
                snap = None
                try:
                    snap = json.loads(run(HERDR, 'api', 'snapshot'))['result']['snapshot']
                    v1_ok = True
                except (OSError, subprocess.SubprocessError, ValueError, KeyError):
                    v1_ok = False
                hc_raw, hc_ok = ops_core.list_terminals()
                if not v1_ok and not hc_ok:
                    failures += 1
                    if failures >= 4:
                        return
                    time.sleep(3)
                    continue
                failures = 0
                if snap is None:
                    snap = {'agents': [], 'panes': [], 'workspaces': []}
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
                    hc_preview = ops_core.normalize_terminals(hc_raw, trees)
                    for hp in hc_preview:
                        if hp['path'] in trees:
                            trees[hp['path']]['active'] = True
                    for path, tree in trees.items():
                        if tree['active'] and path not in scans:
                            default_br = repo_lookup.get(tree['repo'], {}).get('default_branch', '')
                            scans[path] = local.submit(inspect_tree, path, {}, 500, default_br)
                    scan = time.monotonic() + 20
                v1_panes = correlate(snap, trees, batches, links, external)
                hc_panes = ops_core.normalize_terminals(hc_raw, trees)
                panes = ops_core.merge_panes(v1_panes, hc_panes, trees)
                try:
                    options = settings()
                    errors.discard('ops-settings.json')
                except (OSError, ValueError):
                    options = dict(DEFAULTS, notifications=False, push_url='')
                    errors.add('ops-settings.json')
                working_count = sum(1 for p in panes if p.get('kind') and p.get('state') == 'working')
                keep_awake_active = inhibitor.update(
                    working_count,
                    mode=options.get('keep_awake', 'agent'),
                    linger_seconds=options.get('keep_awake_linger_seconds', 30),
                )
                telemetry_meta = attach_telemetry(panes, trees, abtop_sessions, options.get('context_warn_pct', 80))
                workspaces = {w['workspace_id']: w.get('label') for w in snap['workspaces']}
                for hp in hc_panes:
                    workspaces.setdefault(hp['ws'], hp['ws'])
                data = dict(at=time.time(), repos=batches, panes=panes, trees=trees,
                            workspaces=workspaces,
                            fetching=list(tasks), port_collisions=telemetry_meta['port_collisions'],
                            keep_awake_active=keep_awake_active)
                data['errors'] = sorted(errors)
                track(data, prior, options)
                notices = transitions(data, prior, options)
                record_transitions(CACHE, data, prior)
                prior = data
                tmp = STATE.with_suffix('.tmp')
                tmp.write_text(json.dumps(data))
                tmp.replace(STATE)
                if v1_ok:
                    report(data, previous, cfg)
                if notices:
                    title = cfg.get('ops_title', 'Herdr Ops')
                    body = ' · '.join(notices[:2])
                    if len(notices) > 2:
                        body += f' +{len(notices)-2} more'
                    if v1_ok:
                        try:
                            run(HERDR, 'notification', 'show', title, '--body', body,
                                '--sound', 'none', timeout=2)
                        except (OSError, subprocess.SubprocessError):
                            print('Notification unavailable', flush=True)
                    send_push(title, notices, options)
                for _ in range(10):
                    if any(task.done() for task in (*tasks.values(), *scans.values())):
                        break
                    if any((CACHE / flag).exists() for flag in ('refresh', 'inventory')):
                        break
                    time.sleep(.5)
    finally:
        inhibitor.stop()


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'serve':
        serve()
    elif mode == 'bar':
        request()
        print(summary(read(STATE, {})))
    else:
        request(mode)
