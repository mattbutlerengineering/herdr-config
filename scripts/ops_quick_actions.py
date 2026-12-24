"""Fuzzy quick-action launcher (delegates to herdr-plus when installed)."""
import curses
import os
import subprocess
import sys

import ops_config
from ops_data import HERDR, run


def builtin_actions():
    return [
        {'title': 'Ops Dashboard', 'command': 'popup-ops.sh'},
        {'title': 'CI Precheck', 'command': 'popup-precheck.sh'},
        {'title': 'Local Diff Review', 'command': 'popup-diff-review.sh'},
        {'title': 'Catch-Up Briefing', 'command': 'popup-briefing.sh'},
        {'title': 'Transcript Search (memex)', 'command': 'popup-memex.sh'},
        {'title': 'abtop Telemetry', 'command': 'popup-abtop.sh'},
        {'title': 'lazygit', 'command': 'popup-lazygit.sh'},
        {'title': 'Git status -sb', 'command': 'git status -sb'},
    ]


def all_actions(cfg=None):
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    items = list(cfg.get('quick_actions') or [])
    existing = {a['title'].lower() for a in items}
    for act in builtin_actions():
        if act['title'].lower() not in existing:
            items.append(act)
    return items


def filter_actions(items, query):
    q = (query or '').strip().casefold()
    if not q:
        return items
    tokens = q.split()
    return [a for a in items if all(t in (a['title'] + ' ' + a['command']).casefold() for t in tokens)]


def has_herdr_plus():
    try:
        out = run(HERDR, 'plugin', 'list', timeout=3)
        return 'cloudmanic.herdr-plus' in out
    except (OSError, subprocess.SubprocessError):
        return False


def picker(win):
    cfg = ops_config.load_safe()[0]
    items = all_actions(cfg)
    query = ''
    pos = 0
    cwd = os.getenv('HERDR_ACTIVE_PANE_CWD') or os.getcwd()
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    while True:
        matches = filter_actions(items, query)
        pos = max(0, min(pos, max(0, len(matches) - 1)))
        height, width = win.getmaxyx()
        win.erase()
        win.addnstr(0, 0, f'QUICK ACTIONS  /{query}▏', max(0, width - 1), curses.A_BOLD)
        cap = max(1, height - 4)
        start = max(0, min(pos - cap // 2, max(0, len(matches) - cap)))
        for idx, act in enumerate(matches[start:start + cap], start):
            win.addnstr(2 + idx - start, 0, f"{'› ' if idx == pos else '  '}{act['title']:<28} {act['command']}",
                        max(0, width - 1), curses.A_REVERSE if idx == pos else 0)
        win.addnstr(height - 1, 0, 'Type to filter  ↑↓ choose  Enter run  Esc close', max(0, width - 1))
        try:
            key = win.get_wch()
        except curses.error:
            continue
        if key == '\x1b':
            return
        if key == curses.KEY_UP and matches:
            pos = max(0, pos - 1)
        elif key == curses.KEY_DOWN and matches:
            pos = min(len(matches) - 1, pos + 1)
        elif key in (curses.KEY_BACKSPACE, '\x7f', '\b'):
            query = query[:-1]
            pos = 0
        elif key in ('\n', '\r', curses.KEY_ENTER) and matches:
            cmd = matches[pos]['command']
            script_candidate = os.path.join(scripts_dir, cmd)
            curses.endwin()
            if cmd.endswith('.sh') and os.path.isfile(script_candidate):
                subprocess.call(['bash', script_candidate], cwd=cwd)
            else:
                subprocess.call(['bash', '-lc', cmd], cwd=cwd)
                input('Press Enter to return')
            return
        elif isinstance(key, str) and key.isprintable():
            query += key
            pos = 0


if __name__ == '__main__':
    if '--delegate' in sys.argv and has_herdr_plus():
        subprocess.run([HERDR, 'plugin', 'action', 'invoke', 'quick-actions', '--plugin', 'cloudmanic.herdr-plus'])
        raise SystemExit(0)
    curses.wrapper(picker)
