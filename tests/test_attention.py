import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_attention as attention
import ops_dashboard as dashboard
import ops_inspector as inspector


OPTIONS = dict(attention.DEFAULTS, quiet_start=0, quiet_end=0, stall_minutes=1, abandoned_minutes=1)
CFG = {'repos': [{'owner': 'acme', 'name': 'docs', 'key': 'acme/docs', 'alias': 'docs', 'local_path': ''}]}


def snapshot(now, state='working', dirty=0, revision=12):
    pane = dict(identity='id', pane='p1', path='/tmp/lane', name='Testing', kind='codex',
                revision=revision, state=state)
    tree = dict(repo='acme/docs', sha='abc', branch='fix/8', dirty=dirty, issues=[], prs=[])
    return dict(at=now, trees={pane['path']: tree}, panes=[pane], errors=[],
                repos={'acme/docs': dict(at=now, prs=[], issues=[])})


def pull(**fields):
    return dict(dict(number=7, title='Review', reviewDecision='APPROVED', isDraft=False,
                     mergeable='MERGEABLE', mergeStateStatus='CLEAN', ci='SUCCESS',
                     headRefOid='abc', headRefName='fix/8', links=[]), **fields)


class AttentionTests(unittest.TestCase):
    def test_activity(self):
        previous = {}
        for now in (100, 130, 160):
            data = snapshot(now)
            attention.track(data, previous, OPTIONS)
            previous = data
        self.assertEqual(data['panes'][0]['phase'], 'Possible stall')
        moved = snapshot(170, revision=13)
        attention.track(moved, data, OPTIONS)
        pane = moved['panes'][0]
        self.assertEqual((pane['quiet'], pane['duration'], pane['phase']), ('0m', '1m', 'Implementing'))
        after_gap = snapshot(500)
        attention.track(after_gap, moved, OPTIONS)
        self.assertEqual(after_gap['panes'][0]['duration'], '0m')

    def test_scroll_and_file_signals(self):
        prev = {}
        for at, scroll, edited, expected in [(100, 1, 1, 100), (130, 1, 1, 100),
                                             (150, 2, 1, 150), (170, 2, 2, 170)]:
            data = snapshot(at, dirty=1)
            data['panes'][0]['scroll'] = scroll
            data['trees']['/tmp/lane']['edited'] = edited
            attention.track(data, prev, OPTIONS)
            self.assertEqual(data['panes'][0]['activity'], expected)
            prev = data

    def test_idle_edits(self):
        prev = {}
        for now in (100, 140, 180):
            data = snapshot(now, state='done', dirty=3)
            attention.track(data, prev, OPTIONS)
            prev = data
        self.assertEqual(data['panes'][0]['phase'], 'Check idle edits')

    def test_inbox(self):
        data = snapshot(time.time(), state='blocked')
        data['trees']['/tmp/lane'].update(prs=[7], issues=[8])
        data['repos']['acme/docs'].update(prs=[pull(threads=1), pull(number=9), pull(number=10, isDraft=True)],
                                          issues=[dict(number=8, title='Task title')])
        attention.track(data, {}, OPTIONS)
        self.assertEqual(data['panes'][0]['task'], '#8 Task title')
        rows = dashboard.rows(data, 7, '', CFG)
        self.assertEqual([r.group for r in rows], [0, 1, 2])
        self.assertIn('unresolved', rows[1].label)
        self.assertIn('Ready to ship', rows[2].label)
        data['errors'] = ['acme/docs']
        self.assertEqual(len(dashboard.rows(data, 7, '', CFG)), 1)

    def test_dedup_and_cooldown(self):
        prev = {}
        for at, state, count in [(100, 'working', 0), (105, 'blocked', 1), (110, 'blocked', 0),
                                 (115, 'working', 0), (120, 'blocked', 0)]:
            data = snapshot(at, state)
            attention.track(data, prev, OPTIONS)
            self.assertEqual(len(attention.transitions(data, prev, OPTIONS)), count)
            prev = data

    @patch('ops_attention.time.localtime')
    def test_quiet_and_outage(self, localtime):
        prev = {}
        for at, hour, fail, outage in [(100, 12, False, False), (105, 23, True, False),
                                       (110, 7, True, True), (115, 10, True, False)]:
            localtime.return_value.tm_hour = hour
            data = snapshot(at)
            data['repos']['acme/docs']['prs'] = [pull(ci='FAILURE' if fail else 'SUCCESS')]
            if outage:
                data['errors'] = ['acme/docs']
            self.assertFalse(attention.transitions(data, prev, attention.DEFAULTS))
            prev = data


class InspectorTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(run_id=11, id=12, run_attempt=1, head_sha='abc', conclusion='failure')
        self.live = dict(state='open', head={'sha': 'abc'})
        self.workflow = dict(run_attempt=1, status='completed', conclusion='failure', head_sha='abc')

    def test_hints(self):
        for log, expected in [('ECONNRESET', 'likely infrastructure'), ('Error TS123: failure', 'likely code/test'),
                              ('AssertionError: ETIMEDOUT', 'uncertain')]:
            self.assertEqual(inspector.diagnose(log), (expected, [log]))
        self.assertEqual(inspector.diagnose('unrelated'), ('uncertain', []))

    @patch('ops_inspector.connection')
    def test_recurrence_and_threads(self, connection):
        check = dict(name='unit', conclusion='FAILURE', databaseId=12, checkSuite={'workflowRun': {'databaseId': 11}})
        thread = dict(isResolved=False, path='src/a', isOutdated=False, comments={'nodes': []})
        connection.side_effect = [[check], [thread, dict(thread, isResolved=True)]]
        lines = inspector.details('acme/docs', pull(), dict(prs=[pull(number=9, failures=['unit'])]))
        self.assertEqual(len(lines), 2)
        self.assertIn('also failing #9', lines[0]['label'])
        self.assertEqual(lines[1]['kind'], 'thread')

    @patch('ops_inspector.run')
    @patch('ops_inspector.api')
    def test_validate_rerun(self, api, run):
        api.side_effect = [self.live, dict(self.workflow, run_attempt=2), self.live, self.workflow]
        with self.assertRaises(ValueError):
            inspector.perform('R', 'acme/docs', pull(), self.job, '', {})
        run.assert_not_called()
        inspector.perform('R', 'acme/docs', pull(), self.job, '', {})
        run.assert_called_once_with('gh', 'run', 'rerun', '11', '--failed', '-R',
                                    'acme/docs', timeout=20)

    @patch('ops_inspector.run')
    @patch('ops_inspector.api')
    def test_validate_agent(self, api, run):
        data = snapshot(100, 'done')
        path = str(Path('/tmp/lane').resolve())
        data['trees'][path] = data['trees'].pop('/tmp/lane')
        data['trees'][path]['prs'] = [7]
        data['panes'][0]['path'] = path
        agent = dict(pane_id='p1', agent_status='idle', agent_session={'value': 'id'}, cwd=path)
        api.side_effect = [self.live, self.workflow] * 2

        def snap(a):
            return json.dumps({'result': {'snapshot': {'agents': [a]}}})

        run.side_effect = [snap(dict(agent, terminal_id='reused', agent_session={})), snap(agent), 'abc', '']
        with self.assertRaises(ValueError):
            inspector.perform('S', 'acme/docs', pull(), self.job, 'uncertain', data)
        self.assertEqual(run.call_count, 1)
        inspector.perform('S', 'acme/docs', pull(), self.job, 'uncertain', data)
        self.assertEqual(run.call_args.args[1:4], ('agent', 'prompt', 'p1'))
        self.assertIn('/runs/11/job/12', run.call_args.args[-1])

    def test_confirmation(self):
        win = Mock()
        win.getmaxyx.return_value = (24, 80)
        for keys, result in [('y', False), ('Yq', False), ('YES', True)]:
            win.get_wch.side_effect = list(keys)
            self.assertEqual(inspector.confirm(win, 'Run?'), result)
