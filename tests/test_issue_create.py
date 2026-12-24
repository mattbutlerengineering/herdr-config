"""Offline tests for the repo-agnostic GitHub issue creator backend."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_issue_create as ic

CFG = {
    'repos': [
        {'owner': 'acme', 'name': 'app', 'key': 'acme/app', 'alias': 'app', 'local_path': '/tmp/acme-app', 'worktree_patterns': ['*/app-*']},
        {'owner': 'acme', 'name': 'docs', 'key': 'acme/docs', 'alias': 'docs', 'local_path': '/tmp/acme-docs', 'worktree_patterns': []},
    ],
    'github_viewer': {'allow_all': False},
}


class IssueCreateTests(unittest.TestCase):
    def test_default_repo_for_cwd(self):
        self.assertEqual(ic.default_repo_for_cwd('/tmp/acme-app', CFG), 'acme/app')
        self.assertEqual(ic.default_repo_for_cwd('/tmp/acme-docs', CFG), 'acme/docs')
        self.assertEqual(ic.default_repo_for_cwd('/tmp/unknown', CFG), 'acme/app')
        self.assertEqual(ic.default_repo_for_cwd('', {'repos': []}), '')

    def test_validate_issue_request_guards(self):
        repo, title, body, labels = ic.validate_issue_request(
            'ACME/app', '  Add button  ', 'line1\r\nline2', ['enhancement', 'Enhancement', ' ready '], cfg=CFG
        )
        self.assertEqual((repo, title, body, labels), ('acme/app', 'Add button', 'line1\nline2', ['enhancement', 'ready']))

        for args in (
            ('bad-repo', 'Title', '', [], CFG),
            ('other/repo', 'Title', '', [], CFG),
            ('acme/app', '   ', '', [], CFG),
            ('acme/app', 'x' * 257, '', [], CFG),
            ('acme/app', 'line1\nline2', '', [], CFG),
            ('acme/app', 'ok', '', [f'l{i}' for i in range(21)], CFG),
        ):
            with self.assertRaises(ValueError):
                ic.validate_issue_request(*args[:4], cfg=args[4])

    def test_create_issue_builds_gh_command(self):
        captured = {}

        def fake_run(cmd, input_text='', timeout=20):
            captured['cmd'] = cmd
            captured['input'] = input_text
            captured['timeout'] = timeout
            return 'https://github.com/acme/app/issues/99\n'

        res = ic.create_issue('acme/app', 'New UI', 'details here', ['enhancement', 'ready'], cfg=CFG, run_fn=fake_run)
        self.assertTrue(res['ok'])
        self.assertEqual(res['number'], 99)
        self.assertEqual(res['url'], 'https://github.com/acme/app/issues/99')
        self.assertEqual(captured['input'], 'details here')
        self.assertEqual(
            captured['cmd'],
            ['gh', 'issue', 'create', '--repo', 'acme/app', '--title', 'New UI',
             '--body-file', '-', '--label', 'enhancement', '--label', 'ready'],
        )

    def test_fetch_labels_success_and_fallback(self):
        raw = json.dumps([{'name': 'bug', 'description': 'Something broke', 'color': 'd73a4a'}])
        labels = ic.fetch_labels('acme/app', run_fn=lambda _cmd, timeout=8: raw)
        self.assertEqual(labels[0]['name'], 'bug')

        def boom(_cmd, timeout=8):
            raise OSError('offline')

        fallback = ic.fetch_labels('acme/app', run_fn=boom)
        self.assertEqual([l['name'] for l in fallback], ic.DEFAULT_LABELS)

    def test_cli_repos_and_create_json_arg(self):
        buf = io.StringIO()
        with patch.object(ic.ops_config, 'load_safe', return_value=(CFG, '')), patch('sys.stdout', buf):
            rc = ic.main(['--repos-json', '/tmp/acme-docs'])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data['default_repo'], 'acme/docs')
        self.assertEqual(len(data['repos']), 2)

        buf2 = io.StringIO()
        payload = json.dumps({'repo': 'acme/app', 'title': 'From arg', 'body': 'b', 'labels': ['bug']})
        with patch.object(ic, 'create_issue', return_value={'ok': True, 'repo': 'acme/app', 'number': 12, 'url': 'https://github.com/acme/app/issues/12'}), \
             patch.object(ic, '_trigger_refresh'), \
             patch('sys.stdout', buf2):
            rc2 = ic.main(['--create-json-arg', payload])
        self.assertEqual(rc2, 0)
        self.assertEqual(json.loads(buf2.getvalue())['number'], 12)


if __name__ == '__main__':
    unittest.main()
