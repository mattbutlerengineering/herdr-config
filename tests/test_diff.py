"""Offline tests for local hunk diff review and guarded agent feedback."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_diff as diff

SAMPLE = """diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,3 +1,4 @@ def main():
 line1
+line2
 line3
 line4
@@ -20,2 +21,2 @@ def helper():
-old
+new
"""


class DiffTests(unittest.TestCase):
    def test_parse_hunks(self):
        hunks = diff.parse_diff(SAMPLE)
        self.assertEqual(len(hunks), 2)
        self.assertEqual(hunks[0].file, 'src/app.py')
        self.assertEqual(hunks[0].new_start, 1)
        self.assertEqual(hunks[1].new_start, 21)
        self.assertIn('+new', hunks[1].lines)

    @patch('ops_diff.run', return_value='deadbeef')
    def test_format_feedback(self, _run):
        hunks = diff.parse_diff(SAMPLE)
        notes = {hunks[1].id: 'Add a null check'}
        msg = diff.format_feedback('/tmp/repo', 'working', hunks, notes)
        self.assertIn('src/app.py:21', msg)
        self.assertIn('Add a null check', msg)
        self.assertIn('deadbeef', msg)
        self.assertEqual(diff.format_feedback('/tmp/repo', 'working', hunks, {}), '')

    @patch('ops_diff.run')
    def test_verify_and_send_guards(self, run):
        real = str(Path('/tmp/repo').resolve())
        snap_ok = json.dumps({'result': {'snapshot': {'agents': [
            {'pane_id': 'p1', 'agent_status': 'idle', 'agent_session': {'value': 'id1'}, 'cwd': real}
        ]}}})
        # HEAD mismatch
        run.side_effect = ['different']
        with self.assertRaises(ValueError):
            diff.verify_and_send(real, 'abc', 'p1', 'id1', 'fix it')
        # Identity mismatch
        run.side_effect = ['abc', json.dumps({'result': {'snapshot': {'agents': [
            {'pane_id': 'p1', 'agent_status': 'idle', 'agent_session': {'value': 'other'}, 'cwd': real}
        ]}}})]
        with self.assertRaises(ValueError):
            diff.verify_and_send(real, 'abc', 'p1', 'id1', 'fix it')
        # Busy agent
        run.side_effect = ['abc', json.dumps({'result': {'snapshot': {'agents': [
            {'pane_id': 'p1', 'agent_status': 'working', 'agent_session': {'value': 'id1'}, 'cwd': real}
        ]}}})]
        with self.assertRaises(ValueError):
            diff.verify_and_send(real, 'abc', 'p1', 'id1', 'fix it')
        # Success
        run.side_effect = ['abc', snap_ok, '']
        diff.verify_and_send(real, 'abc', 'p1', 'id1', 'fix it')
        self.assertEqual(run.call_args.args[1:5], ('agent', 'prompt', 'p1', 'fix it'))


if __name__ == '__main__':
    unittest.main()
