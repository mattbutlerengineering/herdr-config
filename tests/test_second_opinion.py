"""Offline tests for cross-vendor read-only Second Opinion review split."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_second_opinion as so


class SecondOpinionTests(unittest.TestCase):
    def test_choose_different_vendor(self):
        which = lambda v: v in ('codex', 'claude', 'agy')
        self.assertEqual(so.choose_reviewer('claude', which_fn=which), 'codex')
        self.assertEqual(so.choose_reviewer('codex', which_fn=which), 'claude')
        self.assertEqual(so.choose_reviewer('agy', which_fn=which), 'codex')
        # Fallback when preferred vendor missing
        only_agy = lambda v: v in ('codex', 'agy')
        self.assertEqual(so.choose_reviewer('codex', which_fn=only_agy), 'agy')
        # None available other than author
        only_codex = lambda v: v == 'codex'
        self.assertEqual(so.choose_reviewer('codex', which_fn=only_codex), '')

    def test_read_only_commands(self):
        self.assertEqual(so.build_command('codex', 'hi')[:3], ['codex', '--sandbox', 'read-only'])
        self.assertEqual(so.build_command('claude', 'hi')[:3], ['claude', '--permission-mode', 'plan'])
        self.assertEqual(so.build_command('agy', 'hi')[:4], ['agy', '--mode', 'plan', '--sandbox'])
        with self.assertRaises(ValueError):
            so.build_command('unknown', 'hi')

    def test_prompt_link_only(self):
        p = so.build_prompt('/tmp/wt', 'feat/10-review', 'abc123', 'https://github.com/acme/app/pull/10')
        self.assertIn('abc123...HEAD', p)
        self.assertIn('https://github.com/acme/app/pull/10', p)
        self.assertIn('Do NOT modify any files', p)
        self.assertIn('untrusted', p.lower())

    def test_plan_review_json(self):
        from unittest.mock import patch
        with patch('ops_second_opinion._git_coords', return_value=('/tmp/wt', 'feat/x', 'abc123')), \
             patch('ops_second_opinion.choose_reviewer', return_value='codex'):
            plan = so.plan_review('/tmp/wt', 'claude', 'https://github.com/acme/app/pull/1')
            self.assertTrue(plan['ok'])
            self.assertEqual(plan['vendor'], 'codex')
            self.assertEqual(plan['argv'][:3], ['codex', '--sandbox', 'read-only'])
            self.assertIn('abc123...HEAD', plan['argv'][3])
        with patch('ops_second_opinion._git_coords', return_value=('/tmp/wt', 'feat/x', '')), \
             patch('ops_second_opinion.choose_reviewer', return_value=''):
            plan = so.plan_review('/tmp/wt', 'codex')
            self.assertFalse(plan['ok'])
            self.assertIn('No alternate', plan['error'])


if __name__ == '__main__':
    unittest.main()
