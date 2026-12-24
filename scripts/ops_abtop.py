"""Optional live telemetry polling from abtop --json (degrades cleanly when absent)."""
import json
import os
import shutil
import subprocess

from ops_data import checkout


def parse_abtop(raw):
    """Parse abtop --json output into normalized session telemetry dicts."""
    if not raw:
        return []
    payload = json.loads(raw) if isinstance(raw, str) else raw
    if isinstance(payload, dict):
        items = payload.get('sessions') or payload.get('agents') or []
    elif isinstance(payload, list):
        items = payload
    else:
        return []
    sessions = []
    for item in items:
        if not isinstance(item, dict):
            continue
        cwd = item.get('cwd') or item.get('workspace') or ''
        ctx = item.get('context_percent')
        if ctx is None:
            ctx = item.get('context_pct')
        try:
            ctx = float(ctx) if ctx is not None else None
        except (TypeError, ValueError):
            ctx = None
        ports_raw = item.get('ports') or item.get('open_ports') or []
        ports = []
        for p in ports_raw:
            if isinstance(p, int):
                ports.append(p)
            elif isinstance(p, dict) and isinstance(p.get('port'), int):
                ports.append(p['port'])
        rate = item.get('token_rate')
        if rate is None:
            rate = item.get('tokens_per_sec')
        sessions.append({
            'cwd': os.path.realpath(cwd) if cwd and os.path.exists(cwd) else cwd,
            'pid': item.get('pid'),
            'agent': item.get('agent') or item.get('name') or '',
            'context_pct': ctx,
            'total_tokens': item.get('total_tokens'),
            'token_rate': rate,
            'rate_limits': item.get('rate_limits'),
            'ports': sorted(set(ports)),
        })
    return sessions


def poll_abtop(timeout=3):
    """Run abtop --json if installed; return list of parsed sessions or [] on failure."""
    binary = shutil.which('abtop')
    if not binary:
        return []
    try:
        out = subprocess.run(
            (binary, '--json'),
            capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL
        )
        if out.returncode != 0 or not out.stdout.strip():
            return []
        return parse_abtop(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def attach_telemetry(panes, trees, sessions, warn_pct=80):
    """Correlate abtop sessions to Herdr panes and flag high context or port collisions."""
    if not sessions:
        return {'port_collisions': {}}
    by_path = {}
    port_owners = {}
    for sess in sessions:
        path = checkout(sess.get('cwd'), trees) or sess.get('cwd', '')
        if path:
            existing = by_path.get(path)
            if not existing or (sess.get('context_pct') or 0) >= (existing.get('context_pct') or 0):
                by_path[path] = sess
        for port in sess.get('ports', []):
            port_owners.setdefault(port, set()).add(path or str(sess.get('pid') or ''))
    port_collisions = {str(port): sorted(owners) for port, owners in port_owners.items() if len(owners) > 1}
    for pane in panes:
        sess = by_path.get(pane.get('path', ''))
        if not sess:
            continue
        ctx = sess.get('context_pct')
        pane['ctx_pct'] = ctx
        pane['total_tokens'] = sess.get('total_tokens')
        pane['token_rate'] = sess.get('token_rate')
        pane['ports'] = sess.get('ports', [])
        pane['rate_limits'] = sess.get('rate_limits')
        pane['high_context'] = ctx is not None and ctx >= warn_pct
    return {'port_collisions': port_collisions}
