"""Keyboard-driven Ops popup. No network requests on the render path."""
import curses
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import time

from ops_attention import WAITING, format_ttl, pr_status
from ops_briefing import should_banner, show_briefing
from ops_collect import CACHE, STATE, request, summary
import ops_config
from ops_data import (CONFIG, HERDR, TTL, badge, inspect_tree,
                      priority, read, run)
from ops_diff import review_diff
from ops_dispatch import available_agents, dispatch_ready_issue, issue_prompt
from ops_inspector import confirm, inspect
from ops_worktree import check_cleanup_eligible, cleanup_worktree

VIEWS = ['Overview', 'Agents', 'Issues', 'PRs', 'CI', 'Worktrees', 'Inactive', 'Inbox']
GROUPS = ['Needs attention', 'Review / decision', 'Approved · passing',
          'Implementation / verification', 'Ready issues', 'Recently completed']
ACTION = CONFIG / 'plugins/herdr-ops/action-preview-link.sh'
EDITOR_ACTION = CONFIG / 'plugins/herdr-ops/action-open-editor.sh'
SECOND_OPINION_ACTION = CONFIG / 'plugins/herdr-ops/action-second-opinion.sh'


@dataclass
class Row:
    group: int
    label: str
    repo: str = ''
    path: str = ''
    pane: str = ''
    prs: tuple = ()
    issues: tuple = ()
    kind: str = ''
    extra: object = None

    def identity(self):
        if self.kind == 'collision':
            return ('collision', self.repo, self.label)
        if self.path or not self.repo:
            return ('local', self.path, self.pane)
        return (self.repo, 'pr', self.prs[0]) if self.prs else (self.repo, 'issue', self.issues[0])

    def url(self, issue=False, index=0):
        if self.issues and (issue or not self.prs):
            suffix = f'issues/{self.issues[index % len(self.issues)]}'
        elif self.prs and not issue:
            suffix = f'pull/{self.prs[index % len(self.prs)]}'
        else:
            return ''
        return f'https://github.com/{self.repo}/{suffix}'


def refs(numbers):
    return ' '.join(f'#{n}' for n in numbers)


def rows(data, view, query, cfg=None):
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    result = []
    agents = {}
    owners = {}
    for pane in data.get('panes', []):
        if pane['kind']:
            agents.setdefault(pane['path'], pane['pane'])
    for path, tree in data.get('trees', {}).items():
        if path in agents:
            for key in ('prs', 'issues'):
                for number in tree[key]:
                    owners.setdefault((tree['repo'], key, number), agents[path])
    if view in (0, 7):
        for col in data.get('collisions', []):
            sample = ', '.join((col.get('zones') or []) + (col.get('files') or []))[:60]
            brs = ' ↔ '.join(col.get('branches', []))
            label = f"⚡ {col['count']} shared with {brs} ({sample})"
            result.append(Row(0, label, col['repo'], kind='collision', extra=col))
    if view in (0, 1, 5, 6, 7):
        entries = [(p['path'], p) for p in data.get('panes', []) if p['kind']] if view in (0, 1, 7) else []
        if view != 1:
            entries.extend((path, {}) for path, t in data.get('trees', {}).items()
                           if (view == 0 and t['active'] and path not in agents)
                           or (view == 5 and t['active']) or (view == 6 and not t['active']))
        for path, pane in entries:
            tree = data['trees'].get(path, {})
            repo = tree.get('repo', '')
            state = pane.get('state', '')
            group = 0 if state in WAITING else (5 if state == 'done' else 3)
            phase = pane.get('phase', '')
            if phase in ('Possible stall', 'Check idle edits', 'High context'):
                group = 0
            if view == 7:
                if group != 0 and phase != 'Available':
                    continue
                group = 0 if group == 0 else 5
            name = pane.get('name') or Path(path).name
            branch = tree.get('branch') or ('detached ' + tree['sha'][:8] if tree else '')
            kind = pane.get('kind', '')
            label = ' '.join(filter(None, (state, name, kind if kind != name else '', branch)))
            if phase:
                label = f"{name} · {phase} · {state} {pane['duration']}"
                if pane['task']:
                    label += ' · ' + pane['task']
                label += f" · activity {pane['quiet']} ago · {kind} {branch}"
            if pane.get('ctx_pct') is not None:
                label += f" · ctx {int(round(pane['ctx_pct']))}%"
            if pane.get('cache_remaining'):
                label += f" · cache {format_ttl(pane['cache_remaining'])}"
            if pane.get('ports'):
                label += ' · :' + ',:'.join(str(p) for p in pane['ports'])
            if tree.get('dirty') is not None:
                label += f" · {tree['dirty']} dirty" if tree['dirty'] else ' · clean'
            prs, issues = tree.get('prs', []), tree.get('issues', [])
            if prs or issues:
                label += ' · ' + ' → '.join(filter(None, (refs(issues), refs(prs))))
            result.append(Row(group, label.strip(), repo, path, pane.get('pane') or agents.get(path, ''), prs, issues))
    allowed_repos = {r['key'] for r in cfg.get('repos', [])}
    for repo, batch in data.get('repos', {}).items():
        if allowed_repos and repo not in allowed_repos:
            continue
        short = ops_config.repo_alias(repo, cfg)
        if view in (0, 3, 4, 7):
            for pr in batch['prs']:
                n = pr['number']
                label = f"{short} #{n}  {badge(pr)}  {pr['title']}  {pr['headRefName']} {refs(pr['links'])}"
                phase = pr_status(pr)
                if view == 7:
                    if time.time() - batch['at'] >= TTL or repo in data.get('errors', []):
                        continue
                    if priority(pr) not in (0, 1) and phase != 'Ready to ship':
                        continue
                    label = f"{phase} · {label}"
                if pr.get('threads') or pr.get('more_threads'):
                    count = str(pr.get('threads', 0))
                    thread_label = f'{count} unresolved'
                    if pr.get('more_threads'):
                        thread_label = f'{count}+ unresolved' if pr.get('threads') else 'Check threads'
                    label = thread_label + ' · ' + label
                if view == 4:
                    label = f"{pr['ci']}  " + label
                result.append(Row(priority(pr), label, repo, pane=owners.get((repo, 'prs', n), ''),
                                  prs=(n,), issues=pr['links']))
        if view in (0, 2):
            for item in batch['issues']:
                if view == 0 and not item['ready']:
                    continue
                n = item['number']
                label = f"{short} #{n}  " + ('ready  ' if item['ready'] else '') + item['title']
                result.append(Row(4, label, repo, pane=owners.get((repo, 'issues', n), ''),
                                  issues=(n,), kind='issue', extra=item))
        if view == 0:
            for pr in batch['recent']:
                result.append(Row(5, f"{short} #{pr['number']} merged  {pr['title']}", repo, prs=(pr['number'],)))
    if query:
        result = [r for r in result if query.casefold() in (r.label + ' ' + r.path + ' ' + r.repo).casefold()]
    return sorted(result, key=lambda r: r.group)


def navigate(row, key, index=0):
    if key in ('j', '\n') and row.pane:
        run(HERDR, 'agent', 'focus', row.pane)
        return True
    url = row.url(key == 'i', index)
    if key != 'j' and url:
        snap = json.loads(run(HERDR, 'api', 'snapshot'))['result']['snapshot']
        env = dict(os.environ, HERDR_PANE_ID=snap.get('focused_pane_id') or os.getenv('HERDR_PANE_ID', ''))
        subprocess.run(['bash', ACTION, url], env=env, capture_output=True, timeout=8, check=True)
        return True
    return False


def show_collisions(win, data, selected=None):
    collisions = data.get('collisions', [])
    if selected and selected.kind == 'collision' and isinstance(selected.extra, dict):
        collisions = [selected.extra]
    if not collisions:
        return 'No active cross-worktree collisions'
    lines = []
    agents = {}
    for p in data.get('panes', []):
        if p.get('kind') and p.get('path'):
            agents.setdefault(p['path'], p['pane'])
    for col in collisions:
        lines.append((f"⚡ {col['repo']}  {' ↔ '.join(col.get('branches', []))}", ''))
        for zone in col.get('zones', []):
            lines.append((f"  zone: {zone}", ''))
        for fname in col.get('files', []):
            lines.append((f"  file: {fname}", ''))
        for p in col.get('paths', []):
            pane_id = agents.get(p, '')
            tag = f" [agent {pane_id}]" if pane_id else ''
            lines.append((f"  worktree: {p}{tag}", pane_id))
    pos = 0
    while True:
        height, width = win.getmaxyx()
        win.erase()
        win.addnstr(0, 0, 'COLLISION RADAR · j jump to agent · q back', max(0, width - 1), curses.A_BOLD)
        cap = max(1, height - 3)
        start = max(0, min(pos - cap // 2, max(0, len(lines) - cap)))
        for idx, (text, _) in enumerate(lines[start:start + cap], start):
            win.addnstr(1 + idx - start, 0, text, max(0, width - 1),
                        curses.A_REVERSE if idx == pos else 0)
        try:
            key = win.get_wch()
        except curses.error:
            continue
        if key in ('q', 'Q', '\x1b'):
            return ''
        if key in (curses.KEY_UP, curses.KEY_DOWN):
            pos = max(0, min(len(lines) - 1, pos + (1 if key == curses.KEY_DOWN else -1)))
        elif key in ('j', '\n') and lines[pos][1]:
            run(HERDR, 'agent', 'focus', lines[pos][1])
            return 'Focused colliding agent'


def preserve_selection(old, new, pos):
    pos = max(0, min(pos, len(old) - 1))
    if old:
        key = old[pos].identity()
        for index, row in enumerate(new):
            if row.identity() == key:
                return index
    return max(0, min(pos, len(new) - 1))


def dashboard(win):
    request()
    cfg = ops_config.load_safe()[0]
    curses.curs_set(0)
    win.timeout(500)
    colors = [0] * 6
    if curses.has_colors():
        curses.use_default_colors()
        palette = [167, 178, 107, 73, 176, 252] if curses.COLORS >= 256 else [1, 3, 2, 6, 5, 7]
        for i, color in enumerate(palette):
            curses.init_pair(i + 1, color, -1)
            colors[i] = curses.color_pair(i + 1)
    view = pos = target = 0
    query = message = ''
    editing = False
    data, items, stamp = {}, [], None
    title = cfg.get('ops_title', 'HERDR OPS')
    while True:
        try:
            current = (STATE.stat().st_mtime_ns, view, query)
        except FileNotFoundError:
            current = (0, view, query)
        if stamp != current:
            previous = items if stamp and stamp[1:] == current[1:] else []
            if not stamp or stamp[0] != current[0]:
                data = read(STATE, {})
                cfg = ops_config.load_safe()[0]
                title = cfg.get('ops_title', 'HERDR OPS')
            items = rows(data, view, query, cfg)
            pos = preserve_selection(previous, items, pos)
            stamp = current
        pos = max(0, min(pos, len(items) - 1))
        height, width = win.getmaxyx()
        capacity = max(1, height - 8)
        top = min(max(0, pos - capacity // 2), max(0, len(items) - capacity))
        win.erase()

        def line(y, text, attr=0):
            if 0 <= y < height:
                try:
                    win.addnstr(y, 0, ''.join(c if c.isprintable() else ' ' for c in text),
                                max(0, width - 1), attr)
                except curses.error:
                    pass

        header_summary = summary(data, cfg)
        if data.get('keep_awake_active'):
            header_summary += ' · awake'
        line(0, f'{title}   ' + header_summary, colors[1] | curses.A_BOLD)
        line(1, '  '.join(f'{i+1} ' + (f'[{v}]' if i == view else v) for i, v in enumerate(VIEWS)), colors[3])
        freshness = []
        allowed_repos = {r['key'] for r in cfg.get('repos', [])}
        for repo, batch in data.get('repos', {}).items():
            if allowed_repos and repo not in allowed_repos:
                continue
            age = int(time.time() - batch['at'])
            freshness.append(ops_config.repo_alias(repo, cfg) + f' {age}s' + (' stale' if age >= TTL else ''))
        if should_banner(CACHE):
            freshness.insert(0, 'Press B for Catch-Up Briefing')
        if view == 7 and not items and not query:
            line(4, 'No current alerts · check source freshness above')
        if data.get('fetching'):
            freshness.append('refreshing…')
        if data.get('errors'):
            freshness.insert(0, 'Failed · ' + ', '.join(data['errors']))
        line(2, '   '.join(freshness) or 'Waiting for collector…', colors[0] if data.get('errors') else 0)
        for index, row in enumerate(items[top:top + capacity], top):
            prefix = (GROUPS[row.group] + '  ') if view == 0 and (index == top or items[index-1].group != row.group) else ''
            line(3 + index - top, ('› ' if pos == index else '  ') + prefix + row.label,
                 colors[row.group] | (curses.A_REVERSE if pos == index else 0))
        selected = items[pos] if items else None
        detail = 'No matches'
        if selected:
            detail = selected.path or selected.url() or selected.pane
            if len(selected.prs) > 1 or len(selected.issues) > 1:
                links = [f'{key} #{nums[target % len(nums)]}' for key, nums in
                         [('g', selected.prs), ('i', selected.issues)] if nums]
                detail = '[] cycle  ' + '  '.join(links) + '  ' + detail
        line(height - 4, message or detail, colors[3])
        line(height - 3, f'{pos+1 if items else 0}/{len(items)}   /{query}' + ('▏' if editing else ''), curses.A_BOLD)
        line(height - 2, '↑↓ / search  Enter jump  j agent  g PR  i issue  d stat  D diff  v 2nd-op  e edit  x radar  B brief')
        line(height - 1, '8 inbox  c checks/threads  I new-issue  N dispatch  X cleanup(6)  r refresh  a trend  q close', colors[1])
        try:
            key = win.get_wch()
        except curses.error:
            continue
        message = ''
        if not editing and key in ('[', ']'):
            target += 1 if key == ']' else -1
            continue
        if key not in ('i', 'g', 'j', 'c', '\n'):
            target = 0
        if editing:
            if key in ('\n', '\x1b'):
                editing = False
                if key == '\x1b':
                    query = ''
            elif key in (curses.KEY_BACKSPACE, '\x7f', '\b'):
                query = query[:-1]
            elif isinstance(key, str) and key.isprintable():
                query += key
            pos = 0
        elif key in ('q', 'Q', '\x1b'):
            return
        elif key == '/':
            editing, query = True, ''
        elif key in (curses.KEY_DOWN, curses.KEY_UP, curses.KEY_NPAGE, curses.KEY_PPAGE):
            pos += {curses.KEY_DOWN: 1, curses.KEY_UP: -1, curses.KEY_NPAGE: capacity,
                    curses.KEY_PPAGE: -capacity}[key]
        elif key == '\t' or isinstance(key, str) and key in '12345678':
            view = (view + 1) % len(VIEWS) if key == '\t' else int(key) - 1
            pos = 0
            if view in (5, 6):
                request('inventory')
        elif key in ('B',):
            message = show_briefing(win, CACHE, data, navigate, inspect)
        elif key == 'x' or (key == '\n' and selected and selected.kind == 'collision'):
            message = show_collisions(win, data, selected if selected and selected.kind == 'collision' else None)
        elif key == 'c' and selected and selected.prs:
            message = inspect(win, data, selected.repo, selected.prs[target % len(selected.prs)])
        elif key == 'e':
            if not selected or not selected.path:
                message = 'Selected row has no local checkout path'
                continue
            try:
                subprocess.run(['bash', str(EDITOR_ACTION), selected.path], capture_output=True, timeout=5)
                message = f'Opened {selected.path} in editor'
            except (OSError, subprocess.SubprocessError) as exc:
                message = f'Editor launch failed: {exc}'
        elif key == 'X' and view == 6 and selected and selected.path:
            tree = data.get('trees', {}).get(selected.path, {})
            repo_cfg = ops_config.repo_map(cfg).get(selected.repo, {})
            repo_root = repo_cfg.get('local_path', '')
            ok, reason = check_cleanup_eligible(selected.path, tree, repo_root, repo_cfg.get('default_branch', ''))
            if not ok:
                message = f'Cleanup refused: {reason}'
                continue
            if confirm(win, f"Remove clean merged worktree {selected.path} (branch {tree.get('branch') or 'detached'})?"):
                try:
                    res = cleanup_worktree(selected.path, tree, repo_root, repo_cfg.get('default_branch', ''))
                    request('inventory')
                    message = f"Removed {res['removed']}" + (' (branch deleted)' if res['branch_deleted'] else '')
                except (OSError, subprocess.SubprocessError, ValueError) as exc:
                    message = f'Cleanup failed: {exc}'
            else:
                message = 'Cancelled'
        elif key in ('r', 'R', 'm', 'M'):
            request('refresh')
            message = 'Refresh requested'
        elif key in ('a', 'A'):
            trend = cfg.get('trend_cmd')
            if not trend:
                message = 'No trend_cmd configured in ops-config.json'
                continue
            cwd = trend.get('cwd') or None
            curses.endwin()
            try:
                subprocess.call(trend['command'], cwd=cwd)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f'Trend command failed: {exc}')
            input('Press Enter to return')
            win.refresh()
        elif key == 'd' and selected and selected.path:
            tree = data['trees'][selected.path].copy()
            inspect_tree(selected.path, tree)
            message = (tree['branch'] or tree['sha'][:12]) + (' · unavailable' if tree['dirty'] is None else f" · {tree['dirty']} dirty")
        elif key == 'D' and selected and selected.path:
            repo_cfg = ops_config.repo_map(cfg).get(selected.repo, {})
            message = review_diff(win, selected.path, data, repo_cfg.get('default_branch', ''))
        elif key == 'v' and selected and (selected.path or selected.pane):
            try:
                res = subprocess.run(
                    ['bash', str(SECOND_OPINION_ACTION), selected.path, selected.pane, selected.url()],
                    capture_output=True, text=True, timeout=15
                )
                message = (res.stdout or res.stderr).strip()[:120] or 'Second opinion launched'
            except (OSError, subprocess.SubprocessError) as exc:
                message = f'Second opinion failed: {exc}'
        elif key == 'I':
            target_path = selected.path if selected and selected.path else ''
            script = Path(__file__).resolve().parent / 'ops_issue_create.py'
            curses.endwin()
            try:
                subprocess.call(['python3', '-B', str(script), target_path])
            except (OSError, subprocess.SubprocessError) as exc:
                print(f'Issue creator failed: {exc}')
            input('Press Enter to return')
            win.refresh()
            request('refresh')
            message = 'Refreshed after issue creator'
        elif key == 'N' and selected and selected.kind == 'issue' and isinstance(selected.extra, dict):
            item = selected.extra
            if not item.get('ready'):
                message = 'Dispatch applies to ready-labeled issues'
                continue
            repo_cfg = ops_config.repo_map(cfg).get(selected.repo)
            if not repo_cfg or not repo_cfg.get('local_path'):
                message = f'No local_path configured for {selected.repo}'
                continue
            agents = available_agents()
            if not agents:
                message = 'No supported agent CLI installed (codex, claude, agy)'
                continue
            agent_kind = agents[0]
            prompt_preview = issue_prompt(selected.repo, item['number'])
            if confirm(win, f"Dispatch {selected.repo} #{item['number']} to {agent_kind}?\n{prompt_preview}"):
                try:
                    dispatched = dispatch_ready_issue(
                        repo_cfg, item['number'], item.get('title', ''), agent_kind,
                        cfg.get('worktrees_root', '')
                    )
                    request('inventory')
                    message = f"Dispatched {dispatched['branch']} ({dispatched['agent']})"
                except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
                    message = f'Dispatch failed: {exc}'
            else:
                message = 'Cancelled'
        elif selected and key in ('j', 'g', 'i', '\n'):
            try:
                if navigate(selected, key, target):
                    return
                message = 'No matching target'
            except (OSError, subprocess.SubprocessError, KeyError, ValueError):
                message = 'Target unavailable · refresh and try again'


if __name__ == '__main__':
    curses.wrapper(dashboard)
