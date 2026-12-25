"""Race work selection. Pure functions over issue records."""
import re

BLOCKING_LABELS = frozenset((
    'tracking', 'deferred', 'ready-for-human', 'needs-review',
    'in-progress', 'has-pr', 'agent-failed', 'agent-skip',
))
DEPENDS_RE = re.compile(r'(?:depends on|blocked by):?\s*((?:#\d+[\s,and]*)+)', re.IGNORECASE)
CHAIN_RE = re.compile(r'^(.*?)\[(\d+)/(\d+)\]')


def _dependencies(issue):
    return {int(n) for group in DEPENDS_RE.findall(issue.get('body') or '')
            for n in re.findall(r'\d+', group)}


def _chain(issue):
    match = CHAIN_RE.match(issue.get('title') or '')
    return (match.group(1), int(match.group(2))) if match else None


def _waits_on_chain(issue, issues):
    mine = _chain(issue)
    if not mine:
        return False
    others = (_chain(other) for other in issues if other['number'] != issue['number'])
    return any(other and other[0] == mine[0] and other[1] < mine[1] for other in others)


def is_claimable(issue, issues, open_numbers):
    labels = set(issue['labels'])
    return ('ready' in labels and not labels & BLOCKING_LABELS
            and issue.get('trusted', True)
            and not _dependencies(issue) & set(open_numbers)
            and not _waits_on_chain(issue, issues))


def allowed(issue, provider, busy, zones, rules):
    labels = set(issue['labels'])
    for label, providers in (rules.get('restricted_labels') or {}).items():
        if label in labels and provider not in providers:
            return False
    exclusive = set(rules.get('exclusive_labels') or ())
    if any(labels & exclusive & set(other['labels']) for other in busy):
        return False
    zone = zones.get(issue['number'])
    return not zone or all(zones.get(other['number']) != zone for other in busy)


def select(issues, *, provider, open_numbers, taken, busy, zones, rules):
    """Highest-priority, oldest issue this provider may start now, or None."""
    priority = rules.get('priority') or []
    first = rules.get('first') or []

    def rank(issue):
        ranks = [i for i, label in enumerate(priority) if label in issue['labels']]
        listed = first.index(issue['number']) if issue['number'] in first else len(first)
        return (listed, min(ranks, default=len(priority)), issue['number'])

    only = rules.get('only')
    for issue in sorted(issues, key=rank):
        if only is not None and issue['number'] not in only:
            continue
        if (issue['number'] not in taken and is_claimable(issue, issues, open_numbers)
                and allowed(issue, provider, busy, zones, rules)):
            return issue
    return None
