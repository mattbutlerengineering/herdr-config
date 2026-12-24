"""Read-only GitHub batches and checkout/agent correlations."""
import json
import os
from pathlib import Path
import re
import subprocess
import time

import ops_config

HOME = Path.home()
CONFIG = HOME / '.config/herdr'
HERDR = os.getenv('HERDR_BIN_PATH') or 'herdr'
TTL = 270


def run(*args, timeout=5):
    return subprocess.run(args, capture_output=True, text=True, check=True,
                          timeout=timeout, stdin=subprocess.DEVNULL).stdout.strip()


def read(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def split_repo(repo_key):
    if '/' not in repo_key:
        raise ValueError(f'Expected owner/name repo key, got {repo_key!r}')
    return repo_key.split('/', 1)


def default_branch(path, configured=''):
    if configured:
        return configured
    try:
        ref = run('git', '-C', path, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD', timeout=3)
        if ref.startswith('origin/'):
            return ref.removeprefix('origin/')
    except (OSError, subprocess.SubprocessError):
        pass
    for candidate in ('main', 'master'):
        try:
            run('git', '-C', path, 'rev-parse', '--verify', candidate, timeout=3)
            return candidate
        except (OSError, subprocess.SubprocessError):
            continue
    return ''


# Paginate the two queues independently. Never publish a partial batch.
PAGE = 'pageInfo { hasNextPage endCursor }'
ORDER = 'orderBy:{field:UPDATED_AT,direction:DESC}'
PULLS = '''pullRequests(first:50,states:OPEN,after:$p,ORDER) {
 PAGE nodes { number title headRefName headRefOid headRepository { nameWithOwner }
 reviewDecision isDraft mergeable mergeStateStatus
 reviewThreads(first:50) { pageInfo { hasNextPage } nodes { isResolved } }
 closingIssuesReferences(first:30) { nodes { number repository { nameWithOwner } } }
 commits(last:1) { nodes { commit { statusCheckRollup { state
 contexts(first:50) { nodes { ... on CheckRun { name conclusion } } } } } } } }
}'''
ISSUES = '''issues(first:100,states:OPEN,after:$i,ORDER) {
 PAGE nodes { number title labels(first:50) { nodes { name } } }
}'''
RECENT = '''recent:pullRequests(first:10,states:MERGED,ORDER) {
 nodes { number title mergedAt } }'''


def github(repo_key):
    owner, name = split_repo(repo_key)
    cursors = {'p': None, 'i': None}
    data = {'prs': [], 'issues': []}
    while cursors:
        fields = []
        params = []
        for key, cursor in cursors.items():
            fields.append(PULLS if key == 'p' else ISSUES)
            if cursor:
                params.extend(['-f', f'{key}={cursor}'])
        if 'recent' not in data:
            fields.append(RECENT)
        variables = ','.join(f'${key}:String' for key in cursors)
        query = (f'query({variables}) {{ repository(owner:"{owner}", name:"{name}") {{ '
                 + ' '.join(fields).replace('ORDER', ORDER).replace('PAGE', PAGE) + ' } }')
        result = json.loads(run('gh', 'api', 'graphql', '-f', 'query=' + query,
                                *params, timeout=18))
        if result.get('errors'):
            raise ValueError('GraphQL errors')
        batch = result['data']['repository']
        if 'recent' not in data:
            data['recent'] = batch['recent']['nodes']
        for key in list(cursors):
            page = batch['pullRequests' if key == 'p' else 'issues']
            for item in page['nodes']:
                if key == 'i':
                    item['ready'] = any(label['name'].lower() == 'ready'
                                        for label in item.pop('labels')['nodes'])
                    data['issues'].append(item)
                else:
                    commits = item.pop('commits')['nodes']
                    rollup = commits[-1]['commit']['statusCheckRollup'] if commits else None
                    item['ci'] = (rollup or {}).get('state', '—')
                    threads = item.pop('reviewThreads')
                    item['threads'] = sum(not t['isResolved'] for t in threads['nodes'])
                    item['more_threads'] = threads['pageInfo']['hasNextPage']
                    item['failures'] = [c['name'] for c in (rollup or {}).get('contexts', {}).get('nodes', [])
                                        if c.get('conclusion') in ('FAILURE', 'TIMED_OUT', 'ACTION_REQUIRED')]
                    item['links'] = [n['number'] for n in item.pop('closingIssuesReferences')['nodes']
                                     if n['repository']['nameWithOwner'] == repo_key]
                    data['prs'].append(item)
            info = page['pageInfo']
            if info['hasNextPage']:
                if not info['endCursor'] or cursors[key] == info['endCursor']:
                    raise ValueError('invalid cursor')
                cursors[key] = info['endCursor']
            else:
                del cursors[key]
    data['at'] = time.time()
    return data


def inventory(cfg=None):
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    trees = {}
    for repo in cfg.get('repos', []):
        local = repo.get('local_path')
        if not local:
            continue
        root = Path(local)
        if not root.is_dir():
            continue
        output = run('git', '-C', root, 'worktree', 'list', '--porcelain', '-z')
        for record in output.split('\0\0'):
            fields = dict(line.split(' ', 1) for line in record.split('\0') if ' ' in line)
            if 'HEAD' in fields:
                trees[os.path.realpath(fields['worktree'])] = dict(
                    repo=repo['key'], sha=fields['HEAD'],
                    branch=fields.get('branch', '').removeprefix('refs/heads/'))
    return trees


def inspect_tree(path, tree, max_touched=500, configured_default=''):
    try:
        lines = run('git', '--no-optional-locks', '-C', path, 'status',
                    '--porcelain=v2', '--branch', timeout=8).splitlines()
        headers = dict(line[2:].split(' ', 1) for line in lines if line.startswith('# '))
        branch = headers['branch.head']
        # A file can change repeatedly while the number of dirty files stays fixed.
        # Bound metadata reads even during a large code generation run.
        changed = [s for s in lines if not s.startswith('# ')]
        latest = 0
        touched = set()
        for line in changed[:max_touched]:
            fields = {'1': 8, '2': 9, 'u': 10, '?': 1}.get(line[:1])
            if not fields:
                continue
            name = line.split(' ', fields)[-1].split('\t')[0]
            touched.add(name)
            if len(touched) <= 100:
                try:
                    latest = max(latest, os.lstat(os.path.join(path, name)).st_mtime_ns)
                except OSError:
                    pass
        base = default_branch(path, configured_default)
        clean_branch = '' if branch == '(detached)' else branch
        # Collect branch-level committed files ahead of merge-base (skip clean default branch).
        if len(touched) < max_touched and (clean_branch != base or changed):
            base_ref = ''
            if base:
                for candidate in (f'refs/remotes/origin/{base}', f'refs/heads/{base}'):
                    try:
                        run('git', '--no-optional-locks', '-C', path, 'rev-parse', '--verify', candidate, timeout=3)
                        base_ref = candidate
                        break
                    except (OSError, subprocess.SubprocessError):
                        continue
            if base_ref:
                try:
                    mb = run('git', '--no-optional-locks', '-C', path, 'merge-base', base_ref, 'HEAD', timeout=4)
                    if mb:
                        diff_out = run('git', '--no-optional-locks', '-C', path, 'diff', '--name-only',
                                       f'{mb}...HEAD', timeout=5)
                        for fname in diff_out.splitlines():
                            if fname:
                                touched.add(fname)
                            if len(touched) >= max_touched:
                                break
                except (OSError, subprocess.SubprocessError):
                    pass
        ordered = sorted(touched)[:max_touched]
        tree.update(branch=clean_branch, sha=headers['branch.oid'], dirty=len(changed),
                    edited=latest, touched=ordered, touched_count=len(ordered))
    except (OSError, subprocess.SubprocessError, KeyError):
        tree['dirty'] = None
    return tree


def numbered(branch):
    match = re.match(r'^(?:[^/]+/)*(?:issue-)?([1-9]\d*)(?:[-_/]|$)', branch)
    return int(match[1]) if match and not branch.startswith('lane/') else None


def associations(tree, prs, override):
    branch = tree['branch']
    issue = numbered(branch)
    issues = list(override.get('issues', [issue] if issue else []))
    direct = []
    for pr in prs:
        source = (pr.get('headRepository') or {}).get('nameWithOwner')
        if (branch and branch == pr['headRefName'] and source == tree['repo']) or (
                not branch and tree['sha'] == pr['headRefOid']):
            direct.append(pr['number'])
            if 'issues' not in override and 'prs' not in override:
                issues.extend(pr['links'])
    related = set(issues)
    numbers = list(override.get('prs', direct))
    for pr in prs:
        if 'prs' not in override and related.intersection(pr['links']):
            numbers.append(pr['number'])
        if pr['number'] in numbers and 'issues' not in override:
            issues.extend(pr['links'])
    return list(dict.fromkeys(issues)), list(dict.fromkeys(numbers))


def priority(pr):
    if pr['mergeable'] == 'CONFLICTING' or pr['ci'] in ('ERROR', 'FAILURE'):
        return 0
    if pr.get('threads') or pr.get('more_threads') or pr['reviewDecision'] == 'CHANGES_REQUESTED':
        return 1
    if pr['isDraft']:
        return 3
    if pr['reviewDecision'] != 'APPROVED':
        return 1
    return 2 if pr['ci'] == 'SUCCESS' else 3


def badge(pr):
    if pr['mergeable'] == 'CONFLICTING':
        return 'conflict'
    return {'SUCCESS': '✓', 'FAILURE': '✗ CI', 'ERROR': '✗ CI',
            'PENDING': '…', 'EXPECTED': '…'}.get(pr['ci'], '—') + (
                ' draft' if pr['isDraft'] else
                {'APPROVED': ' approved', 'CHANGES_REQUESTED': ' changes'}.get(
                    pr['reviewDecision'], ' review'))


def checkout(cwd, trees):
    if cwd:
        path = Path(os.path.realpath(cwd))
        for parent in (path, *path.parents):
            if str(parent) in trees:
                return str(parent)
    return ''


def external_paths(trees):
    """Check development processes' working directories without walking checkouts."""
    try:
        output = run('lsof', '-nP', '-a', '-u', str(os.getuid()), '-d', 'cwd',
                     '-c', '/^(codex|claude|agy|node|cursor|opencode)/i', '-Fn', timeout=3)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {checkout(line[1:], trees) for line in output.splitlines() if line.startswith('n/')}


def correlate(snapshot, trees, batches, overrides, external=()):
    agents = {a['pane_id']: a for a in snapshot['agents']}
    rows = []
    for pane in snapshot['panes']:
        agent = agents.get(pane['pane_id'], {})
        cwd = (agent.get('foreground_cwd') or pane.get('foreground_cwd')
               or agent.get('cwd') or pane.get('cwd'))
        path = checkout(cwd, trees)
        if agent or path:
            rows.append(dict(path=path, pane=pane['pane_id'], ws=pane['workspace_id'],
                             identity=(agent.get('agent_session') or {}).get('value') or pane.get('terminal_id') or pane['pane_id'],
                             revision=agent.get('revision', pane.get('revision')),
                             scroll=pane.get('scroll', {}).get('max_offset_from_bottom'),
                             name=agent.get('name') or agent.get('agent') or '',
                             kind=agent.get('agent', ''), state=agent.get('agent_status', ''),
                             focused=pane.get('focused', False)))
    active = {r['path'] for r in rows}.union(external)
    for path, tree in trees.items():
        repo_key = tree['repo']
        alias = repo_key.split('/', 1)[-1]
        override = overrides.get(path, overrides.get(repo_key + ':' + tree['branch'],
                                                       overrides.get(alias + ':' + tree['branch'], {})))
        batch = batches.get(repo_key, {})
        issues, prs = associations(tree, batch.get('prs', []), override)
        tree.update(issues=issues, prs=prs, task=override.get('task', ''), active=bool(path in active or override.get('active')
                    or (prs and time.time() - batch.get('at', 0) < TTL)))
    return rows
