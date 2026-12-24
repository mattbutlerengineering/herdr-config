"""Declarative multi-pane project/worktree layouts (delegates to herdr-plus when installed)."""
import curses
import json
import os
from pathlib import Path
import subprocess
import sys

import ops_config
from ops_data import HERDR, run


def default_layouts():
    return {
        'builder-reviewer': {
            'description': 'Primary agent pane with companion right shell/review split',
            'panes': [{'direction': 'right', 'command': '', 'ratio': 0.4}],
        },
        'builder-test-logs': {
            'description': 'Primary agent pane with bottom test runner split',
            'panes': [{'direction': 'down', 'command': '', 'ratio': 0.3}],
        },
    }


def list_layouts(cfg=None):
    cfg = cfg if cfg is not None else ops_config.load_safe()[0]
    merged = default_layouts()
    merged.update(cfg.get('layouts') or {})
    return merged


def apply_layout(spec, root, source_pane=''):
    pane_id = source_pane or os.getenv('HERDR_PANE_ID', '')
    if not pane_id:
        snap = json.loads(run(HERDR, 'api', 'snapshot', timeout=3))['result']['snapshot']
        pane_id = snap.get('focused_pane_id') or ''
    if not pane_id:
        raise ValueError('No active Herdr pane to split')
    created = []
    for p in spec.get('panes', []):
        direction = p.get('direction', 'right')
        out = run(HERDR, 'pane', 'split', '--pane', pane_id, '--direction', direction, '--cwd', root, timeout=5)
        new_id = json.loads(out)['result']['pane']['pane_id']
        created.append(new_id)
        cmd = p.get('command', '')
        if cmd:
            run(HERDR, 'pane', 'run', new_id, cmd, timeout=5)
    return created


def has_herdr_plus():
    try:
        out = run(HERDR, 'plugin', 'list', timeout=3)
        return 'cloudmanic.herdr-plus' in out
    except (OSError, subprocess.SubprocessError):
        return False


def picker(win):
    cfg = ops_config.load_safe()[0]
    layouts = list(list_layouts(cfg).items())
    cwd = os.getenv('HERDR_ACTIVE_PANE_CWD') or os.getcwd()
    try:
        root = run('git', '-C', cwd, 'rev-parse', '--show-toplevel', timeout=3)
    except (OSError, subprocess.SubprocessError):
        root = cwd
    pos = 0
    message = ''
    while True:
        height, width = win.getmaxyx()
        win.erase()
        win.addnstr(0, 0, f'PROJECT LAYOUTS · {Path(root).name}', max(0, width - 1), curses.A_BOLD)
        for idx, (name, spec) in enumerate(layouts):
            desc = spec.get('description', '')
            win.addnstr(2 + idx, 0, f"{'› ' if idx == pos else '  '}{name:<22} {desc}",
                        max(0, width - 1), curses.A_REVERSE if idx == pos else 0)
        win.addnstr(height - 3, 0, message, max(0, width - 1))
        win.addnstr(height - 2, 0, '↑↓ choose  Enter apply layout  q close', max(0, width - 1))
        try:
            key = win.get_wch()
        except curses.error:
            continue
        if key in ('q', 'Q', '\x1b'):
            return
        if key in (curses.KEY_UP, curses.KEY_DOWN) and layouts:
            pos = (pos + (1 if key == curses.KEY_DOWN else -1)) % len(layouts)
        elif key in ('\n', '\r', curses.KEY_ENTER) and layouts:
            _, spec = layouts[pos]
            try:
                apply_layout(spec, root)
                return
            except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
                message = f'Failed: {exc}'


if __name__ == '__main__':
    if '--delegate' in sys.argv and has_herdr_plus():
        subprocess.run([HERDR, 'plugin', 'action', 'invoke', 'projects', '--plugin', 'cloudmanic.herdr-plus'])
        raise SystemExit(0)
    curses.wrapper(picker)
