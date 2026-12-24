from dataclasses import replace
from pathlib import Path
import json
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_phone as phone


TEXT = 'Apply these changes?\n❯ 1. Yes\n  2. Yes, always\n  3. No'
TARGET = phone.Target(True, 't5', '3', 'Example')


class PhoneTests(unittest.TestCase):
    def test_selection(self):
        self.assertEqual(phone.selected_once(TEXT, 'permission'), '❯ 1. Yes')
        self.assertEqual(phone.selected_once(TEXT, None), '❯ 1. Yes')
        self.assertEqual(phone.selected_once('Allow command?\n› Allow once\nDeny', 'permission'),
                         '› Allow once')
        for kind in ('auth', 'question', 'unknown'):
            self.assertFalse(phone.selected_once(TEXT, kind))
        for choice in ('Always allow', 'Yes, always', 'No', 'Yes, for this session',
                       'Yes\n    and remember', 'Yes\n❯ 2. No'):
            self.assertFalse(phone.selected_once(TEXT.replace('1. Yes', choice), 'permission'))
        self.assertFalse(phone.selected_once('Apply changes?\nYes\nNo', None))
        self.assertFalse(phone.selected_once('Proceed?\n› Yes\nNo', None))
        self.assertFalse(phone.selected_once('Apply edits?\n› Yes', None))

    @patch('ops_phone.run')
    @patch('ops_phone.review')
    def test_one_enter_only_after_recheck(self, review, run):
        request = phone.Review(TARGET, ('permission', 1), TEXT, '❯ 1. Yes', time.monotonic())
        for change in (dict(text='new request'), dict(choice=''), dict(stamp=('permission', 2))):
            review.return_value = replace(request, **change)
            with self.assertRaises(ValueError):
                phone.accept(request)
        with self.assertRaises(ValueError):
            phone.accept(replace(request, opened=request.opened - 61))
        run.assert_not_called()
        review.return_value = request
        phone.accept(request)
        run.assert_called_once_with('hc', 'keys', 't5', 'enter', timeout=3)

    @patch('ops_phone.run')
    def test_turn_change_or_partial_capture(self, run):
        meta = dict(address='t5', state='live', status={'state':'blocked','kind':'permission'},
                    created_ms=1, identity='fixture', turn=3, status_ms=42)
        for responses in ([dict(meta, turn=4)], [dict(meta, status={'state':'working'})],
                          [meta, dict(complete=False, how='screen', text=TEXT)],
                          [meta, dict(complete=True, how='screen', text=TEXT), dict(meta, status_ms=43)]):
            run.side_effect = [json.dumps(r) for r in responses]
            with self.assertRaises(ValueError):
                phone.review(TARGET)

    @patch('ops_phone.snapshot')
    @patch('ops_phone.run')
    def test_list_and_lane(self, run, snapshot):
        blocked = dict(address='t5', status='blocked', turn=3, where='Example')
        run.return_value = json.dumps(dict(terminals=[blocked, dict(blocked, agent=phone.NAME),
                                                       dict(blocked, status='working')]))
        agent = dict(pane_id='w1:p1', terminal_id='term', agent_status='blocked')
        snapshot.return_value = [agent]
        targets, errors = phone.list_targets()
        self.assertEqual(errors, [])
        self.assertEqual(len(targets), 2)
        self.assertEqual(targets[0], TARGET)
        run.return_value = TEXT
        request = phone.review(targets[1])
        snapshot.return_value = [dict(agent, terminal_id='other')]
        with self.assertRaises(ValueError):
            phone.accept(request)
        snapshot.return_value = [agent]
        phone.accept(request)
        run.assert_called_with(phone.HERDR, 'agent', 'send-keys', 'w1:p1', 'enter', timeout=3)

    def test_small_screen(self):
        self.assertTrue(all(len(line) <= 31 for line in phone.wrap(TEXT * 10, 31)))
