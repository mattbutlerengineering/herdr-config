"""Offline tests for keep-awake, prompt-cache TTL, and metadata-only push notifications."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_attention as attention
import ops_collect as collect
import ops_dashboard as dashboard


def _snapshot(now, state='working'):
    pane = dict(identity='id1', pane='p1', path='/tmp/lane', name='Builder', kind='claude',
                revision=1, state=state)
    tree = dict(repo='acme/app', sha='abc', branch='feat/1', dirty=0, issues=[], prs=[])
    return dict(at=now, trees={pane['path']: tree}, panes=[pane], errors=[],
                repos={'acme/app': dict(at=now, prs=[], issues=[])})


class _FakeProc:
    def __init__(self):
        self.terminated = False
        self.waited = False

    def poll(self):
        return 0 if self.terminated else None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True

    def wait(self, timeout=None):
        self.waited = True
        return 0


class CollectorHardeningTests(unittest.TestCase):
    def test_keep_awake_agent_lifecycle_and_linger(self):
        procs = []

        def fake_popen(cmd, **_kwargs):
            proc = _FakeProc()
            procs.append((cmd, proc))
            return proc

        ka = collect.KeepAwake(
            platform='darwin',
            which_fn=lambda name: '/usr/bin/caffeinate' if name == 'caffeinate' else None,
            popen_fn=fake_popen,
            pid=4242,
        )
        self.assertFalse(ka.update(0, mode='agent', linger_seconds=30, now=10))
        self.assertEqual(procs, [])
        self.assertTrue(ka.update(1, mode='agent', linger_seconds=30, now=20))
        self.assertEqual(procs[0][0], ['caffeinate', '-i', '-w', '4242'])
        # Still lingering at +20s
        self.assertTrue(ka.update(0, mode='agent', linger_seconds=30, now=40))
        self.assertFalse(procs[0][1].terminated)
        # Releases at +30s
        self.assertFalse(ka.update(0, mode='agent', linger_seconds=30, now=50))
        self.assertTrue(procs[0][1].terminated)

    def test_keep_awake_modes_linux_and_missing_binary(self):
        procs = []

        def fake_popen(cmd, **_kwargs):
            proc = _FakeProc()
            procs.append((cmd, proc))
            return proc

        ka_linux = collect.KeepAwake(
            platform='linux',
            which_fn=lambda name: '/usr/bin/systemd-inhibit' if name == 'systemd-inhibit' else None,
            popen_fn=fake_popen,
        )
        self.assertTrue(ka_linux.update(0, mode='always', now=1))
        self.assertEqual(procs[0][0][0], 'systemd-inhibit')
        self.assertFalse(ka_linux.update(2, mode='off', now=2))
        self.assertTrue(procs[0][1].terminated)

        ka_none = collect.KeepAwake(platform='linux', which_fn=lambda _n: None, popen_fn=fake_popen)
        self.assertFalse(ka_none.update(3, mode='agent', now=3))

    def test_prompt_cache_ttl_transitions(self):
        opts = dict(attention.DEFAULTS, cache_ttl_seconds=300, cache_warn_seconds=60)
        # Never-working pane stays cold
        cold = _snapshot(100, state='idle')
        attention.track(cold, {}, opts)
        self.assertIsNone(cold['panes'][0]['cache_remaining'])
        self.assertFalse(cold['panes'][0]['cache_expiring'])

        # Working pane refreshes reference time without showing countdown
        work = _snapshot(100, state='working')
        attention.track(work, cold, opts)
        self.assertEqual(work['panes'][0]['cache_ref_at'], 100)
        self.assertIsNone(work['panes'][0]['cache_remaining'])

        # After settling, warm countdown shows
        warm = _snapshot(120, state='done')
        attention.track(warm, work, opts)
        self.assertEqual(warm['panes'][0]['cache_remaining'], 280)
        self.assertFalse(warm['panes'][0]['cache_expiring'])
        self.assertEqual(attention.format_ttl(280), '4m40s')

        # Within warn threshold
        expiring = dict(warm, at=350, panes=[dict(warm['panes'][0])])
        # simulate within 60s gap by stepping
        mid = _snapshot(160, state='done')
        attention.track(mid, warm, opts)
        mid2 = _snapshot(210, state='done')
        attention.track(mid2, mid, opts)
        mid3 = _snapshot(260, state='done')
        attention.track(mid3, mid2, opts)
        mid4 = _snapshot(310, state='done')
        attention.track(mid4, mid3, opts)
        mid5 = _snapshot(360, state='done')
        attention.track(mid5, mid4, opts)
        self.assertEqual(mid5['panes'][0]['cache_remaining'], 40)
        self.assertTrue(mid5['panes'][0]['cache_expiring'])

        rows = dashboard.rows(mid5, 1, '', {'repos': []})
        self.assertIn('cache 40s', rows[0].label)

        # After TTL expires, badge clears
        expired = _snapshot(405, state='done')
        attention.track(expired, mid5, opts)
        self.assertIsNone(expired['panes'][0]['cache_remaining'])
        self.assertFalse(expired['panes'][0]['cache_expiring'])

    def test_settings_validation_new_keys(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)
            p = cfg_dir / 'ops-settings.json'
            with patch.object(attention, 'CONFIG', cfg_dir):
                for bad in (
                    {'keep_awake': 'maybe'},
                    {'keep_awake_linger_seconds': -1},
                    {'cache_ttl_seconds': -5},
                    {'push_url': 'ftp://example.com/topic'},
                    {'push_url': 'https://example.com/bad url'},
                    {'push_headers': {'X-Test': 'a\nb'}},
                    {'push_events': ['']},
                ):
                    p.write_text(json.dumps(bad))
                    with self.assertRaises(ValueError):
                        attention.settings()
                p.write_text(json.dumps({
                    'keep_awake': 'always',
                    'push_url': 'https://ntfy.example.com/herdr',
                    'push_headers': {'Priority': 'high'},
                    'push_events': ['Needs input', 'CI failed'],
                }))
                loaded = attention.settings()
                self.assertEqual(loaded['keep_awake'], 'always')
                self.assertEqual(loaded['push_events'], ['Needs input', 'CI failed'])

    def test_send_push_opt_in_filter_and_resilience(self):
        self.assertFalse(collect.send_push('HERDR OPS', ['a · Needs input'], {}, async_send=False))

        sent = []

        def fake_open(req, timeout=3):
            sent.append((req.full_url, req.data.decode('utf-8'), dict(req.header_items()), timeout))
            cm = MagicMock()
            cm.__enter__.return_value = None
            cm.__exit__.return_value = False
            return cm

        opts = {
            'push_url': 'https://ntfy.example.com/topic',
            'push_headers': {'Priority': 'default'},
            'push_events': ['Needs input'],
        }
        # Filtered out
        self.assertFalse(collect.send_push('HERDR OPS', ['acme/app #1 · Ready to ship'], opts,
                                           urlopen_fn=fake_open, async_send=False))
        self.assertEqual(sent, [])

        # Delivered metadata-only
        self.assertTrue(collect.send_push(
            'HERDR OPS',
            ['Builder · Needs input', 'acme/app #1 · Ready to ship'],
            opts, urlopen_fn=fake_open, async_send=False
        ))
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1], 'Builder · Needs input')
        self.assertEqual(sent[0][3], 3)

        # Network errors swallowed cleanly
        def boom(_req, timeout=3):
            raise OSError('offline')

        self.assertTrue(collect.send_push('HERDR OPS', ['Builder · Needs input'], opts,
                                          urlopen_fn=boom, async_send=False))


if __name__ == '__main__':
    unittest.main()
