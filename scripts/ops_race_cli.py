"""Race control: start, stop, status, doctor and the supervisor process.

The CLI writes control.json and the supervisor alone writes state.json, so a stop
request can never be lost to a concurrent state save.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import ops_config
from ops_data import CONFIG, run
import ops_race as race
import ops_race_providers as providers
from ops_race_world import World, free_memory_gb

RUN_DIR = CONFIG / 'cache/race'
POLL_SECONDS = 60


def read_control(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def write_control(path, *, days, now):
    race.save_state(path, {'run_id': now, 'days': days, 'stop': ''})


def write_stop(path, *, now):
    race.save_state(path, {**read_control(path), 'stop': 'now' if now else 'drain'})


def apply_control(state, control):
    run_id = control.get('run_id')
    if not run_id:
        return state
    if run_id != state.get('run_id'):
        state = {**race.arm(state, run_id, control['days']), 'run_id': run_id}
    if control.get('stop'):
        state = race.request_stop(state, now=control['stop'] == 'now')
    return state


def profile_path(config_dir=CONFIG, env=os.environ):
    """A separate race profile, so older installs can keep loading ops-config.json."""
    candidate = config_dir / 'ops-config.race.json'
    return candidate if candidate.exists() and not env.get('HERDR_OPS_CONFIG_PATH') else None


def confirmed(answer):
    return answer == 'YES'


def supervisor_running(run_dir=RUN_DIR):
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / 'supervisor.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(handle, fcntl.LOCK_UN)
    return False


def supervise(cfg):
    """Run until disarmed. A second supervisor exits at once."""
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    lock = (RUN_DIR / 'supervisor.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0
    section = cfg['race']
    installed = [p for p in section['providers']
                 if shutil.which(providers.build_command(p, '', section['commands'])[0])]
    section = {**section, 'providers': installed}
    world = World(cfg, RUN_DIR / 'logs')
    for name in set(cfg['race']['providers']) - set(installed):
        world.notify(f'Race: {name} is not on PATH, not using it')
    state_path, control_path = RUN_DIR / 'state.json', RUN_DIR / 'control.json'
    save = lambda state: race.save_state(state_path, state)
    while True:
        state = None
        try:
            prune_logs(RUN_DIR / 'logs', time.time())
            state = apply_control(race.load_state(state_path), read_control(control_path))
            state = race.tick(state, world, section, time.time(), persist=save)
            save(state)
        except Exception as error:  # an unattended loop must outlive any single bad step
            world.notify(f'Race: step failed ({type(error).__name__}), retrying')
        else:
            if not state['armed']:
                return 0
        time.sleep(POLL_SECONDS)


def prune_logs(log_dir, now, days=7):
    for path in log_dir.glob('*'):
        if path.suffix in ('.log', '.exit') and now - path.stat().st_mtime > days * race.DAY:
            path.unlink(missing_ok=True)


def spawn_supervisor():
    """Start a detached supervisor unless one (or the systemd unit) already runs."""
    if supervisor_running():
        return
    with (RUN_DIR / 'supervisor.log').open('a') as log:
        subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()), 'run'],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)


def status():
    state = race.load_state(RUN_DIR / 'state.json')
    control = read_control(RUN_DIR / 'control.json')
    return {
        'armed': state['armed'], 'stopping': state['stopping'] or control.get('stop', ''),
        'ends_at': state['ends_at'], 'supervisor': supervisor_running(),
        'workers': [{'job': job, 'provider': w['provider'], 'started': w['started']}
                    for job, w in state['workers'].items()],
        'retries': sorted(state['retries']),
        'cooldowns': {p: c['until'] for p, c in state['cooldowns'].items()},
        'paused': state['stall'],
        'merged': [m['at'] for m in state['merged']],
        'open_branches': len(state['ours']),
    }


def format_status(report, now):
    if not report['armed']:
        return 'Race: idle'
    days = max(0, report['ends_at'] - now) / race.DAY
    lines = [f"Race: {'stopping' if report['stopping'] else 'running'}, {days:.1f} days left"
             + ('' if report['supervisor'] else ' — SUPERVISOR NOT RUNNING')]
    lines += [f"  {w['job']:<12} {w['provider']:<9} {int((now - w['started']) / 60)}m"
              for w in report['workers']]
    lines += [f'  cooling {p} until {time.strftime("%a %H:%M", time.localtime(until))}'
              for p, until in report['cooldowns'].items() if until > now]
    lines.append(f"  merged in the last 24h: {sum(1 for at in report['merged'] if now - at < race.DAY)}")
    if report['paused']:
        lines.append(f"  paused: {report['paused']}")
    if report['retries']:
        lines.append(f"  waiting to resume: {', '.join(report['retries'])}")
    return '\n'.join(lines)


# A command per provider that succeeds only when signed in, and text its output must contain.
SIGN_IN = {'claude': (('claude', 'auth', 'status'), ''), 'agy': (('agy', 'usage'), ''),
           'opencode': (('opencode', 'auth', 'list'), 'stored'),
           'codex': (('omp', 'usage', '--json'), 'openai-codex')}


def signed_in(provider, run_fn=run):
    command, expected = SIGN_IN[provider]
    try:
        return expected in run_fn(*command, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False


def gh_supports_slurp(run_fn=run):
    try:
        return '--slurp' in run_fn('gh', 'api', '--help', timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False


def doctor(cfg):
    """Return (ok, label) checks for this host."""
    section = cfg['race']
    repo = next(r for r in cfg['repos'] if r['key'] == section['repo'])
    checks = [(bool(shutil.which(providers.build_command(p, '', section['commands'])[0])), f'{p} client installed')
              for p in section['providers']]
    checks += [(signed_in(p), f'{p} signed in') for p in section['providers']]
    checks += [(bool(shutil.which(tool)), f'{tool} installed') for tool in ('git', 'gh', 'bash')]
    checks.append((Path(repo['local_path'], '.git').exists(), f"checkout at {repo['local_path']}"))
    checks.append((gh_supports_slurp(), 'gh is new enough (api --slurp)'))
    try:
        run('gh', 'auth', 'status', timeout=20)
        checks.append((True, 'gh signed in'))
    except (OSError, subprocess.SubprocessError):
        checks.append((False, 'gh signed in'))
    checks.append((free_memory_gb() >= section['min_free_gb'], f"at least {section['min_free_gb']} GB memory free"))
    if Path(repo['local_path']).is_dir():
        free = shutil.disk_usage(repo['local_path']).free / 1024 ** 3
        checks.append((free >= section['min_disk_gb'], f"at least {section['min_disk_gb']} GB disk free"))
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(prog='ops_race_cli')
    parser.add_argument('command', choices=('start', 'stop', 'status', 'run', 'doctor'))
    parser.add_argument('--days', type=int)
    parser.add_argument('--yes', action='store_true', help='confirmation already given by the caller')
    parser.add_argument('--now', action='store_true', help='stop: kill workers instead of draining')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'status':
        report = status()
        print(json.dumps(report) if args.json else format_status(report, time.time()))
        return 0
    if args.command == 'stop':
        write_stop(RUN_DIR / 'control.json', now=args.now)
        if race.load_state(RUN_DIR / 'state.json')['workers']:
            spawn_supervisor()  # nothing else would act on the request if it died
        print('Race: stop requested')
        return 0
    cfg = ops_config.load(profile_path())
    if not cfg['race']:
        print('No "race" section in ops-config.json', file=sys.stderr)
        return 2
    if args.command == 'run':
        return supervise(cfg)
    checks = doctor(cfg)
    for ok, label in checks:
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
    if args.command == 'doctor' or not all(ok for ok, _ in checks):
        return 0 if all(ok for ok, _ in checks) else 1
    days = args.days or cfg['race']['days']
    question = (f"Start an unattended race on {cfg['race']['repo']} for {days} days? Agents will claim "
                'issues, open pull requests and run merge jobs without asking. Type YES: ')
    if not args.yes and not confirmed(input(question)):
        print('Not started')
        return 1
    write_control(RUN_DIR / 'control.json', days=days, now=time.time())
    spawn_supervisor()
    print('Race: started')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
