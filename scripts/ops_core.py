"""Optional herdr-core (hc) terminal backend for dual v1/v2 Ops supervision."""
import json
import os
import subprocess

from ops_data import checkout

HC = os.getenv('HERDR_CORE_BIN_PATH') or 'hc'


def list_terminals(timeout=2, run_fn=None):
    """Query `hc ls --json` and return live terminal dicts; degrade cleanly when absent."""
    cmd = (os.getenv('HERDR_CORE_BIN_PATH') or HC, 'ls', '--json')
    try:
        if run_fn is not None:
            raw = run_fn(*cmd, timeout=timeout)
        else:
            raw = subprocess.run(
                cmd, capture_output=True, text=True, check=True,
                timeout=timeout, stdin=subprocess.DEVNULL
            ).stdout.strip()
        if not raw:
            return [], True
        payload = json.loads(raw)
        if isinstance(payload, dict):
            terms = payload.get('terminals', [])
        elif isinstance(payload, list):
            terms = payload
        else:
            return [], False
        return [t for t in terms if isinstance(t, dict)], True
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return [], False


def normalize_terminals(terminals, trees):
    """Map `hc` terminal records into the snapshot pane dict schema."""
    rows = []
    for term in terminals:
        address = term.get('address')
        if not address or not isinstance(address, str):
            continue
        lifecycle = term.get('state')
        if lifecycle and lifecycle != 'live':
            continue
        raw_status = term.get('status')
        if isinstance(raw_status, dict):
            state = str(raw_status.get('state') or '')
            app = str(raw_status.get('app') or '')
        else:
            state = str(raw_status or '')
            app = ''
        machine = str(term.get('machine') or '')
        if not machine and '/' in address:
            machine = address.split('/', 1)[0]
        machine = machine or 'local'
        cwd = term.get('cwd') or ''
        path = checkout(cwd, trees) if cwd and trees else ''
        kind = str(term.get('agent') or app or '')
        name = str(term.get('name') or term.get('where') or kind or address)
        ident = str(term.get('identity') or address)
        if not ident.startswith('hc:'):
            ident = f'hc:{machine}:{ident}'
        rows.append(dict(
            path=path,
            pane=address,
            ws=f'hc:{machine}',
            identity=ident,
            revision=term.get('turn', 0),
            scroll=None,
            name=name,
            kind=kind,
            state=state,
            focused=False,
            runtime='hc',
            machine=machine,
        ))
    return rows


def merge_panes(v1_panes, hc_panes, trees):
    """Append non-duplicate hc panes and mark matching worktrees active."""
    merged = list(v1_panes)
    seen = {p.get('identity') for p in merged if p.get('identity')}
    for pane in hc_panes:
        ident = pane.get('identity')
        if ident and ident in seen:
            continue
        if ident:
            seen.add(ident)
        merged.append(pane)
        path = pane.get('path')
        if path and path in trees:
            trees[path]['active'] = True
    return merged
