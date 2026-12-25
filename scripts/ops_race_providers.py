"""Race providers: headless commands, quota windows and outcome classification.

Each subscription runs in a client its vendor supports. Permission-bypass flags are
deliberately absent from the defaults; override `commands` in the race config if needed.
"""
from datetime import datetime
import json

PROVIDERS = ('claude', 'agy', 'codex', 'opencode')

DEFAULT_COMMANDS = {
    'claude': ['claude', '-p', '{prompt}', '--output-format', 'json', '--permission-mode', 'auto'],
    'agy': ['agy', '-p', '{prompt}', '--mode', 'auto', '--no-server'],
    'codex': ['omp', '-p', '{prompt}', '--model', 'openai-codex/gpt-6.3-astra',
              '--smol', 'openai-codex/gpt-6-luna', '--slow', 'openai-codex/gpt-6.3-astra',
              '--plan', 'openai-codex/gpt-6.3-astra', '--approval-mode', 'write'],
    'opencode': ['opencode', 'run', '--standalone', '--format', 'json', '{prompt}'],
}

# A set API key would silently switch a subscription client to metered billing.
BLOCKED_ENV = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'OPENAI_API_KEY', 'GEMINI_API_KEY',
               'GOOGLE_API_KEY', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX')
BLOCKED_PREFIXES = ('AWS_',)  # cloud credentials an unattended agent has no use for

LIMIT_MARKERS = ('rate limit', 'rate_limit', 'usage limit', 'quota exceeded', 'quota_exceeded',
                 'too many requests', 'resource_exhausted', ' 429', 'limit reached', 'hit your limit')
AUTH_MARKERS = ('re-login', 'please log in', 'not logged in', 'refresh token expired',
                'authentication_error', 'invalid api key', ' 401')

BASE_BACKOFF = 1800
MAX_BACKOFF = 18000


def build_command(provider, prompt, commands):
    if provider not in PROVIDERS:
        raise ValueError(f'Unknown race provider: {provider}')
    template = (commands.get(provider) or {}).get('command') or DEFAULT_COMMANDS[provider]
    return [prompt if part == '{prompt}' else part for part in template]


def worker_env(env):
    return {key: value for key, value in env.items()
            if key not in BLOCKED_ENV and not key.startswith(BLOCKED_PREFIXES)}


def _epoch(text):
    try:
        return datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()
    except ValueError:
        return 0.0


def parse_agy_usage(text):
    """Windows for the Gemini group of `agy usage` (tab separated)."""
    windows = []
    for line in text.splitlines():
        fields = line.split('\t')
        if len(fields) < 4 or not fields[0].startswith('Gemini'):
            continue
        try:
            remaining = float(fields[2].rstrip('%')) / 100
        except ValueError:
            continue
        windows.append({'weekly': 'Weekly' in fields[1], 'remaining': remaining,
                        'resets_at': _epoch(fields[3])})
    return windows


def parse_omp_usage(text, provider='openai-codex'):
    """Windows for one provider from `omp usage --json` (reset times in ms)."""
    try:
        reports = json.loads(text)['reports']
        limits = [limit for report in reports if report['provider'] == provider
                  for limit in report['limits']]
        return [{'weekly': limit['window'].get('durationMs', 0) > 86_400_000,
                 'remaining': float(limit['amount']['remainingFraction']),
                 'resets_at': limit['window']['resetsAt'] / 1000} for limit in limits]
    except (ValueError, KeyError, TypeError):
        return []


def cooling_until(windows, now, weekly_reserve):
    """Latest reset among exhausted windows, or None when the provider may run."""
    blocked = [w['resets_at'] for w in windows
               if w['resets_at'] > now
               and w['remaining'] <= (weekly_reserve if w['weekly'] else 0)]
    return max(blocked) if blocked else None


def _error_text(code, output):
    """Text that may be scanned for limits: only output from a run that reported failure."""
    if code != 0:  # the CLI's own error comes last; earlier lines are the agent's work
        return '\n'.join(output.strip().splitlines()[-5:])[-2000:]
    for line in reversed(output.strip().splitlines()[-20:]):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and (event.get('is_error') or event.get('type') == 'error'):
            return line
    return ''


def classify(code, output):
    """One of ok, limited, auth, failed."""
    text = _error_text(code, output)
    lowered = f' {text.lower()}'
    if any(marker in lowered for marker in LIMIT_MARKERS):
        return 'limited'
    if any(marker in lowered for marker in AUTH_MARKERS):
        return 'auth'
    return 'failed' if text or code != 0 else 'ok'


def backoff_seconds(limits):
    return min(MAX_BACKOFF, BASE_BACKOFF * 2 ** (max(1, limits) - 1))
