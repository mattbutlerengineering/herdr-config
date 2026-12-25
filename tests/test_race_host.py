"""Offline tests for preparing a dedicated race host."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_race_cli as cli

REPO_ROOT = Path(__file__).resolve().parents[1]


class HostTests(unittest.TestCase):
    def test_service_keeps_the_path_that_passed_doctor(self):
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / 'bin'
            fake.mkdir()
            for name in ('systemctl', 'loginctl'):
                tool = fake / name
                tool.write_text(f'#!/bin/sh\necho "{name} $*" >> "{td}/calls"\n')
                tool.chmod(0o755)
            path = f'{fake}:{td}/nvm/bin:/usr/bin:/bin'
            subprocess.run(['bash', str(REPO_ROOT / 'deploy/install-service.sh')],
                           env={'HOME': td, 'PATH': path}, check=True, capture_output=True)
            unit = (Path(td) / '.config/systemd/user/herdr-race.service').read_text()
            self.assertIn(f'Environment="PATH={path}"', unit)
            self.assertIn('KillMode=process', unit)
            self.assertIn('enable --now herdr-race', (Path(td) / 'calls').read_text())

    def test_doctor_detects_a_gh_without_slurp(self):
        self.assertTrue(cli.gh_supports_slurp(lambda *a, **k: '  --slurp   Use with --paginate'))
        self.assertFalse(cli.gh_supports_slurp(lambda *a, **k: '  --paginate'))


if __name__ == '__main__':
    unittest.main()
