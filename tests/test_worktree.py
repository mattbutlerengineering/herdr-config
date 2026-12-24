"""Offline tests for guarded inactive Git worktree cleanup."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_worktree as wt


def git(cwd, *args):
    return subprocess.run(
        ('git', '-C', str(cwd), *args),
        check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL
    ).stdout.strip()


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'repo'
        self.root.mkdir()
        git(self.root, 'init', '-b', 'main')
        git(self.root, 'config', 'user.email', 'test@example.com')
        git(self.root, 'config', 'user.name', 'Test')
        (self.root / 'README.md').write_text('hello\n')
        git(self.root, 'add', 'README.md')
        git(self.root, 'commit', '-m', 'init')

    def tearDown(self):
        self.tmp.cleanup()

    def test_refuses_main_checkout(self):
        ok, reason = wt.check_cleanup_eligible(str(self.root), {'active': False, 'branch': 'main'}, str(self.root), 'main')
        self.assertFalse(ok)
        self.assertIn('main', reason.lower())

    def test_refuses_dirty_and_unmerged(self):
        lane = Path(self.tmp.name) / 'lane-dirty'
        git(self.root, 'worktree', 'add', '-b', 'feat/wip', str(lane))
        (lane / 'untracked.txt').write_text('wip\n')
        ok, reason = wt.check_cleanup_eligible(str(lane), {'active': False, 'branch': 'feat/wip'}, str(self.root), 'main')
        self.assertFalse(ok)
        self.assertIn('uncommitted', reason.lower())

        (lane / 'untracked.txt').unlink()
        (lane / 'README.md').write_text('unmerged change\n')
        git(lane, 'add', 'README.md')
        git(lane, 'commit', '-m', 'unmerged')
        ok, reason = wt.check_cleanup_eligible(str(lane), {'active': False, 'branch': 'feat/wip'}, str(self.root), 'main')
        self.assertFalse(ok)
        self.assertIn('not merged', reason.lower())
        with self.assertRaises(ValueError):
            wt.cleanup_worktree(str(lane), {'active': False, 'branch': 'feat/wip'}, str(self.root), 'main')

    def test_removes_clean_merged_worktree_and_branch(self):
        lane = Path(self.tmp.name) / 'lane-merged'
        git(self.root, 'worktree', 'add', '-b', 'feat/done', str(lane))
        (lane / 'done.txt').write_text('done\n')
        git(lane, 'add', 'done.txt')
        git(lane, 'commit', '-m', 'done')
        git(self.root, 'merge', '--no-ff', 'feat/done', '-m', 'merge done')
        ok, _ = wt.check_cleanup_eligible(str(lane), {'active': False, 'branch': 'feat/done'}, str(self.root), 'main')
        self.assertTrue(ok)
        res = wt.cleanup_worktree(str(lane), {'active': False, 'branch': 'feat/done'}, str(self.root), 'main')
        self.assertFalse(lane.exists())
        self.assertTrue(res['branch_deleted'])


if __name__ == '__main__':
    unittest.main()
