"""Offline tests for race work selection."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_race_queue as queue


def issue(number, title='t', labels=('ready',), body=''):
    return {'number': number, 'title': title, 'labels': list(labels), 'body': body}


def pick(issues, provider='agy', open_numbers=None, taken=(), busy=(), zones=None, rules=None):
    numbers = {i['number'] for i in issues} if open_numbers is None else set(open_numbers)
    chosen = queue.select(issues, provider=provider, open_numbers=numbers, taken=set(taken),
                          busy=list(busy), zones=zones or {}, rules=rules or {})
    return chosen['number'] if chosen else None


class SelectTests(unittest.TestCase):
    def test_oldest_first(self):
        self.assertEqual(pick([issue(9), issue(3)]), 3)

    def test_priority_labels_beat_age(self):
        rules = {'priority': ['security', 'bug']}
        self.assertEqual(pick([issue(1), issue(5, labels=('ready', 'bug'))], rules=rules), 5)

    def test_listed_issues_go_first_in_order(self):
        rules = {'first': [9, 5], 'priority': ['bug']}
        issues = [issue(1, labels=('ready', 'bug')), issue(5), issue(9)]
        self.assertEqual(pick(issues, rules=rules), 9)
        self.assertEqual(pick(issues, rules=rules, taken={9}), 5)

    def test_only_list_restricts_selection(self):
        rules = {'only': [5]}
        self.assertEqual(pick([issue(1), issue(5)], rules=rules), 5)
        self.assertIsNone(pick([issue(1), issue(5)], rules=rules, taken={5}))

    def test_skips_blocking_labels(self):
        for label in ('tracking', 'deferred', 'ready-for-human', 'needs-review',
                      'in-progress', 'has-pr', 'agent-failed'):
            self.assertIsNone(pick([issue(1, labels=('ready', label))]), label)

    def test_requires_ready(self):
        self.assertIsNone(pick([issue(1, labels=('feature',))]))

    def test_open_dependency_blocks(self):
        blocked = issue(2, body='Depends on: #7')
        self.assertIsNone(pick([blocked], open_numbers={2, 7}))
        self.assertEqual(pick([blocked], open_numbers={2}), 2)

    def test_chain_runs_in_order(self):
        first = issue(10, title='[Feature] Desk [1/8]: a', labels=('feature', 'has-pr'))
        second = issue(11, title='[Feature] Desk [2/8]: b')
        self.assertIsNone(pick([first, second]))
        self.assertEqual(pick([second]), 11)

    def test_taken_issue_is_skipped(self):
        self.assertEqual(pick([issue(1), issue(2)], taken={1}), 2)

    def test_one_exclusive_label_at_a_time(self):
        rules = {'exclusive_labels': ['area:database']}
        db = issue(2, labels=('ready', 'area:database'))
        busy = [issue(1, labels=('area:database',))]
        self.assertIsNone(pick([db], busy=busy, rules=rules))

    def test_sensitive_labels_go_to_listed_providers_only(self):
        rules = {'restricted_labels': {'security': ['claude']}}
        secure = issue(1, labels=('ready', 'security'))
        self.assertIsNone(pick([secure], provider='agy', rules=rules))
        self.assertEqual(pick([secure], provider='claude', rules=rules), 1)

    def test_untrusted_author_is_skipped(self):
        self.assertIsNone(pick([{**issue(1), 'trusted': False}]))

    def test_zone_overlap_blocks(self):
        busy = [issue(1)]
        self.assertIsNone(pick([issue(2)], busy=busy, zones={1: 'apps/a', 2: 'apps/a'}))
        self.assertEqual(pick([issue(2)], busy=busy, zones={1: 'apps/a', 2: 'apps/b'}), 2)


if __name__ == '__main__':
    unittest.main()
