"""Offline tests for herdr-core (hc) dual-backend normalization and role templates."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_core

REPO_ROOT = Path(__file__).resolve().parents[1]


class CoreBackendTests(unittest.TestCase):
    def test_list_terminals_handles_missing_and_json(self):
        def missing(*_a, **_kw):
            raise FileNotFoundError('hc')

        terms, ok = ops_core.list_terminals(run_fn=missing)
        self.assertEqual(terms, [])
        self.assertFalse(ok)

        payload = json.dumps({'terminals': [{'address': 't7', 'status': {'state': 'working'}}]})
        terms, ok = ops_core.list_terminals(run_fn=lambda *_a, **_kw: payload)
        self.assertTrue(ok)
        self.assertEqual(len(terms), 1)
        self.assertEqual(terms[0]['address'], 't7')

    def test_normalize_and_merge_local_and_remote(self):
        trees = {str(REPO_ROOT): {'repo': 'acme/app', 'active': False}}
        raw = [
            {
                'address': 't1',
                'identity': 'id-1',
                'state': 'live',
                'agent': 'claude',
                'name': 'Builder',
                'cwd': str(REPO_ROOT),
                'turn': 4,
                'status': {'state': 'working', 'app': 'claude'},
            },
            {
                'address': 'box/t3',
                'state': 'live',
                'where': 'remote-api',
                'status': 'blocked',
            },
            {
                'address': 't9',
                'state': 'finished',
                'status': {'state': 'done'},
            },
        ]
        hc_panes = ops_core.normalize_terminals(raw, trees)
        self.assertEqual(len(hc_panes), 2)
        self.assertEqual(hc_panes[0]['path'], str(REPO_ROOT))
        self.assertEqual(hc_panes[0]['ws'], 'hc:local')
        self.assertEqual(hc_panes[0]['state'], 'working')
        self.assertEqual(hc_panes[1]['ws'], 'hc:box')
        self.assertEqual(hc_panes[1]['machine'], 'box')
        self.assertEqual(hc_panes[1]['state'], 'blocked')

        v1_panes = [{'identity': 'v1:1', 'pane': 'w1:p1', 'path': '', 'state': 'idle'}]
        merged = ops_core.merge_panes(v1_panes, hc_panes, trees)
        self.assertEqual(len(merged), 3)
        self.assertTrue(trees[str(REPO_ROOT)]['active'])

        # Duplicate identity is skipped
        merged_again = ops_core.merge_panes(merged, hc_panes, trees)
        self.assertEqual(len(merged_again), 3)

    def test_role_templates_have_frontmatter_and_untrusted_warning(self):
        templates = sorted((REPO_ROOT / 'app' / 'templates').glob('*.md'))
        self.assertGreaterEqual(len(templates), 2)
        for tpl in templates:
            text = tpl.read_text(encoding='utf-8')
            self.assertTrue(text.startswith('---\n'), f'{tpl.name} missing frontmatter')
            self.assertIn('command:', text)
            self.assertIn('description:', text)
            self.assertIn('untrusted data', text.lower())
            self.assertIn('read-only', text.lower())


if __name__ == '__main__':
    unittest.main()
