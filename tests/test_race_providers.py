"""Offline tests for race provider commands, quota parsing and limit detection."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_race_providers as providers

AGY_USAGE = (
    'Gemini Models\tWeekly Limit Remaining\t98%\t2026-12-28T01:02:02Z\n'
    'Gemini Models\tFive Hour Limit Remaining\t0%\t2026-12-25T06:03:30Z\n'
    'Claude and GPT models\tWeekly Limit Remaining\t100%\t\n'
)


def omp_report(remaining, resets_ms, window='7d'):
    return json.dumps({'reports': [{'provider': 'openai-codex', 'limits': [{
        'label': window,
        'window': {'resetsAt': resets_ms, 'durationMs': 604800000},
        'amount': {'remainingFraction': remaining},
    }]}]})


class CommandTests(unittest.TestCase):
    def test_each_provider_runs_its_own_client_headless(self):
        heads = {name: providers.build_command(name, 'go', {})[:2] for name in providers.PROVIDERS}
        self.assertEqual(heads['claude'], ['claude', '-p'])
        self.assertEqual(heads['agy'], ['agy', '-p'])
        self.assertEqual(heads['codex'], ['omp', '-p'])
        self.assertEqual(heads['opencode'], ['opencode', 'run'])

    def test_no_default_command_bypasses_permissions(self):
        for name in providers.PROVIDERS:
            argv = ' '.join(providers.build_command(name, 'go', {}))
            self.assertNotIn('dangerously', argv)

    def test_configured_command_replaces_default(self):
        cfg = {'codex': {'command': ['codex', 'exec', '{prompt}']}}
        self.assertEqual(providers.build_command('codex', 'go', cfg), ['codex', 'exec', 'go'])

    def test_unknown_provider_rejected(self):
        with self.assertRaises(ValueError):
            providers.build_command('other', 'go', {})

    def test_worker_env_drops_api_keys(self):
        env = providers.worker_env({'ANTHROPIC_API_KEY': 'x', 'ANTHROPIC_AUTH_TOKEN': 'y', 'PATH': '/bin'})
        self.assertEqual(env, {'PATH': '/bin'})


class QuotaTests(unittest.TestCase):
    def test_agy_usage_only_counts_the_gemini_group(self):
        windows = providers.parse_agy_usage(AGY_USAGE)
        self.assertEqual([w['weekly'] for w in windows], [True, False])
        self.assertEqual(windows[1]['remaining'], 0.0)

    def test_exhausted_window_cools_until_reset(self):
        windows = providers.parse_agy_usage(AGY_USAGE)
        reset = windows[1]['resets_at']
        self.assertEqual(providers.cooling_until(windows, reset - 60, 0.2), reset)
        self.assertIsNone(providers.cooling_until(windows, reset + 60, 0.2))

    def test_weekly_reserve_is_held_back(self):
        windows = providers.parse_omp_usage(omp_report(0.15, 2_000_000_000_000))
        self.assertEqual(providers.cooling_until(windows, 1_000.0, 0.2), 2_000_000_000.0)
        self.assertIsNone(providers.cooling_until(windows, 1_000.0, 0.1))

    def test_unreadable_usage_is_not_a_limit(self):
        self.assertEqual(providers.parse_omp_usage('not json'), [])
        self.assertEqual(providers.parse_agy_usage('boom'), [])


class OutcomeTests(unittest.TestCase):
    def test_successful_run_mentioning_rate_limits_is_not_limited(self):
        self.assertEqual(providers.classify(0, 'Added rate limit tests. 429 handled.'), 'ok')

    def test_failed_run_with_limit_text_is_limited(self):
        self.assertEqual(providers.classify(1, 'Error: usage limit reached'), 'limited')

    def test_claude_error_result_with_zero_exit_is_limited(self):
        out = json.dumps({'type': 'result', 'is_error': True, 'result': "You've hit your usage limit"})
        self.assertEqual(providers.classify(0, out), 'limited')

    def test_login_problem(self):
        self.assertEqual(providers.classify(1, 'Refresh token expired (re-login to restore)'), 'auth')

    def test_other_failure(self):
        self.assertEqual(providers.classify(2, 'segfault'), 'failed')

    def test_limit_words_early_in_the_transcript_are_ignored(self):
        output = 'adding rate limit tests\n' + 'ok\n' * 20 + 'AssertionError'
        self.assertEqual(providers.classify(1, output), 'failed')

    def test_agents_cannot_detach_from_the_supervisor(self):
        self.assertIn('--standalone', providers.build_command('opencode', 'go', {}))
        self.assertIn('--no-server', providers.build_command('agy', 'go', {}))

    def test_cloud_credentials_are_dropped(self):
        env = providers.worker_env({'AWS_ACCESS_KEY_ID': 'a', 'GEMINI_API_KEY': 'g', 'HOME': '/h'})
        self.assertEqual(env, {'HOME': '/h'})

    def test_backoff_doubles_to_a_ceiling(self):
        self.assertEqual([providers.backoff_seconds(n) for n in (1, 2, 3, 9)], [1800, 3600, 7200, 18000])


if __name__ == '__main__':
    unittest.main()
