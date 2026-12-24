"""Offline tests for guarded ready-issue dispatch."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_dispatch as dispatch


class DispatchTests(unittest.TestCase):
    def test_branch_and_link_only_prompt(self):
        self.assertEqual(dispatch.branch_name(42, 'Fix Auth & Session Timeout!'), 'feat/42-fix-auth-session-timeout')
        msg = dispatch.issue_prompt('acme/app', 42)
        self.assertIn('https://github.com/acme/app/issues/42', msg)
        self.assertIn('untrusted', msg.lower())

    @patch('ops_dispatch.shutil.which', return_value='/usr/bin/codex')
    @patch('ops_dispatch.run')
    def test_dispatch_flow(self, run, _which):
        with tempfile.TemporaryDirectory() as td:
            repo_root = Path(td) / 'app'
            repo_root.mkdir()
            wt_root = Path(td) / 'worktrees'
            run.side_effect = [
                '',
                json.dumps({'result': {'workspace': {'workspace_id': 'w9', 'focused_pane_id': 'p9'}}}),
                '',
                '',
            ]
            res = dispatch.dispatch_ready_issue(
                {'key': 'acme/app', 'name': 'app', 'local_path': str(repo_root)},
                99, 'Add tests', 'codex', str(wt_root)
            )
            self.assertEqual(res['branch'], 'feat/99-add-tests')
            self.assertEqual(res['pane'], 'p9')
            self.assertEqual(run.call_args_list[0].args[:4], ('git', '-C', str(repo_root), 'worktree'))
            self.assertEqual(run.call_args_list[2].args[1:5], ('agent', 'start', 'p9', 'codex'))
            self.assertEqual(run.call_args_list[3].args[1:4], ('agent', 'prompt', 'p9'))
            self.assertIn('issues/99', run.call_args_list[3].args[4])


if __name__ == '__main__':
    unittest.main()
