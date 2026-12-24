"""Phone-sized, foreground-only review of one pending agent request."""
import base64
import curses
from dataclasses import dataclass
import json
import os
import re
import subprocess
import sys
import textwrap
import time

import ops_config
from ops_data import HERDR, run

HC = 'hc'
_CFG = ops_config.load_safe()[0]
NAME = _CFG.get('approvals_name', 'herdr-approvals')
TITLE = _CFG.get('approvals_title', 'Herdr Approvals')
ERRORS = (OSError, subprocess.SubprocessError, LookupError, TypeError, ValueError)
POSITIVE = re.compile(
    r'^[ \t]*[❯›▶➜→>]\s*(?:1[.)]\s*)?'
    r'(?:yes(?:,? (?:allow once|proceed|apply|accept|just this once|for this request))?|'
    r'allow once|accept(?: changes| edits| once)?|apply(?: changes| edits)?|approve once)'
    r'[.!]?\s*(?:\(y\))?\s*$', re.I)
NEGATIVE = re.compile(r'^\s*(?:\d[.)]\s*)?(?:no|reject|deny|cancel|decline)\b', re.I)
QUESTION = re.compile(r'\b(?:allow|approve|accept|apply|edit|make changes|modify|proceed|permission)\b', re.I)


@dataclass(frozen=True)
class Target:
    core: bool
    address: str
    identity: str
    name: str

    @property
    def source(self):
        return 'Core' if self.core else 'Lane'


@dataclass(frozen=True)
class Review:
    target: Target
    stamp: tuple
    text: str
    choice: str
    opened: float


def snapshot():
    return json.loads(run(HERDR, 'api', 'snapshot', timeout=2))['result']['snapshot']['agents']


def list_targets():
    targets, errors = [], []
    try:
        terminals = json.loads(run(HC, 'ls', '--json', timeout=2))['terminals']
        for t in terminals:
            address = t['address']
            if (t.get('status') == 'blocked' and address != os.getenv('HC_TERMINAL_ID')
                    and t.get('agent') != NAME and re.fullmatch(r't[a-z0-9]+', address)):
                label = t.get('where') or t.get('agent') or address
                targets.append(Target(True, address, str(t.get('turn')), label))
    except ERRORS:
        errors.append('Core')
    try:
        for a in snapshot():
            if a['agent_status'] == 'blocked' and a.get('terminal_id'):
                targets.append(Target(False, a['pane_id'], a['terminal_id'], a.get('name') or a['pane_id']))
    except ERRORS:
        errors.append('Lanes')
    return targets, errors


def stamp(target):
    if target.core:
        t = json.loads(run(HC, 'get', target.address, '--json', timeout=2))
        status = t.get('status') or {}
        if (t.get('state') != 'live' or status.get('state') != 'blocked'
                or str(t['turn']) != target.identity or status.get('app') == NAME
                or t['address'] != target.address):
            raise ValueError('Request closed')
        return status.get('kind'), t['created_ms'], t['identity'], t['turn'], t['status_ms']
    a = next((a for a in snapshot() if a['pane_id'] == target.address), None)
    if not a or a['agent_status'] != 'blocked' or a.get('terminal_id') != target.identity:
        raise ValueError('Lane changed')
    return None, a['terminal_id'], a.get('agent_session'), a.get('state_change_seq'), a.get('revision')


def selected_once(text, kind):
    if kind not in (None, '', 'permission'):
        return ''
    lines = [s.rstrip() for s in text.splitlines() if s.strip()][-18:]
    choices = [i for i, line in enumerate(lines) if POSITIVE.fullmatch(line)]
    markers = [s for s in lines if re.match(r'^\s*[❯›▶➜→>]', s)]
    if len(choices) != 1 or len(markers) != 1:
        return ''
    i = choices[0]
    if not any(NEGATIVE.match(s) for s in lines[i+1:]):
        return ''
    if i + 1 < len(lines) and re.search(r'^(?:always|for (?:this|all)|and |do not ask|don.t ask)',
                                        lines[i+1].strip(), re.I):
        return ''
    if not QUESTION.search(' '.join(lines[:i])):
        return ''
    # Never infer approval from a bare Yes on an untyped question.
    if not kind and not re.search(r'\b(?:changes?|edits?|modify|patch|write|permission|allow once)\b',
                                  ' '.join(lines)):
        return ''
    return lines[i].strip()


def review(target):
    before = stamp(target)
    if target.core:
        result = json.loads(run(HC, 'read', target.address, '--json', timeout=3))
        if not result.get('complete') or result.get('how') != 'screen':
            raise ValueError('Incomplete screen')
        text = result['text']
    else:
        text = run(HERDR, 'pane', 'read', target.address, '--source', 'visible', '--format', 'text', timeout=3)
    if before != stamp(target):
        raise ValueError('Request changed')
    return Review(target, before, text, selected_once(text, before[0]), time.monotonic())


def accept(request):
    if not request.choice or time.monotonic() - request.opened >= 60:
        raise ValueError('Review expired')
    target = request.target
    latest = review(target)
    if (latest.stamp != request.stamp or latest.text != request.text
            or latest.choice != request.choice or latest.opened - request.opened >= 60):
        raise ValueError('Request changed')
    if target.core:
        run(HC, 'keys', target.address, 'enter', timeout=3)
    else:
        run(HERDR, 'agent', 'send-keys', target.address, 'enter', timeout=3)


def announce(count, errors):
    state = 'blocked' if count else ('error' if errors else 'idle')
    title = f'{TITLE} · {count} waiting' if count else TITLE
    encoded = base64.b64encode(title.encode()).decode()
    sys.stdout.write(f'\033]7501;state={state}:app={NAME}:title={encoded}\033\\')
    sys.stdout.flush()


def wrap(text, width):
    lines = []
    for line in text.splitlines():
        safe = ''.join(c if c.isprintable() else ' ' for c in line.rstrip())
        lines.extend(textwrap.wrap(safe, max(1, width), replace_whitespace=False) or [''])
    return lines


def phone(win):
    curses.curs_set(0)
    win.timeout(500)
    targets, errors, current = [], [], None
    selected = scroll = 0
    message = ''
    poll = 0
    last = None
    while True:
        now = time.monotonic()
        if current and now - current.opened >= 60:
            current, poll, message = None, 0, 'Review expired · reopen'
        if not current and now >= poll:
            old = targets[selected] if targets else None
            targets, errors = list_targets()
            selected = targets.index(old) if old in targets else 0
            if last != (len(targets), errors):
                last = len(targets), errors
                announce(*last)
            poll = now + 4
        height, width = win.getmaxyx()
        win.erase()

        def draw(y, text, style=0):
            if 0 <= y < height:
                try:
                    win.addnstr(y, 0, ''.join(c if c.isprintable() else ' ' for c in text),
                                max(0, width - 1), style)
                except curses.error:
                    pass

        size = max(1, height - 5)
        if current:
            target = current.target
            draw(0, f'{target.source} {target.address} · {target.name}', curses.A_BOLD)
            lines = wrap(current.text, width - 1)
            end = max(0, len(lines) - size)
            scroll = min(scroll, end)
            for y, line in enumerate(lines[end-scroll:end-scroll+size], 1):
                draw(y, line)
            remaining = 60 - int(now - current.opened)
            enabled = current.choice and remaining > 0 and not scroll and height >= 10 and width >= 28
            if enabled:
                draw(height-4, current.choice, curses.A_BOLD)
                draw(height-3, f'→ Accept once · {remaining}s', curses.A_REVERSE)
            elif scroll:
                draw(height-3, '↓ Return to choices')
            else:
                draw(height-3, 'Use original terminal to reply')
            draw(height-2, '↑↓ Scroll   ← Back')
            draw(height-1, 'Enter Reload')
        else:
            draw(0, f'{TITLE} · {len(targets)}', curses.A_BOLD)
            capacity = max(1, size // 2)
            start = max(0, selected-capacity+1)
            for i, target in enumerate(targets[start:start+capacity], start):
                y = 1 + (i-start)*2
                draw(y, ('› ' if i == selected else '  ') + target.name,
                     curses.A_REVERSE if i == selected else 0)
                draw(y+1, f'  {target.source} · {target.address}')
            if not targets:
                draw(2, 'No pending requests')
            if errors:
                draw(height-4, ', '.join(errors) + ' offline')
            draw(height-3, message)
            draw(height-2, '↑↓ Choose   Enter Review')
            draw(height-1, 'r Refresh   q Close')
        try:
            key = win.get_wch()
        except curses.error:
            continue
        message = ''
        if current:
            if key in ('q', '\x1b', curses.KEY_LEFT):
                current, poll = None, 0
            elif key in (curses.KEY_UP, curses.KEY_DOWN):
                scroll = min(end, max(0, scroll + (1 if key == curses.KEY_UP else -1)))
            elif key == curses.KEY_RIGHT and enabled:
                try:
                    accept(current)
                    message = 'Enter sent · check agent'
                except ERRORS:
                    message = 'Check original · no retry'
                current, poll = None, 0
                curses.flushinp()
            elif key in ('\n', '\r', curses.KEY_ENTER):
                try:
                    current, scroll = review(current.target), 0
                except ERRORS:
                    current, poll, message = None, 0, 'Request changed or unavailable'
        elif key in ('q', '\x1b'):
            return
        elif key in ('r', 'R'):
            poll = 0
        elif targets and key in (curses.KEY_DOWN, curses.KEY_UP):
            selected = (selected + (1 if key == curses.KEY_DOWN else -1)) % len(targets)
        elif targets and key in ('\n', '\r', curses.KEY_ENTER):
            try:
                current, scroll = review(targets[selected]), 0
                curses.flushinp()
            except ERRORS:
                message, poll = 'Request changed or unavailable', 0


if __name__ == '__main__':
    curses.wrapper(phone)
