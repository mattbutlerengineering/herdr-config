"""Offline validation for Herdr.app GPUI mods, AGENTS.local.md, and install.sh --app/--core."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]


class AppModsAndPackagingTests(unittest.TestCase):
    def test_mods_structure_and_zero_network_render(self):
        mods_root = REPO_ROOT / 'app' / 'mods'
        mod_dirs = sorted(p for p in mods_root.iterdir() if p.is_dir())
        self.assertGreaterEqual(len(mod_dirs), 5)
        for mod_dir in mod_dirs:
            self.assertTrue((mod_dir / 'main.js').is_file(), f'Missing main.js in {mod_dir.name}')
            self.assertTrue((mod_dir / 'RECIPE.md').is_file(), f'Missing RECIPE.md in {mod_dir.name}')
            manifest = json.loads((mod_dir / 'mod.json').read_text(encoding='utf-8'))
            self.assertIsInstance(manifest, dict)
            self.assertIn('title', manifest)
            for js_file in mod_dir.glob('*.js'):
                src = js_file.read_text(encoding='utf-8')
                self.assertNotIn('fetch(', src, f'Unexpected network fetch() in {js_file}')

        # Validate ops-spaces-map palette and ops-board layout JSON
        spaces_manifest = json.loads((mods_root / 'ops-spaces-map' / 'mod.json').read_text(encoding='utf-8'))
        self.assertTrue(spaces_manifest.get('palette'))
        issue_manifest = json.loads((mods_root / 'ops-issue-create' / 'mod.json').read_text(encoding='utf-8'))
        self.assertTrue(issue_manifest.get('palette'))
        board_layout = json.loads((REPO_ROOT / 'app' / 'layouts' / 'ops-board.json').read_text(encoding='utf-8'))
        self.assertEqual(board_layout.get('title'), 'Spaces Board')
        self.assertTrue((REPO_ROOT / 'app' / 'layouts' / 'ops-board.svg').is_file())

    def test_install_app_and_core_idempotent_and_preserves_user_files(self):
        with tempfile.TemporaryDirectory() as td:
            app_home = Path(td) / 'herdr-app'
            core_home = Path(td) / 'herdr-core'
            app_home.mkdir()
            settings = app_home / 'settings.json'
            settings.write_text(json.dumps({'zoom': 1.2, 'sounds': {'enabled': False}}))

            # Pre-create user-edited AGENTS.local.md to confirm it is never clobbered.
            user_agents = app_home / 'AGENTS.local.md'
            user_agents.write_text('# custom user notes\n')

            env = {
                'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin',
                'HOME': td,
                'HERDR_APP_HOME': str(app_home),
                'HERDR_CORE_CONFIG_DIR': str(core_home),
            }
            for _ in range(2):
                subprocess.run(['bash', str(REPO_ROOT / 'install.sh'), '--app'],
                               env=env, check=True, capture_output=True, text=True)

            # Settings updated cleanly while preserving unrelated keys.
            updated = json.loads(settings.read_text(encoding='utf-8'))
            self.assertEqual(updated['zoom'], 1.2)
            self.assertTrue(updated['sounds']['enabled'])
            self.assertIn('done.mp3', updated['sounds']['done'])
            self.assertIn('request.mp3', updated['sounds']['blocked'])
            self.assertTrue(updated['worktrees']['directory'].endswith('/.herdr/worktrees'))

            # Mods and layouts symlinked; user AGENTS.local.md preserved.
            self.assertTrue((app_home / 'mods' / 'ops-inbox').is_symlink())
            self.assertTrue((app_home / 'mods' / 'ops-briefing').is_symlink())
            self.assertTrue((app_home / 'mods' / 'ops-github-link').is_symlink())
            self.assertTrue((app_home / 'mods' / 'ops-spaces-map').is_symlink())
            self.assertTrue((app_home / 'mods' / 'ops-issue-create').is_symlink())
            self.assertTrue((app_home / 'mods' / 'ops-race').is_symlink())
            self.assertTrue((app_home / 'layouts' / 'ops-board.json').is_symlink())
            self.assertTrue((app_home / 'layouts' / 'ops-board.svg').is_symlink())
            self.assertEqual(user_agents.read_text(encoding='utf-8'), '# custom user notes\n')

            # Templates linked in core_home.
            self.assertTrue((core_home / 'templates' / 'reviewer.md').is_symlink())
            self.assertTrue((core_home / 'templates' / 'scout.md').is_symlink())

    def test_popup_diff_review_respects_ops_diff_fallback(self):
        script = REPO_ROOT / 'scripts' / 'popup-diff-review.sh'
        self.assertIn('HERDR_DIFF_TOOL', script.read_text(encoding='utf-8'))
        self.assertIn('revdiff', script.read_text(encoding='utf-8'))
        self.assertIn('ops_diff.py', script.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
