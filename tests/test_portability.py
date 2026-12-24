"""Portability & ops-config validation tests (no personal/org refs in tracked files)."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_config

REPO_ROOT = Path(__file__).resolve().parents[1]
# Encoded so this test file itself never trips the scan.
BANNED_B64 = (
    'L1VzZXJzL21idXRsZXI=',       # personal home dir
    'bWF0dGJ1dGxlcmVuZ2luZWVyaW5n', # personal org
    'b3Zlcm5pZ2h0LXdvcmt0cmVlcw==', # private worktree dir
    'bWJlLm9wcw==',               # old plugin id
    'bWJlLW9wcw==',               # old plugin slug
    'bWJlLWFwcHJvdmFscw==',       # old approvals slug
    'TUJFIE9wcw==',               # old ops title
    'TUJFIEFwcHJvdmFscw==',       # old approvals title
)
BANNED = [base64.b64decode(item).decode('utf-8') for item in BANNED_B64]


class PortabilityTests(unittest.TestCase):
    def test_no_hardcoded_personal_refs(self):
        out = subprocess.check_output(['git', 'ls-files'], cwd=REPO_ROOT, text=True)
        files = [f for f in out.splitlines() if f and not f.endswith('.mp3')]
        offenders = []
        for rel in files:
            path = REPO_ROOT / rel
            if not path.is_file():
                continue
            try:
                content = path.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            for token in BANNED:
                if token in content:
                    offenders.append((rel, token))
        self.assertEqual(offenders, [], f'Found hardcoded personal/org refs: {offenders}')

    def test_example_config_valid(self):
        example = REPO_ROOT / 'ops-config.example.json'
        cfg = ops_config.load(example)
        self.assertEqual(cfg['plugin_id'], 'herdr.ops')
        self.assertEqual(len(cfg['repos']), 2)
        self.assertTrue(ops_config.match_github_url('https://github.com/acme/app/pull/12', cfg))
        self.assertFalse(ops_config.match_github_url('https://github.com/other/repo/pull/12', cfg))

    def test_missing_config_returns_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = ops_config.load(Path(td) / 'missing.json')
            self.assertEqual(cfg['repos'], [])
            self.assertEqual(cfg['metadata_source'], 'herdr-ops')

    def test_invalid_config_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / 'ops-config.json'
            for payload in (
                '{not json',
                json.dumps({'unknown_key': 1}),
                json.dumps({'repos': [{'owner': 'a'}]}),
                json.dumps({'repos': [{'owner': 'a', 'name': 'b'}, {'owner': 'a', 'name': 'b'}]}),
                json.dumps({'github_viewer': {'allow_all': 'yes'}}),
            ):
                bad.write_text(payload)
                with self.assertRaises(ValueError):
                    ops_config.load(bad)

    def test_allow_all_github_viewer(self):
        cfg = ops_config.validate({'github_viewer': {'allow_all': True}})
        self.assertTrue(ops_config.match_github_url('https://github.com/anyorg/anyrepo/issues/9', cfg))
        self.assertFalse(ops_config.match_github_url('https://example.com/anyorg/anyrepo/issues/9', cfg))


if __name__ == '__main__':
    unittest.main()
