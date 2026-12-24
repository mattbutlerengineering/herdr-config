"""Guarded inactive Git worktree cleanup and safe .worktreeinclude/CoW seeding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import ops_config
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


def parse_worktreeinclude(repo_root):
    """Read patterns from <repo_root>/.worktreeinclude (ignoring blanks and # comments)."""
    inc = Path(repo_root) / '.worktreeinclude'
    if not inc.is_file():
        return []
    patterns = []
    try:
        for line in inc.read_text(encoding='utf-8').splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            patterns.append(stripped)
    except OSError:
        return []
    return patterns


def _is_within(child, root):
    try:
        child_real = os.path.realpath(child)
        root_real = os.path.realpath(root)
        return child_real == root_real or child_real.startswith(root_real + os.sep)
    except OSError:
        return False


def _has_traversal(pattern):
    norm = pattern.replace('\\', '/')
    if norm.startswith('/') or os.path.isabs(pattern):
        return True
    parts = Path(norm).parts
    return '..' in parts or '.git' in parts


def _copy_cow(src, dst, platform=None):
    """Copy src to dst using copy-on-write when supported, falling back to stdlib copy."""
    plat = sys.platform if platform is None else platform
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = None
    if plat == 'darwin':
        cmd = ['cp', '-cR', str(src), str(dst)]
    elif plat.startswith('linux'):
        cmd = ['cp', '--reflink=auto', '-r', str(src), str(dst)]
    if cmd:
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
            if res.returncode == 0:
                return 'cow'
        except (OSError, subprocess.SubprocessError):
            if dst.exists():
                if dst.is_dir():
                    shutil.rmtree(dst, ignore_errors=True)
                else:
                    dst.unlink(missing_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)
    return 'copy'


def _expand_pattern(root, pattern):
    """Expand a relative path or glob strictly inside root."""
    if _has_traversal(pattern):
        return [], True
    matches = []
    cleaned = pattern.rstrip('/')
    if not cleaned:
        return [], True
    if any(ch in cleaned for ch in '*?['):
        candidates = sorted(root.glob(cleaned))
    else:
        direct = root / cleaned
        candidates = [direct] if direct.exists() or direct.is_symlink() else []
    rejected = False
    for cand in candidates:
        rel = cand.relative_to(root)
        if '.git' in rel.parts or '..' in rel.parts:
            rejected = True
            continue
        if not _is_within(cand, root):
            rejected = True
            continue
        matches.append((cand, rel))
    return matches, rejected


def seed_worktree(repo_root, worktree_path, copy_patterns=None, cow_patterns=None, platform=None):
    """Copy declared ignored files and optional CoW seeds into a fresh worktree without clobbering."""
    root = Path(os.path.realpath(repo_root))
    dest = Path(os.path.realpath(worktree_path))
    result = {'copied': [], 'seeded': [], 'skipped': [], 'rejected': []}
    if not root.is_dir() or not dest.is_dir() or root == dest:
        return result

    all_copy = list(dict.fromkeys([*parse_worktreeinclude(root), *(copy_patterns or [])]))
    all_cow = list(dict.fromkeys(cow_patterns or []))

    for pattern in all_copy:
        matches, bad = _expand_pattern(root, pattern)
        if bad:
            result['rejected'].append(pattern)
        for src, rel in matches:
            target = dest / rel
            if target.exists() or target.is_symlink():
                result['skipped'].append(str(rel))
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if not _is_within(target.parent, dest):
                result['rejected'].append(str(rel))
                continue
            if src.is_dir():
                shutil.copytree(src, target, symlinks=True)
            else:
                shutil.copy2(src, target)
            result['copied'].append(str(rel))

    for pattern in all_cow:
        matches, bad = _expand_pattern(root, pattern)
        if bad:
            result['rejected'].append(pattern)
        for src, rel in matches:
            target = dest / rel
            if target.exists() or target.is_symlink():
                result['skipped'].append(str(rel))
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if not _is_within(target.parent, dest):
                result['rejected'].append(str(rel))
                continue
            _copy_cow(src, target, platform=platform)
            result['seeded'].append(str(rel))

    return result


def _primary_checkout_for(worktree_path):
    """Locate the primary checkout root for a Git worktree."""
    try:
        common = run('git', '-C', str(worktree_path), 'rev-parse', '--path-format=absolute', '--git-common-dir', timeout=3)
        p = Path(common)
        if p.name == '.git':
            return str(p.parent)
    except (OSError, subprocess.SubprocessError):
        pass
    return ''


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == 'seed':
        wt_path = sys.argv[2]
        cfg = ops_config.load_safe()[0]
        repo = ops_config.find_repo_for_path(wt_path, cfg) or {}
        repo_root = repo.get('local_path') or _primary_checkout_for(wt_path)
        summary = seed_worktree(
            repo_root, wt_path,
            copy_patterns=repo.get('worktree_copy', []),
            cow_patterns=repo.get('worktree_cow_seed', []),
        ) if repo_root else {'copied': [], 'seeded': [], 'skipped': [], 'rejected': []}
        print(json.dumps(summary))
        raise SystemExit(0)
    raise SystemExit(2)
