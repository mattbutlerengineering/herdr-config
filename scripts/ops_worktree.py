"""Guarded inactive Git worktree cleanup (refuses dirty, unmerged, or main checkouts)."""
import os
from pathlib import Path
import subprocess

from ops_data import default_branch, run


def _is_clean(path):
    try:
        out = run('git', '--no-optional-locks', '-C', path, 'status', '--porcelain', timeout=5)
        return out == ''
    except (OSError, subprocess.SubprocessError):
        return False


def _is_merged(path, repo_root, configured_default=''):
    base = default_branch(repo_root, configured_default)
    if not base:
        return False
    # Check origin/<base> if available, otherwise local <base>.
    targets = []
    try:
        run('git', '-C', repo_root, 'rev-parse', '--verify', f'refs/remotes/origin/{base}', timeout=3)
        targets.append(f'refs/remotes/origin/{base}')
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        run('git', '-C', repo_root, 'rev-parse', '--verify', f'refs/heads/{base}', timeout=3)
        targets.append(f'refs/heads/{base}')
    except (OSError, subprocess.SubprocessError):
        pass
    for ref in targets:
        res = subprocess.run(
            ('git', '-C', path, 'merge-base', '--is-ancestor', 'HEAD', ref),
            capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL
        )
        if res.returncode == 0:
            return True
    return False


def check_cleanup_eligible(path, tree, repo_root, configured_default=''):
    """Return (eligible: bool, reason: str) for safely removing a worktree."""
    if not path or not Path(path).is_dir():
        return False, 'Worktree path missing'
    if not repo_root or not Path(repo_root).is_dir():
        return False, 'Repository root missing'
    if os.path.realpath(path) == os.path.realpath(repo_root):
        return False, 'Refusing to remove main repository checkout'
    if tree.get('active'):
        return False, 'Worktree is active'
    if not _is_clean(path):
        return False, 'Worktree has uncommitted or untracked changes'
    if not _is_merged(path, repo_root, configured_default):
        return False, 'Worktree HEAD is not merged into default branch'
    return True, 'Clean and merged into default branch'


def cleanup_worktree(path, tree, repo_root, configured_default=''):
    """Re-verify safety checks live, remove clean merged worktree, and delete merged branch."""
    ok, reason = check_cleanup_eligible(path, tree, repo_root, configured_default)
    if not ok:
        raise ValueError(reason)
    branch = tree.get('branch', '')
    run('git', '-C', repo_root, 'worktree', 'remove', path, timeout=15)
    branch_deleted = False
    if branch:
        res = subprocess.run(
            ('git', '-C', repo_root, 'branch', '-d', branch),
            capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL
        )
        branch_deleted = res.returncode == 0
    try:
        run('git', '-C', repo_root, 'worktree', 'prune', timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    return {'removed': path, 'branch': branch, 'branch_deleted': branch_deleted}
