"""Validation and defaults for the `race` section of ops-config.json."""
from ops_race_providers import PROVIDERS

DEFAULTS = {
    'repo': '',
    'providers': list(PROVIDERS),
    'max_workers': 2,
    'max_open_prs': 6,
    'scale_to': 0,
    'scale_after_hours': 24,
    'gb_per_worker': 0,
    'attempt_seconds': 7200,
    'max_attempts': 2,
    'days': 30,
    'min_free_gb': 4,
    'min_disk_gb': 30,
    'weekly_reserve': 0.2,
    'trusted_associations': ['OWNER', 'MEMBER', 'COLLABORATOR'],
    'trusted_logins': [],
    'gate_workflows': ['CI'],
    'rules': {},
    'commands': {},
    'jobs': {},
    'transition_cmd': None,
    'zone_cmd': None,
}
JOB_WHEN = ('always', 'low_queue', 'open_prs', 'merge_first')


def _string_list(value):
    return isinstance(value, list) and all(isinstance(v, str) and v for v in value)


def _check(ok, message):
    if not ok:
        raise ValueError(f'race.{message}')


def validate(raw, repo_keys):
    _check(isinstance(raw, dict), 'must be an object')
    unknown = set(raw) - set(DEFAULTS)
    _check(not unknown, f'has unknown keys: {sorted(unknown)}')
    cfg = {**DEFAULTS, **raw}
    _check(cfg['repo'] in repo_keys, 'repo must name one of the configured repos')
    _check(_string_list(cfg['providers']) and set(cfg['providers']) <= set(PROVIDERS),
           f'providers must be chosen from {list(PROVIDERS)}')
    for key in ('max_workers', 'max_open_prs', 'attempt_seconds', 'max_attempts', 'days'):
        _check(type(cfg[key]) is int and cfg[key] > 0, f'{key} must be a positive integer')
    for key in ('min_free_gb', 'min_disk_gb', 'weekly_reserve', 'scale_to', 'scale_after_hours', 'gb_per_worker'):
        _check(type(cfg[key]) in (int, float) and cfg[key] >= 0, f'{key} must not be negative')
    for key in ('rules', 'commands', 'jobs'):
        _check(isinstance(cfg[key], dict), f'{key} must be an object')
    for name, spec in cfg['commands'].items():
        _check(name in PROVIDERS and isinstance(spec, dict) and _string_list(spec.get('command')),
               f'commands.{name} needs a command list for a known provider')
    for name, spec in cfg['jobs'].items():
        _check(isinstance(spec, dict) and spec.get('provider') in PROVIDERS
               and isinstance(spec.get('prompt'), str) and spec['prompt']
               and spec.get('when', 'always') in JOB_WHEN,
               f'jobs.{name} needs provider, prompt and an optional when in {list(JOB_WHEN)}')
    for key in ('transition_cmd', 'zone_cmd'):
        _check(cfg[key] is None or _string_list(cfg[key]), f'{key} must be a list of strings')
    return cfg
