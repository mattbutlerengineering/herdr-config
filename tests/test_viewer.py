import json
from pathlib import Path
import subprocess
import tempfile
import unittest


class ViewerTests(unittest.TestCase):
    def _config_file(self, td):
        cfg = Path(td) / 'ops-config.json'
        cfg.write_text(json.dumps({
            'plugin_id': 'herdr.ops',
            'repos': [
                {'owner': 'acme', 'name': 'status'},
                {'owner': 'acme', 'name': 'docs'},
            ],
            'github_viewer': {'allow_all': False},
        }))
        return str(cfg)

    def test_link_fallback_and_scope(self):
        handler = Path(__file__).resolve().parents[1] / 'plugins/herdr-ops/action-preview-link.sh'
        url = 'https://github.com/acme/status/issues/1'
        with tempfile.TemporaryDirectory() as td:
            env = {
                'HERDR_BIN_PATH': '/bin/echo',
                'HOME': '/nonexistent',
                'HERDR_OPS_CONFIG_PATH': self._config_file(td),
                'PATH': '/usr/bin:/bin:/opt/homebrew/bin',
            }
            output = subprocess.check_output(['bash', handler, url], env=env, text=True)
            self.assertIn('--entrypoint link-preview', output)
            self.assertIn('HERDR_PLUGIN_CLICKED_URL=' + url, output)
            self.assertNotEqual(subprocess.run(['bash', handler, url.replace('/status/', '/else/')], env=env).returncode, 0)

    def test_session_routing(self):
        handler = Path(__file__).resolve().parents[1] / 'plugins/herdr-ops/action-preview-link.sh'
        url = 'https://github.com/acme/docs/pull/42#discussion'
        with tempfile.TemporaryDirectory() as home:
            cfg = self._config_file(home)
            fake = Path(home) / '.local/bin/gzg'
            fake.parent.mkdir(parents=True)
            fake.write_text('#!/bin/sh\necho "$* $HERDR_SOCKET_PATH $HERDR_PANE_ID $HERDR_PLUGIN_CLICKED_URL"\n')
            fake.chmod(0o755)
            env = dict(HOME=home, HERDR_SESSION='test', HERDR_PANE_ID='w1:p2',
                       HERDR_BIN_PATH='/bin/false', HERDR_OPS_CONFIG_PATH=cfg,
                       PATH=f'{home}/.local/bin:/usr/bin:/bin:/opt/homebrew/bin')
            for socket in (None, '/custom/herdr.sock'):
                if socket:
                    env['HERDR_SOCKET_PATH'] = socket
                output = subprocess.check_output(['/bin/bash', handler, url], env=env, text=True)
                expected = socket or home + '/.config/herdr/sessions/test/herdr.sock'
                self.assertEqual(output.strip(), f'herdr-plugin open {expected} w1:p2 {url}')

    def test_open_editor_action(self):
        handler = Path(__file__).resolve().parents[1] / 'plugins/herdr-ops/action-open-editor.sh'
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / 'editor.log'
            fake_ed = Path(td) / 'myed'
            fake_ed.write_text(f'#!/bin/sh\necho "$1" > "{log}"\n')
            fake_ed.chmod(0o755)
            target = Path(td) / 'proj'
            target.mkdir()
            env = {
                'HOME': td,
                'HERDR_EDITOR': 'myed',
                'HERDR_BIN_PATH': '/bin/true',
                'PATH': f'{td}:/usr/bin:/bin',
            }
            res = subprocess.run(['bash', handler, str(target)], env=env)
            self.assertEqual(res.returncode, 0)
            missing = subprocess.run(['bash', handler, str(target / 'nope')], env=env)
            self.assertNotEqual(missing.returncode, 0)
