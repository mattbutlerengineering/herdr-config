from pathlib import Path
import subprocess
import tempfile
import unittest


class ViewerTests(unittest.TestCase):
    def test_link_fallback_and_scope(self):
        handler = Path(__file__).resolve().parents[1] / 'plugins/mbe-ops/action-preview-link.sh'
        env = {'HERDR_BIN_PATH': '/bin/echo', 'HOME': '/nonexistent'}
        url = 'https://github.com/mattbutlerengineering/status/issues/1'
        output = subprocess.check_output(['bash', handler, url], env=env, text=True)
        self.assertIn('--entrypoint link-preview', output)
        self.assertIn('HERDR_PLUGIN_CLICKED_URL=' + url, output)
        self.assertNotEqual(subprocess.run(['bash', handler, url.replace('/status/', '/else/')], env=env).returncode, 0)

    def test_session_routing(self):
        handler = Path(__file__).resolve().parents[1] / 'plugins/mbe-ops/action-preview-link.sh'
        url = 'https://github.com/mattbutlerengineering/skills/pull/42#discussion'
        with tempfile.TemporaryDirectory() as home:
            fake = Path(home) / '.local/bin/gzg'
            fake.parent.mkdir(parents=True)
            fake.write_text('#!/bin/sh\necho "$* $HERDR_SOCKET_PATH $HERDR_PANE_ID $HERDR_PLUGIN_CLICKED_URL"\n')
            fake.chmod(0o755)
            env = dict(HOME=home, HERDR_SESSION='test', HERDR_PANE_ID='w1:p2', HERDR_BIN_PATH='/bin/false')
            for socket in (None, '/custom/herdr.sock'):
                if socket:
                    env['HERDR_SOCKET_PATH'] = socket
                output = subprocess.check_output(['/bin/bash', handler, url], env=env, text=True)
                expected = socket or home + '/.config/herdr/sessions/test/herdr.sock'
                self.assertEqual(output.strip(), f'herdr-plugin open {expected} w1:p2 {url}')
