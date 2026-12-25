"""Offline tests for race config, real worker processes and the control CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_config
import ops_race_cli as cli
import ops_race_world as world_mod

REPO = {'owner': 'acme', 'name': 'app', 'local_path': '', 'default_branch': 'main'}


def git(*args, cwd):
    subprocess.run(('git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args),
                   cwd=cwd, check=True, capture_output=True)


def make_world(td, command, **race):
    origin = Path(td) / 'origin'
    origin.mkdir()
    git('init', '-b', 'main', cwd=origin)
    git('commit', '--allow-empty', '-m', 'init', cwd=origin)
    checkout = Path(td) / 'app'
    git('clone', str(origin), str(checkout), cwd=td)
    cfg = ops_config.validate({
        'repos': [{**REPO, 'local_path': str(checkout)}],
        'worktrees_root': str(Path(td) / 'trees'),
        'race': {'repo': 'acme/app', 'providers': ['agy'],
                 'commands': {'agy': {'command': command}}, **race},
    })
    return world_mod.World(cfg, Path(td) / 'run')


def wait(world, worker):
    for _ in range(200):
        result = world.poll(worker)
        if result is not None:
            return result
        time.sleep(0.05)
    raise AssertionError('worker did not finish')


DETAILS = {'issue': {'number': 7, 'title': 'Fix it', 'labels': [], 'body': ''}}


class ConfigTests(unittest.TestCase):
    def test_defaults_applied(self):
        cfg = ops_config.validate({'repos': [REPO], 'race': {'repo': 'acme/app'}})
        self.assertEqual(cfg['race']['max_workers'], 2)
        self.assertEqual(cfg['race']['weekly_reserve'], 0.2)

    def test_absent_race_section_is_none(self):
        self.assertIsNone(ops_config.validate({})['race'])

    def test_bot_authors_are_untrusted_unless_listed(self):
        item = {'number': 1, 'title': 't', 'body': None, 'labels': [], 'author_association': 'CONTRIBUTOR',
                'user': {'login': 'some-bot[bot]'}}
        for logins, trusted in (([], False), (['some-bot[bot]'], True)):
            cfg = ops_config.validate({'repos': [REPO], 'race': {'repo': 'acme/app', 'trusted_logins': logins}})
            self.assertEqual(world_mod.World(cfg, '/tmp/unused')._record(item)['trusted'], trusted)

    def test_fork_pull_requests_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            world._gh = lambda *args: json.dumps([
                {'number': 1, 'headRefName': 'feat/7-x', 'isCrossRepository': True, 'state': 'OPEN'},
                {'number': 2, 'headRefName': 'feat/8-y', 'isCrossRepository': False, 'state': 'OPEN'}])
            self.assertEqual(world.open_prs(), {'feat/8-y': 2})
            self.assertIsNone(world.pr_state('feat/7-x'))

    def test_alerts_reach_the_opted_in_push_url(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            sent = []
            world.push = lambda title, notices, options, **kwargs: sent.append((notices, options['push_events']))
            world.notify('Race: paused')
            self.assertEqual(sent, [(['Race: paused'], [])])

    def _claimable_world(self, td, prs):
        world = make_world(td, ['true'])
        item = {'number': 7, 'title': 't', 'state': 'open', 'author_association': 'OWNER',
                'labels': [{'name': 'ready'}]}
        world._gh = lambda *args: json.dumps(prs if args[0] == 'pr' else item)
        world.transition = lambda *args: None
        return world

    def test_claim_refuses_an_issue_with_an_open_pull_request(self):
        def pr(title='x', body='', head='feat/other', fork=False):
            return {'number': 1, 'title': title, 'body': body, 'headRefName': head,
                    'isCrossRepository': fork, 'state': 'OPEN'}
        with tempfile.TemporaryDirectory() as td:
            for row, claimed in ((pr(title='wire it (#7)'), False), (pr(body='Closes #7'), False),
                                 (pr(head='feat/7-x'), False), (pr(body='see #7'), True),
                                 (pr(title='(#70)'), True), (pr(body='Closes #7', fork=True), True)):
                sub = tempfile.mkdtemp(dir=td)
                self.assertEqual(self._claimable_world(sub, [row]).claim(7), claimed, row)

    def test_claim_refuses_an_issue_another_session_has_checked_out(self):
        with tempfile.TemporaryDirectory() as td:
            world = self._claimable_world(td, [])
            root = world.repo['local_path']
            git('worktree', 'add', '-b', 'feat/7-elsewhere', str(Path(td) / 'goal-7'), cwd=root)
            self.assertFalse(world.claim(7))
            self.assertTrue(world.claim(8))

    def test_mac_memory_uses_the_system_free_percentage(self):
        output = {'memory_pressure': 'System-wide memory free percentage: 40%', 'sysctl': str(16 * 1024 ** 3)}
        self.assertAlmostEqual(world_mod.mac_free_gb(lambda name, *a, **k: output[name]), 6.4)

    def test_merge_candidates_leave_unsafe_or_busy_pull_requests_alone(self):
        def pr(number, branch='feat/a', ci='SUCCESS', status='COMPLETED', updated='2026-01-01T00:00:00Z', **extra):
            return {'number': number, 'headRefName': branch, 'headRefOid': f'oid{number}', 'isDraft': False,
                    'isCrossRepository': False, 'labels': [], 'updatedAt': updated,
                    'statusCheckRollup': [{'status': status, 'conclusion': ci}], **extra}
        now = 1798000000.0
        fresh = '2026-12-23T04:26:00Z'
        rows = [pr(1), pr(2, isCrossRepository=True), pr(3, isDraft=True), pr(4, status='IN_PROGRESS'),
                pr(5, labels=[{'name': 'needs-review'}]), pr(6, branch='changeset-release/main'),
                pr(7, branch='feat/busy', updated=fresh), pr(8, branch='feat/busy', ci='FAILURE')]
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            git('worktree', 'add', '-b', 'feat/busy', str(Path(td) / 'other'), cwd=world.repo['local_path'])
            world._gh = lambda *args: json.dumps(rows)
            found = world.merge_candidates(now)
            self.assertEqual([(c['number'], c['key']) for c in found], [(1, 'oid1:green'), (8, 'oid8:red')])

    def test_claim_refuses_untrusted_or_held_issues(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            moves = []
            world.transition = lambda *args: moves.append(args)
            for association, extra in (('NONE', []), ('OWNER', [{'name': 'needs-review'}])):
                item = {'number': 7, 'title': 't', 'state': 'open', 'author_association': association,
                        'labels': [{'name': 'ready'}, *extra]}
                world._gh = lambda *args: json.dumps(item)
                self.assertFalse(world.claim(7))
            self.assertEqual(moves, [])

    def test_existing_branch_is_reused_after_release(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            first = world.launch('7', 'agy', 0.0, DETAILS)
            wait(world, first)
            world.release(first['branch'])
            self.assertEqual(wait(world, world.launch('7', 'agy', 5.0, DETAILS))['code'], 0)

    def test_bad_values_rejected(self):
        for race in ({}, {'repo': 'other/repo'}, {'repo': 'acme/app', 'providers': ['x']},
                     {'repo': 'acme/app', 'max_workers': 0}, {'repo': 'acme/app', 'surprise': 1},
                     {'repo': 'acme/app', 'jobs': {'refill': {'prompt': 'p'}}}):
            with self.assertRaises(ValueError, msg=race):
                ops_config.validate({'repos': [REPO], 'race': race})


class WorkerTests(unittest.TestCase):
    def test_runs_in_a_fresh_branch_and_reports_exit_and_output(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['bash', '-c', 'git branch --show-current; exit 3'])
            worker = world.launch('7', 'agy', 0.0, DETAILS)
            result = wait(world, worker)
            self.assertEqual(worker['branch'], 'feat/7-fix-it')
            self.assertEqual(result['code'], 3)
            self.assertIn('feat/7-fix-it', result['output'])

    def test_prompt_is_link_only(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['printf', '%s', '{prompt}'])
            output = wait(world, world.launch('7', 'agy', 0.0, DETAILS))['output']
            self.assertIn('https://github.com/acme/app/issues/7', output)
            self.assertIn('Do not merge', output)
            self.assertNotIn('Fix it', output)

    def test_release_removes_a_clean_worktree_and_keeps_a_dirty_one(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            worker = world.launch('7', 'agy', 0.0, DETAILS)
            wait(world, worker)
            tree = Path(worker['worktree'])
            (tree / 'notes.txt').write_text('unsaved')
            world.release(worker['branch'])
            self.assertTrue(tree.exists())
            (tree / 'notes.txt').unlink()
            world.release(worker['branch'])
            self.assertFalse(tree.exists())

    def test_resume_reuses_the_worktree(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            first = world.launch('7', 'agy', 0.0, DETAILS)
            wait(world, first)
            again = world.launch('7', 'agy', 1.0, {**DETAILS, 'resume': first})
            self.assertEqual(again['worktree'], first['worktree'])
            self.assertEqual(wait(world, again)['code'], 0)

    def test_failed_bootstrap_never_starts_the_agent(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['echo', 'agent-ran'])
            world.repo['bootstrap_cmd'] = 'false'
            result = wait(world, world.launch('7', 'agy', 0.0, DETAILS))
            self.assertNotEqual(result['code'], 0)
            self.assertNotIn('agent-ran', result['output'])

    def test_reused_pid_is_neither_alive_nor_killed(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['true'])
            stranger = subprocess.Popen(['sleep', '30'], start_new_session=True)
            try:
                orphan = subprocess.run(['bash', '-c', 'echo $$'], capture_output=True, text=True)
                worker = {'pid': int(orphan.stdout), 'exit_file': f'{td}/gone.exit', 'log_file': f'{td}/x'}
                self.assertEqual(world.poll(worker)['code'], -1)
                self.assertFalse(world._is_ours(stranger.pid, f'{td}/gone.exit'))
                world.kill({**worker, 'pid': stranger.pid})
                self.assertIsNone(stranger.poll())
            finally:
                stranger.kill()
                stranger.wait()

    def test_kill_stops_the_worker(self):
        with tempfile.TemporaryDirectory() as td:
            world = make_world(td, ['sleep', '30'])
            worker = world.launch('7', 'agy', 0.0, DETAILS)
            self.assertIsNone(world.poll(worker))
            world.kill(worker)
            self.assertNotEqual(wait(world, worker)['code'], 0)


class ControlTests(unittest.TestCase):
    def test_start_then_stop_reach_the_supervisor_state(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'control.json'
            cli.write_control(path, days=2, now=100.0)
            state = cli.apply_control(cli.race.empty_state(), cli.read_control(path))
            self.assertEqual((state['armed'], state['ends_at']), (True, 100.0 + 2 * 86400))
            cli.write_stop(path, now=False)
            state = cli.apply_control(state, cli.read_control(path))
            self.assertEqual(state['stopping'], 'drain')

    def test_finished_run_is_not_rearmed(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'control.json'
            cli.write_control(path, days=2, now=100.0)
            state = cli.apply_control(cli.race.empty_state(), cli.read_control(path))
            done = {**state, 'armed': False}
            self.assertFalse(cli.apply_control(done, cli.read_control(path))['armed'])

    def test_separate_race_profile_wins_when_present(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(cli.profile_path(Path(td), env={}))
            (Path(td) / 'ops-config.race.json').write_text('{}')
            self.assertEqual(cli.profile_path(Path(td), env={}), Path(td) / 'ops-config.race.json')
            self.assertIsNone(cli.profile_path(Path(td), env={'HERDR_OPS_CONFIG_PATH': 'x'}))

    def test_signed_out_providers_fail_the_doctor_check(self):
        def fake(*command, **kwargs):
            if command[0] == 'agy':
                raise subprocess.CalledProcessError(1, command)
            return 'OpenCode Go  API key  stored' if command[0] == 'opencode' else ''
        self.assertEqual([cli.signed_in(p, fake) for p in ('agy', 'claude', 'opencode', 'codex')],
                         [False, True, True, False])

    def test_start_requires_typed_yes(self):
        self.assertFalse(cli.confirmed('yes'))
        self.assertTrue(cli.confirmed('YES'))


if __name__ == '__main__':
    unittest.main()
