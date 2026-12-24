"""Mid-session local hunk diff review with guarded inline feedback to an agent pane."""
import curses
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from ops_data import HERDR, checkout, default_branch, run
from ops_inspector import confirm

SCOPES = ('working', 'staged', 'branch')
HUNK_RE = re.compile(r'^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$')


@dataclass
class Hunk:
    file: str
    header: str
    old_start: int
    new_start: int
    lines: list

    @property
    def id(self):
        return f'{self.file}:{self.new_start}:{self.header}'


def parse_diff(text):
    """Parse unified git diff output into structured Hunk objects."""
    hunks = []
    cur_file = ''
    cur_hunk = None
    for line in text.splitlines():
        if line.startswith('diff --git '):
            if cur_hunk:
                hunks.append(cur_hunk)
                cur_hunk = None
            parts = line.split(' ')
            if len(parts) >= 4:
                cur_file = parts[3].removeprefix('b/')
        elif line.startswith('+++ '):
            candidate = line[4:].strip()
            if candidate != '/dev/null':
                cur_file = candidate.removeprefix('b/')
        elif line.startswith('@@ '):
            if cur_hunk:
                hunks.append(cur_hunk)
            m = HUNK_RE.match(line)
            old_start = int(m[1]) if m else 0
            new_start = int(m[2]) if m else 0
            cur_hunk = Hunk(cur_file, line, old_start, new_start, [])
        elif cur_hunk is not None:
            cur_hunk.lines.append(line)
    if cur_hunk:
        hunks.append(cur_hunk)
    return hunks


def diff_command(path, scope, configured_default=''):
    if scope == 'staged':
        return ('git', '--no-optional-locks', '-C', path, 'diff', '--staged', '--no-color')
    if scope == 'branch':
        base = default_branch(path, configured_default)
        if not base:
            return ()
        for candidate in (f'refs/remotes/origin/{base}', f'refs/heads/{base}'):
            try:
                mb = run('git', '--no-optional-locks', '-C', path, 'merge-base', candidate, 'HEAD', timeout=4)
                if mb:
                    return ('git', '--no-optional-locks', '-C', path, 'diff', '--no-color', f'{mb}...HEAD')
            except (OSError, subprocess.SubprocessError):
                continue
        return ()
    return ('git', '--no-optional-locks', '-C', path, 'diff', '--no-color')


def load_hunks(path, scope='working', configured_default=''):
    cmd = diff_command(path, scope, configured_default)
    if not cmd:
        return []
    try:
        return parse_diff(run(*cmd, timeout=10))
    except (OSError, subprocess.SubprocessError):
        return []


def format_feedback(path, scope, hunks, notes):
    """Build structured local-review feedback for annotated hunks."""
    selected = [h for h in hunks if notes.get(h.id)]
    if not selected:
        return ''
    head = ''
    try:
        head = run('git', '-C', path, 'rev-parse', '--short', 'HEAD', timeout=3)
    except (OSError, subprocess.SubprocessError):
        head = 'unknown'
    lines = [f'Local diff review feedback ({scope}, HEAD {head}) in {path}:']
    for h in selected:
        lines.append(f'- {h.file}:{h.new_start} ({h.header}): {notes[h.id].strip()}')
    lines.append('Address each item and report the changes made.')
    return '\n'.join(lines)


def verify_and_send(path, expected_head, target_pane, expected_identity, feedback, trees=None):
    """Verify live pane identity, idle/done state, checkout path, and HEAD before prompting."""
    if not feedback.strip():
        raise ValueError('No feedback notes to send')
    live_head = run('git', '-C', path, 'rev-parse', 'HEAD', timeout=3)
    if live_head != expected_head:
        raise ValueError('Checkout HEAD changed')
    snap = json.loads(run(HERDR, 'api', 'snapshot', timeout=5))['result']['snapshot']
    agent = next((a for a in snap['agents'] if a['pane_id'] == target_pane), None)
    if not agent or agent.get('agent_status') not in ('idle', 'done'):
        raise ValueError('Target agent unavailable or busy')
    identity = (agent.get('agent_session') or {}).get('value') or agent.get('terminal_id')
    if expected_identity and identity != expected_identity:
        raise ValueError('Target agent identity changed')
    agent_cwd = agent.get('foreground_cwd') or agent.get('cwd') or ''
    if trees is not None:
        resolved = checkout(agent_cwd, trees)
    else:
        resolved = os.path.realpath(agent_cwd) if agent_cwd else ''
    real_path = os.path.realpath(path)
    if resolved and resolved != real_path and not resolved.startswith(real_path + os.sep):
        raise ValueError('Target agent checkout mismatch')
    run(HERDR, 'agent', 'prompt', target_pane, feedback, timeout=10)


def _find_pane_for_path(path, data=None):
    real = os.path.realpath(path)
    if data:
        matches = [p for p in data.get('panes', []) if p.get('kind') and os.path.realpath(p.get('path') or '/') == real]
        if len(matches) == 1:
            return matches[0]
    try:
        snap = json.loads(run(HERDR, 'api', 'snapshot', timeout=3))['result']['snapshot']
        matches = []
        for a in snap.get('agents', []):
            cwd = a.get('foreground_cwd') or a.get('cwd') or ''
            if cwd and (os.path.realpath(cwd) == real or os.path.realpath(cwd).startswith(real + os.sep)):
                matches.append({
                    'pane': a['pane_id'],
                    'name': a.get('name') or a.get('agent') or a['pane_id'],
                    'identity': (a.get('agent_session') or {}).get('value') or a.get('terminal_id') or '',
                })
        return matches[0] if len(matches) == 1 else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return None


def _prompt_note(win, initial=''):
    curses.echo()
    curses.curs_set(1)
    height, width = win.getmaxyx()
    win.addnstr(height - 2, 0, ' ' * max(0, width - 1), max(0, width - 1))
    win.addnstr(height - 2, 0, 'Note: ', max(0, width - 1), curses.A_BOLD)
    win.refresh()
    try:
        raw = win.getstr(height - 2, 6, max(1, width - 8))
        return raw.decode('utf-8', errors='replace').strip()
    except curses.error:
        return initial
    finally:
        curses.noecho()
        curses.curs_set(0)


def review_diff(win, path, data=None, configured_default=''):
    if not path or not Path(path).is_dir():
        return 'Select a local checkout first'
    scope_idx = 0
    scope = SCOPES[scope_idx]
    hunks = load_hunks(path, scope, configured_default)
    notes = {}
    pos = 0
    message = ''
    try:
        expected_head = run('git', '-C', path, 'rev-parse', 'HEAD', timeout=3)
    except (OSError, subprocess.SubprocessError):
        expected_head = ''
    while True:
        height, width = win.getmaxyx()
        win.erase()

        def draw(y, text, attr=0):
            if 0 <= y < height:
                try:
                    win.addnstr(y, 0, ''.join(c if c.isprintable() else ' ' for c in text),
                                max(0, width - 1), attr)
                except curses.error:
                    pass

        annotated = sum(1 for h in hunks if notes.get(h.id))
        draw(0, f'LOCAL DIFF REVIEW · {Path(path).name} · scope: {scope} · {len(hunks)} hunks · {annotated} notes', curses.A_BOLD)
        if not hunks:
            draw(2, f'No changes in scope "{scope}". Press s to switch scope.')
        else:
            pos = max(0, min(pos, len(hunks) - 1))
            h = hunks[pos]
            draw(1, f'[{pos + 1}/{len(hunks)}] {h.file}  {h.header}', curses.A_REVERSE)
            max_lines = max(1, height - 6)
            for idx, ln in enumerate(h.lines[:max_lines]):
                draw(2 + idx, ln)
            if notes.get(h.id):
                draw(height - 4, f'Note: {notes[h.id]}', curses.A_BOLD)
        if message:
            draw(height - 3, message)
        draw(height - 2, 'n/p or ↑↓ hunk  s scope  m/Enter note  c clear note  S send feedback  q back')
        try:
            key = win.get_wch()
        except curses.error:
            continue
        message = ''
        if key in ('q', 'Q', '\x1b'):
            return ''
        if key in ('s', 'S') and key == 's':
            scope_idx = (scope_idx + 1) % len(SCOPES)
            scope = SCOPES[scope_idx]
            hunks = load_hunks(path, scope, configured_default)
            pos = 0
        elif hunks and key in (curses.KEY_DOWN, 'n'):
            pos = min(len(hunks) - 1, pos + 1)
        elif hunks and key in (curses.KEY_UP, 'p'):
            pos = max(0, pos - 1)
        elif hunks and key in ('m', '\n'):
            note = _prompt_note(win, notes.get(hunks[pos].id, ''))
            if note:
                notes[hunks[pos].id] = note
                message = 'Note saved'
        elif hunks and key == 'c':
            notes.pop(hunks[pos].id, None)
            message = 'Note cleared'
        elif key == 'S':
            feedback = format_feedback(path, scope, hunks, notes)
            if not feedback:
                message = 'Add at least one note (m/Enter) first'
                continue
            target = _find_pane_for_path(path, data)
            if not target:
                message = 'Requires exactly one associated agent pane in this checkout'
                continue
            if confirm(win, f"Send {annotated} note(s) to {target['name']} ({target['pane']})?\n{feedback}"):
                try:
                    verify_and_send(path, expected_head, target['pane'], target['identity'],
                                    feedback, data.get('trees') if data else None)
                    return 'Feedback sent to agent'
                except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
                    message = f'Send blocked: {exc}'
            else:
                message = 'Cancelled'


if __name__ == '__main__':
    target_path = sys.argv[1] if len(sys.argv) > 1 else os.getenv('HERDR_ACTIVE_PANE_CWD') or os.getcwd()
    try:
        root = run('git', '-C', target_path, 'rev-parse', '--show-toplevel', timeout=3)
    except (OSError, subprocess.SubprocessError):
        root = target_path
    curses.wrapper(lambda win: review_diff(win, root))
