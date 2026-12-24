import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_collect as collector
import ops_data as source
import ops_dashboard as ui


CFG = {
    'repos': [
        {'owner': 'acme', 'name': 'docs', 'key': 'acme/docs', 'alias': 'docs', 'local_path': ''},
        {'owner': 'acme', 'name': 'app', 'key': 'acme/app', 'alias': 'app', 'local_path': ''},
    ]
}


def pr(n, branch='lane/testing-20261223-1542', **kwargs):
    return dict(number=n, headRefName=branch, headRefOid='abcdef', title='Example',
                headRepository={'nameWithOwner': 'acme/docs'},
                links=[7], isDraft=False, mergeable='MERGEABLE', **kwargs)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tree = dict(repo='acme/docs', branch='lane/testing-20261223-1542', sha='abcdef')
        self.pr = pr(12, ci='SUCCESS', reviewDecision='APPROVED')
        self.batch = dict(prs=[self.pr], at=time.time(), issues=[], recent=[])

    def test_associations(self):
        prs = [self.pr, pr(21, 'another')]
        match = source.associations
        self.assertEqual(match(self.tree, prs, {}), ([7], [12, 21]))
        self.assertEqual(match(self.tree, prs, {'issues': [3], 'prs': [42]}), ([3], [42]))
        self.tree['branch'] = 'lane/testing-20261222-1542'
        self.assertEqual(match(self.tree, prs, {}), ([], []))
        self.tree['branch'] = 'fix/7-hello'
        self.assertEqual(match(self.tree, prs, {}), ([7], [12, 21]))
        self.tree['branch'] = ''
        self.assertEqual(match(self.tree, prs, {}), ([7], [12, 21]))
        self.tree['sha'] = 'different'
        self.assertEqual(match(self.tree, prs, {}), ([], []))

    def test_active_and_inactive(self):
        paths = ['/tmp/main', '/tmp/main/lane', '/tmp/ext', '/tmp/mainly']
        trees = {str(Path(p).resolve()): self.tree.copy() for p in paths}
        main, lane, ext, other = trees
        pane = dict(workspace_id='w1', pane_id='p1', cwd=lane + '/src', agent='codex', agent_status='blocked')
        panes = source.correlate(dict(panes=[pane], agents=[pane]), trees, {}, {}, [ext])
        self.assertEqual(panes[0]['path'], lane)
        self.assertEqual([t['active'] for t in trees.values()], [False, True, True, False])
        self.assertEqual(ui.rows(dict(panes=panes, trees=trees), 1, 'codex', CFG)[0].group, 0)

    def test_stale(self):
        row = dict(state='working', path='/tmp')
        self.tree.update(prs=[12], issues=[7], dirty=0)
        self.assertEqual(collector.tokens(row, self.tree, self.batch, CFG), ('#7→#12', '✓ approved'))
        self.batch['at'] -= 300
        self.assertEqual(collector.tokens(row, self.tree, self.batch, CFG), ('working', 'clean'))
        self.assertIn('stale', collector.summary({}, CFG))

    def test_priority(self):
        for fields, expected in [({'ci': 'FAILURE'}, 0), ({'mergeable': 'CONFLICTING'}, 0),
                                 ({'reviewDecision': None}, 1), ({}, 2), ({'isDraft': True}, 3)]:
            self.assertEqual(source.priority(dict(self.pr, **fields)), expected)

    @patch('ops_data.run')
    def test_pagination(self, run):
        end = dict(nodes=[], pageInfo=dict(hasNextPage=False))
        first = dict(nodes=[], pageInfo=dict(hasNextPage=True, endCursor='next'))
        last = dict(end, nodes=[dict(number=1, title='ready', labels=dict(nodes=[dict(name='ready')]))])
        run.side_effect = [json.dumps(dict(data=dict(repository=r))) for r in
                           [dict(issues=first, pullRequests=end, recent=dict(nodes=[])), dict(issues=last)]]
        self.assertTrue(source.github('acme/docs')['issues'][0]['ready'])
        self.assertNotIn('pullRequests', run.call_args.args[4])
        self.assertIn('i=next', run.call_args.args)

    @patch('ops_data.run')
    def test_api_errors(self, run):
        run.side_effect = ['{"errors":[{}]}', subprocess.TimeoutExpired('gh', 18)]
        with self.assertRaises(ValueError):
            source.github('acme/docs')
        with self.assertRaises(subprocess.TimeoutExpired):
            source.github('acme/docs')

    @patch('ops_dashboard.run')
    def test_navigation(self, run):
        row = ui.Row(1, 'test', 'acme/docs', pane='w1:p1', prs=(123,), issues=(7,))
        self.assertTrue(ui.navigate(row, 'j'))
        run.assert_called_once_with(source.HERDR, 'agent', 'focus', 'w1:p1')
        self.assertTrue(row.url().endswith('/acme/docs/pull/123'))
        self.assertTrue(row.url(True).endswith('/acme/docs/issues/7'))

    def test_offline_preserves_last_result(self):
        from concurrent.futures import Future
        cached, tasks, errors = {'acme/docs': self.batch}, {'acme/docs': Future()}, set()
        tasks['acme/docs'].set_exception(OSError('offline'))
        with patch('builtins.print'):
            collector.publish_results(cached, tasks, errors)
        self.assertEqual(errors, {'acme/docs'})
        self.assertIs(cached['acme/docs'], self.batch)
        self.assertEqual(ui.rows(dict(repos=cached), 3, '', CFG)[0].prs, (12,))
        tasks['acme/docs'] = Future()
        tasks['acme/docs'].set_result(dict(self.batch, prs=[]))
        collector.publish_results(cached, tasks, errors)
        self.assertFalse(errors)
        self.assertEqual(cached['acme/docs']['prs'], [])

    def test_refresh_during_paging(self):
        old = [ui.Row(1, 'review', 'acme/docs', prs=(12,))]
        new = [ui.Row(0, 'failed', 'acme/docs', prs=(3,)),
               ui.Row(2, 'approved', 'acme/docs', prs=(12,))]
        self.assertEqual(ui.preserve_selection(old, new, 20), 1)
        self.assertEqual(ui.preserve_selection(old, new, -20), 1)
        self.assertEqual(ui.preserve_selection(new, [], 1), 0)
        self.assertEqual(ui.preserve_selection(new, old, 0), 0)

    def test_large(self):
        self.batch.update(prs=[dict(self.pr, number=n) for n in range(1, 5001)],
                          issues=[dict(number=n, title='task', ready=True) for n in range(1, 5001)])
        data = dict(repos={'acme/docs': self.batch})
        self.assertEqual(len(ui.rows(data, 0, '', CFG)), 10000)
        self.assertEqual(len(ui.rows(data, 4, '#4999', CFG)), 1)
        self.assertEqual(len(ui.rows(data, 2, 'task', CFG)), 5000)

    def test_ignores_unconfigured_stale_repo_keys(self):
        ghost = dict(prs=[dict(self.pr, number=99, ci='FAILURE')], at=time.time() - 5000, issues=[], recent=[])
        data = {
            'at': time.time(),
            'panes': [],
            'repos': {'acme/docs': self.batch, 'acme/app': dict(prs=[], issues=[], recent=[], at=time.time()), 'docs': ghost},
        }
        self.assertEqual(collector.summary(data, CFG), '0 agents · 0 waiting · 1 PRs · 0 failing · 0 ready')
        pr_rows = ui.rows(data, 3, '', CFG)
        self.assertEqual([(r.repo, r.prs) for r in pr_rows], [('acme/docs', (12,))])


if __name__ == '__main__':
    unittest.main()
