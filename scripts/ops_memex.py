"""Cross-agent transcript search fallback when nicosuave/memex is not installed."""
import curses
import os
from pathlib import Path
import time

DEFAULT_ROOTS = (
    ('claude', Path.home() / '.claude/projects'),
    ('codex', Path.home() / '.codex/sessions'),
)


def scan_transcripts(query='', roots=None, limit=50):
    """Search local agent transcript files by filename or text snippet (read-only)."""
    roots = roots if roots is not None else DEFAULT_ROOTS
    q = (query or '').strip().casefold()
    results = []
    for agent, root in roots:
        if not root or not Path(root).is_dir():
            continue
        for path in sorted(Path(root).rglob('*.jsonl'), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                stat = path.stat()
            except OSError:
                continue
            snippet = ''
            matched = not q or q in path.name.casefold()
            if q and not matched:
                try:
                    # Cap bytes scanned per file so search stays instantaneous.
                    with path.open('r', encoding='utf-8', errors='ignore') as fh:
                        chunk = fh.read(262_144)
                    idx = chunk.casefold().find(q)
                    if idx >= 0:
                        matched = True
                        snippet = chunk[max(0, idx - 30):idx + 60].replace('\n', ' ')
                except OSError:
                    continue
            if matched:
                results.append({
                    'agent': agent,
                    'path': str(path),
                    'name': path.name,
                    'size': stat.st_size,
                    'mtime': stat.st_mtime,
                    'snippet': snippet,
                })
                if len(results) >= limit:
                    return results
    return results


def viewer(win):
    query = ''
    pos = 0
    results = scan_transcripts('')
    while True:
        height, width = win.getmaxyx()
        win.erase()
        win.addnstr(0, 0, f'TRANSCRIPT SEARCH (fallback · install nicosuave/memex for full desk)  /{query}▏',
                    max(0, width - 1), curses.A_BOLD)
        cap = max(1, height - 4)
        pos = max(0, min(pos, max(0, len(results) - 1)))
        start = max(0, min(pos - cap // 2, max(0, len(results) - cap)))
        for idx, item in enumerate(results[start:start + cap], start):
            when = time.strftime('%Y-%m-%d %H:%M', time.localtime(item['mtime']))
            line = f"{'› ' if idx == pos else '  '}[{item['agent']}] {when}  {item['name']}"
            if item['snippet']:
                line += f"  …{item['snippet']}…"
            win.addnstr(2 + idx - start, 0, line, max(0, width - 1),
                        curses.A_REVERSE if idx == pos else 0)
        if not results:
            win.addnstr(2, 0, 'No matching transcripts found. Install: herdr plugin install nicosuave/memex',
                        max(0, width - 1))
        win.addnstr(height - 1, 0, 'Type to search  ↑↓ move  Esc close', max(0, width - 1))
        try:
            key = win.get_wch()
        except curses.error:
            continue
        if key == '\x1b':
            return
        if key == curses.KEY_UP and results:
            pos = max(0, pos - 1)
        elif key == curses.KEY_DOWN and results:
            pos = min(len(results) - 1, pos + 1)
        elif key in (curses.KEY_BACKSPACE, '\x7f', '\b'):
            query = query[:-1]
            results = scan_transcripts(query)
            pos = 0
        elif isinstance(key, str) and key.isprintable():
            query += key
            results = scan_transcripts(query)
            pos = 0


if __name__ == '__main__':
    curses.wrapper(viewer)
