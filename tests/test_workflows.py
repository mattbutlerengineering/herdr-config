"""Offline tests for layouts, quick actions, transcript fallback, and v0.9 TOML merge."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_layouts as layouts
import ops_memex as memex
import ops_quick_actions as qa

REPO_ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def test_layouts_merge_and_apply(self):
        cfg = {'layouts': {'custom': {'description': 'Test', 'panes': [{'direction': 'right', 'command': 'echo hi'}]}}}
        merged = layouts.list_layouts(cfg)
        self.assertIn('builder-reviewer', merged)
        self.assertIn('custom', merged)
        with patch('ops_layouts.run') as mock_run:
            mock_run.side_effect = ['{"result":{"pane":{"pane_id":"p2"}}}', '']
            created = layouts.apply_layout(merged['custom'], '/tmp/proj', source_pane='p1')
            self.assertEqual(created, ['p2'])
            self.assertEqual(mock_run.call_args_list[1].args[1:4], ('pane', 'run', 'p2'))

    def test_quick_actions_fuzzy_filter(self):
        items = qa.all_actions({'quick_actions': [{'title': 'Custom Build', 'command': 'make build'}]})
        self.assertEqual(qa.filter_actions(items, 'cust bld'), [])
        self.assertEqual(len(qa.filter_actions(items, 'custom build')), 1)
        self.assertTrue(any('memex' in a['command'] for a in qa.filter_actions(items, 'transcript')))

    def test_memex_fallback_scan(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'claude'
            root.mkdir()
            (root / 'sess-1.jsonl').write_text('{"text":"debug authentication race condition"}\n')
            (root / 'sess-2.jsonl').write_text('{"text":"unrelated styling tweak"}\n')
            hits = memex.scan_transcripts('authentication', roots=[('claude', root)])
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]['name'], 'sess-1.jsonl')
            self.assertIn('authentication', hits[0]['snippet'])

    def test_base_and_v09_merged_toml_valid(self):
        base = tomllib.loads((REPO_ROOT / 'config.toml').read_text(encoding='utf-8'))
        self.assertEqual(base['ui']['toast']['delivery'], 'system')
        self.assertEqual(base['ui']['sound']['done_path'], 'sounds/done.mp3')
        self.assertEqual(base['ui']['sound']['request_path'], 'sounds/request.mp3')
        self.assertTrue(base['experimental']['pane_history'])
        self.assertTrue(base['experimental']['kitty_graphics'])
        keys = [c['key'] for c in base['keys']['command']]
        self.assertEqual(len(keys), len(set(keys)), f'Duplicate keys.command bindings: {keys}')

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'merged.toml'
            subprocess.check_call(['bash', str(REPO_ROOT / 'install.sh'), '--render-only', str(out), '1'])
            first_text = out.read_text(encoding='utf-8')
            # Re-render in place to verify idempotency when REPO_DIR == TARGET_DIR.
            subprocess.check_call(['bash', str(REPO_ROOT / 'install.sh'), '--render-only', str(out), '1', str(out)])
            second_text = out.read_text(encoding='utf-8')
            self.assertEqual(first_text, second_text, 'install.sh v0.9 merge must be idempotent')
            merged = tomllib.loads(second_text)
            self.assertEqual(merged['session']['startup_per_agent_delay_ms'], 100)
            self.assertEqual(merged['keys']['clear_pane'], 'prefix+ctrl+k')
            self.assertTrue(merged['terminal']['kitty_graphics'])
            self.assertNotIn('kitty_graphics', merged.get('experimental', {}))
            # Conditional rules present on $activity, $stage, and $meta
            tokens = [item for row in merged['ui']['sidebar']['spaces']['rows'] for item in row if isinstance(item, dict)]
            by_tok = {t['token']: t for t in tokens}
            self.assertIn('rules', by_tok['$activity'])
            self.assertIn('rules', by_tok['$stage'])
            self.assertIn('rules', by_tok['$meta'])
            # Validate with live herdr config check when herdr >= 0.9 is installed.
            ver = subprocess.run(['herdr', '--version'], capture_output=True, text=True)
            if ver.returncode == 0:
                parts = ver.stdout.strip().split()[-1].split('.')
                if tuple(int(p) for p in parts[:2]) >= (0, 9):
                    (Path(td) / 'sounds').symlink_to(REPO_ROOT / 'sounds')
                    chk = subprocess.run(
                        ['herdr', 'config', 'check'],
                        env={**os.environ, 'HERDR_CONFIG_PATH': str(out)},
                        capture_output=True, text=True,
                    )
                    self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
                    self.assertIn('config: ok', chk.stdout)


if __name__ == '__main__':
    unittest.main()
