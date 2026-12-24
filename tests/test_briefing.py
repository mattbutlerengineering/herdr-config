"""Offline tests for Return-to-Desk Catch-Up Briefing and events.jsonl ring buffer."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_briefing as briefing


class BriefingTests(unittest.TestCase):
    def test_ring_buffer_trim(self):
        with tempfile.TemporaryDirectory() as td:
            events = [{'at': i, 'kind': 'agent', 'key': f'agent/{i}', 'old': 'working', 'new': 'done'}
                      for i in range(briefing.MAX_EVENTS + 50)]
            briefing._write_events(td, events)
            loaded = briefing.read_events(td)
            self.assertEqual(len(loaded), briefing.MAX_EVENTS)
            self.assertEqual(loaded[0]['at'], 50)
            self.assertEqual(loaded[-1]['at'], briefing.MAX_EVENTS + 49)

    def test_record_transitions_and_watermark(self):
        with tempfile.TemporaryDirectory() as td:
            prev = {
                'at': 100,
                'panes': [{'identity': 'a1', 'kind': 'codex', 'name': 'Worker', 'path': '/tmp/w', 'pane': 'p1', 'phase': 'Implementing'}],
                'repos': {'acme/app': {'at': 100, 'prs': [{'number': 5, 'mergeable': 'MERGEABLE', 'ci': 'PENDING', 'reviewDecision': 'APPROVED', 'isDraft': False}]}},
                'collisions': [],
                'errors': [],
                'status_states': {'api': 'up'},
            }
            cur = {
                'at': 200,
                'panes': [{'identity': 'a1', 'kind': 'codex', 'name': 'Worker', 'path': '/tmp/w', 'pane': 'p1', 'phase': 'Needs input'}],
                'repos': {'acme/app': {'at': 200, 'prs': [{'number': 5, 'mergeable': 'MERGEABLE', 'ci': 'FAILURE', 'reviewDecision': 'APPROVED', 'isDraft': False}]}},
                'collisions': [{'key': 'acme/app:a|b', 'repo': 'acme/app', 'count': 2}],
                'errors': [],
            }
            recorded = briefing.record_transitions(td, cur, prev)
            self.assertGreaterEqual(len(recorded), 3)
            self.assertEqual(briefing.read_watermark(td), 0.0)
            briefing.ack_watermark(td, 150.0)
            self.assertEqual(briefing.read_watermark(td), 150.0)
            self.assertTrue(briefing.should_banner(td, now=150.0 + briefing.AWAY_BANNER_SECONDS + 1))
            self.assertFalse(briefing.should_banner(td, now=160.0))

    def test_flap_collapsing_and_rollup(self):
        events = [
            {'at': 10, 'kind': 'pr', 'key': 'acme/app/5', 'label': 'acme/app #5', 'repo': 'acme/app', 'pr': 5, 'old': 'Verifying', 'new': 'CI failed'},
            {'at': 20, 'kind': 'pr', 'key': 'acme/app/5', 'label': 'acme/app #5', 'repo': 'acme/app', 'pr': 5, 'old': 'CI failed', 'new': 'Verifying'},
            {'at': 30, 'kind': 'pr', 'key': 'acme/app/5', 'label': 'acme/app #5', 'repo': 'acme/app', 'pr': 5, 'old': 'Verifying', 'new': 'CI failed'},
            {'at': 40, 'kind': 'agent', 'key': 'agent/1', 'label': 'a1', 'old': 'working', 'new': 'done'},
            {'at': 50, 'kind': 'agent', 'key': 'agent/2', 'label': 'a2', 'old': 'working', 'new': 'Needs input'},
        ]
        data = {
            'at': 60,
            'collisions': [{'key': 'c1', 'repo': 'acme/app', 'count': 1}],
            'panes': [{'name': 'a2', 'phase': 'Needs input', 'duration': '5m', 'pane': 'p2'}],
            'repos': {'acme/app': {'at': 60, 'prs': [{'number': 5, 'mergeable': 'MERGEABLE', 'ci': 'FAILURE', 'reviewDecision': 'APPROVED', 'isDraft': False}]}},
            'errors': [],
        }
        summary = briefing.summarize(events, data, since_ts=0, now=3660)
        self.assertEqual(summary['counts']['ci_regressed'], 1)
        self.assertEqual(summary['counts']['finished'], 1)
        self.assertEqual(summary['counts']['blocked'], 1)
        self.assertEqual(len(summary['top']), 3)
        pr_entry = next(e for e in summary['timeline'] if e['key'] == 'acme/app/5')
        self.assertEqual(pr_entry['flaps'], 3)
        self.assertEqual(pr_entry['from'], 'Verifying')
        self.assertEqual(pr_entry['to'], 'CI failed')

    def test_summary_payload_and_ack(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            (cdir / 'snapshot.json').write_text(json.dumps({
                'at': 200,
                'collisions': [{'key': 'c1', 'repo': 'acme/app', 'count': 2, 'branches': ['a', 'b'], 'files': ['x.py'], 'zones': []}],
                'panes': [],
                'repos': {},
                'errors': [],
            }))
            briefing.ack_watermark(cdir, 100.0)
            payload = briefing.summary_payload(cdir, now=200 + briefing.AWAY_BANNER_SECONDS)
            self.assertEqual(len(payload['collisions']), 1)
            self.assertTrue(payload['should_banner'])
            self.assertEqual(payload['watermark'], 100.0)
            self.assertIn('WHILE YOU WERE AWAY', payload['header'])


if __name__ == '__main__':
    unittest.main()
