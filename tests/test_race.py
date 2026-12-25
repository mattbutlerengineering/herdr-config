"""Offline tests for the race supervisor loop, using a fake world and clock."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ops_race as race


def issue(number, labels=('ready',)):
    return {'number': number, 'title': f'issue {number}', 'labels': list(labels), 'body': ''}


class World:
    """Stands in for GitHub, the worker processes and the machine."""

    def __init__(self, *issues):
        self.backlog = list(issues)
        self.prs = {}
        self.red = False
        self.resources_ok = True
        self.quota = {}
        self.launched = []
        self.finished = {}
        self.moves = []
        self.killed = []
        self.notes = []
        self.claim_ok = True
        self.released = []
        self.merged = set()
        self.times = {}

    def pr_state(self, branch):
        if branch in self.prs:
            return 'open'
        return 'merged' if branch in self.merged else None

    def release(self, branch):
        self.released.append(branch)

    def issues(self):
        return list(self.backlog)

    def zones(self, issues):
        return {}

    def open_prs(self):
        return dict(self.prs)

    def main_is_red(self):
        return self.red

    def has_resources(self):
        return self.resources_ok

    free = 100.0
    candidates = []

    def merge_candidates(self, now):
        return list(self.candidates)

    def free_gb(self):
        return self.free

    def cooling_until(self, provider, now):
        return self.quota.get(provider)

    def claim(self, number):
        if self.claim_ok:
            self.transition(number, 'in-progress')
        return self.claim_ok

    def launch(self, job, provider, now, details):
        self.launched.append((job, provider))
        return {'pid': len(self.launched), 'worktree': f'/wt/{job}', 'branch': f'feat/{job}'}

    def poll(self, worker):
        return self.finished.get(worker['job'])

    def kill(self, worker):
        self.killed.append(worker['job'])

    def transition(self, number, state):
        self.moves.append((number, state))
        self.backlog = [
            {**i, 'labels': [state] + [l for l in i['labels'] if l not in ('ready', 'in-progress')]}
            if i['number'] == number else i for i in self.backlog]

    def notify(self, message):
        self.notes.append(message)


CFG = {'providers': ['agy', 'codex'], 'max_workers': 2, 'max_open_prs': 6,
       'attempt_seconds': 7200, 'max_attempts': 2, 'jobs': {}}


def armed(now=0.0, days=30):
    return race.arm(race.empty_state(), now, days)


def tick(state, world, now=60.0, **over):
    return race.tick(state, world, {**CFG, **over}, now)


class LoopTests(unittest.TestCase):
    def test_fills_free_slots(self):
        world = World(issue(1), issue(2), issue(3))
        state = tick(armed(), world)
        self.assertEqual([job for job, _ in world.launched], ['1', '2'])
        self.assertEqual({p for _, p in world.launched}, {'agy', 'codex'})
        self.assertEqual(set(state['workers']), {'1', '2'})

    def test_unarmed_does_nothing(self):
        world = World(issue(1))
        tick(race.empty_state(), world)
        self.assertEqual(world.launched, [])

    def test_end_date_disarms(self):
        world = World(issue(1))
        state = tick(armed(days=1), world, now=90000.0)
        self.assertFalse(state['armed'])
        self.assertEqual(world.launched, [])

    def test_stop_drains_without_new_claims(self):
        world = World(issue(1), issue(2))
        state = tick(armed(), world, max_workers=1)
        state = tick(race.request_stop(state), world)
        self.assertEqual(len(world.launched), 1)
        self.assertEqual(world.killed, [])

    def test_stop_now_kills_and_keeps_the_work(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1)
        state = tick(race.request_stop(state, now=True), world)
        self.assertEqual((world.killed, state['workers'], state['armed']), (['1'], {}, False))
        self.assertIn('1', state['retries'])

    def test_red_main_blocks_new_claims(self):
        world = World(issue(1))
        world.red = True
        tick(armed(), world)
        self.assertEqual(world.launched, [])

    def test_red_main_runs_the_fix_job(self):
        world = World(issue(1))
        world.red = True
        tick(armed(), world, jobs={'fix_main': {'provider': 'claude', 'prompt': 'fix'}})
        self.assertEqual(world.launched, [('fix_main', 'claude')])

    def test_pr_cap_pauses_claims(self):
        world = World(issue(1))
        world.prs = {f'b{n}': n for n in range(6)}
        state = armed()
        state['ours'] = [f'b{n}' for n in range(6)]
        tick(state, world)
        self.assertEqual(world.launched, [])

    def test_low_resources_pause_launches(self):
        world = World(issue(1))
        world.resources_ok = False
        tick(armed(), world)
        self.assertEqual(world.launched, [])

    def test_cooling_provider_is_not_used(self):
        world = World(issue(1), issue(2))
        world.quota = {'codex': 9999.0}
        tick(armed(), world)
        self.assertEqual({p for _, p in world.launched}, {'agy'})

    def test_lost_claim_launches_nothing(self):
        world = World(issue(1))
        world.claim_ok = False
        state = tick(armed(), world)
        self.assertEqual((world.launched, state['workers']), ([], {}))

    def test_pr_opened_marks_has_pr(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1)
        world.finished['1'] = {'code': 0, 'output': ''}
        world.prs = {'feat/1': 50}
        state = tick(state, world, max_workers=1)
        self.assertIn((1, 'has-pr'), world.moves)
        self.assertEqual(state['workers'], {})

    def test_limit_keeps_the_work_and_resumes_after_reset(self):
        world = World(issue(1))
        solo = {'providers': ['agy'], 'max_workers': 1}
        state = tick(armed(), world, **solo)
        world.finished['1'] = {'code': 1, 'output': 'usage limit reached'}
        state = tick(state, world, now=120.0, **solo)
        world.finished.clear()
        self.assertEqual(state['retries']['1']['attempts'], 0)
        state = tick(state, world, now=600.0, **solo)
        self.assertEqual(len(world.launched), 1)
        state = tick(state, world, now=2000.0, **solo)
        self.assertEqual(world.launched[-1], ('1', 'agy'))

    def test_repeated_launch_failure_gives_the_issue_up(self):
        world = World(issue(1))
        def broken(*args):
            raise OSError('no worktree')
        world.launch = broken
        state = armed()
        for now in (60.0, 120.0, 800.0):
            state = tick(state, world, now=now, max_workers=1, providers=['agy'])
        self.assertEqual([s for _, s in world.moves], ['in-progress', 'ready', 'in-progress', 'agent-failed'])

    def test_merged_before_reap_is_not_retried(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1)
        world.finished['1'] = {'code': 0, 'output': ''}
        world.merged = {'feat/1'}
        state = tick(state, world, max_workers=1)
        self.assertEqual((state['retries'], len(world.launched)), ({}, 1))

    def test_retry_of_a_withdrawn_issue_is_dropped(self):
        for backlog in ([], [issue(1, labels=('in-progress', 'needs-review'))]):
            world = World(issue(1))
            solo = {'providers': ['agy'], 'max_workers': 1}
            state = tick(armed(), world, **solo)
            world.finished['1'] = {'code': 1, 'output': 'usage limit reached'}
            state = tick(state, world, now=120.0, **solo)
            world.backlog = backlog
            state = tick(state, world, now=9000.0, **solo)
            self.assertEqual((state['retries'], len(world.launched)), ({}, 1))

    def test_provider_with_no_results_is_rested(self):
        world = World(*[issue(n) for n in range(1, 8)])
        state = armed()
        world.launch = lambda job, provider, now, details: (
            world.launched.append((job, provider)) or
            {'pid': 1, 'worktree': 'w', 'branch': f'feat/{job}'})
        world.poll = lambda worker: {'code': 2, 'output': 'boom'}
        for step in range(1, 9):
            state = tick(state, world, now=step * 60.0, providers=['agy'], max_workers=1)
        self.assertEqual(len(world.launched), 3)

    def test_host_error_costs_no_attempt(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1, providers=['agy'])
        world.finished['1'] = {'code': 127, 'output': 'agy: command not found'}
        state = tick(state, world, now=120.0, max_workers=1, providers=['agy'])
        self.assertEqual(state['retries']['1']['attempts'], 0)

    def test_endless_limits_give_the_issue_up(self):
        world = World(issue(1))
        solo = {'providers': ['agy'], 'max_workers': 1}
        state = armed(days=900)
        world.poll = lambda worker: {'code': 1, 'output': 'usage limit reached'}
        for step in range(1, 30):
            state = tick(state, world, now=step * 20000.0, **solo)
        self.assertEqual(len(world.launched), 10)
        self.assertIn((1, 'agent-failed'), world.moves)

    def test_crash_right_after_claim_is_recovered(self):
        world = World(issue(1))
        saved = []
        world.launch = lambda *args: (_ for _ in ()).throw(KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            race.tick(armed(), world, CFG, 60.0, persist=saved.append)
        self.assertIn('1', saved[-1]['retries'])

    def test_stop_now_kills_even_when_github_is_down(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1)
        world.finished['1'] = {'code': 0, 'output': ''}
        world.pr_state = world.open_prs = lambda *a: (_ for _ in ()).throw(OSError('down'))
        state = tick(race.request_stop(state, now=True), world)
        self.assertEqual((world.killed, state['workers']), (['1'], {}))

    def test_fix_job_gives_up_while_main_stays_red(self):
        world = World()
        world.red = True
        jobs = {'fix_main': {'provider': 'claude', 'prompt': 'fix'}}
        state = armed()
        for step in range(1, 9):
            state = tick(state, world, now=step * 2000.0, jobs=jobs)
            world.finished['fix_main'] = {'code': 0, 'output': ''}
            state = tick(state, world, now=step * 2000.0 + 60, jobs=jobs)
            world.finished.clear()
        self.assertEqual(len(world.launched), 3)

    def test_workers_scale_up_only_after_a_steady_day(self):
        over = {'max_workers': 1, 'scale_to': 3, 'scale_after_hours': 24}
        world = World(issue(1), issue(2), issue(3))
        state = tick(armed(), world, **over)
        self.assertEqual(len(world.launched), 1)
        world.resources_ok = False
        state = tick(state, world, now=80000.0, attempt_seconds=10 ** 6, **over)
        world.resources_ok = True
        state = tick(state, world, now=90000.0, attempt_seconds=10 ** 6, **over)
        self.assertEqual(len(world.launched), 1)
        tick(state, world, now=170000.0, attempt_seconds=10 ** 6, **over)
        self.assertEqual(len(world.launched), 3)

    def test_drain_releases_closed_branches_before_disarming(self):
        world = World()
        state = tick(race.request_stop({**armed(), 'ours': ['feat/1-a']}), world)
        self.assertEqual((world.released, state['ours'], state['armed']), (['feat/1-a'], [], False))

    def test_drain_disarms_even_when_github_is_down(self):
        world = World()
        world.open_prs = lambda: (_ for _ in ()).throw(OSError('down'))
        state = tick(race.request_stop({**armed(), 'ours': ['feat/1-a']}), world)
        self.assertEqual((state['ours'], state['armed']), (['feat/1-a'], False))

    def test_worker_count_follows_free_memory(self):
        sized = {'max_workers': 4, 'gb_per_worker': 2, 'min_free_gb': 2}
        for free, expected in ((3.0, 1), (6.5, 2), (50.0, 4)):
            world = World(*[issue(n) for n in range(1, 7)])
            world.free = free
            tick(armed(), world, **sized)
            self.assertEqual(len(world.launched), expected, free)

    def test_running_workers_are_kept_and_counted_when_memory_is_tight(self):
        sized = {'max_workers': 4, 'gb_per_worker': 2, 'min_free_gb': 2}
        world = World(*[issue(n) for n in range(1, 7)])
        world.free = 6.5
        state = tick(armed(), world, **sized)
        world.free = 3.0
        state = tick(state, world, now=120.0, **sized)
        self.assertEqual((len(world.launched), world.killed), (2, []))
        world.free = 6.5
        tick(state, world, now=180.0, **sized)
        self.assertEqual(len(world.launched), 4)

    MERGE = {'shepherd': {'provider': 'claude', 'prompt': 'merge {prs}', 'when': 'merge_first'}}

    def test_open_pull_requests_are_merged_before_new_work(self):
        world = World(issue(1))
        world.candidates = [{'number': 9, 'branch': 'feat/x', 'key': 'a:green'}]
        state = tick(armed(), world, jobs=self.MERGE)
        self.assertEqual(world.launched, [('shepherd', 'claude')])
        state = tick(state, world, now=120.0, jobs=self.MERGE)
        self.assertEqual(len(world.launched), 1)
        world.finished['shepherd'] = {'code': 0, 'output': ''}
        tick(state, world, now=180.0, jobs=self.MERGE)
        self.assertEqual(world.launched[-1][0], '1')

    def test_a_pull_request_is_retried_only_after_it_changes(self):
        world = World()
        world.candidates = [{'number': 9, 'branch': 'feat/x', 'key': 'a:red'}]
        state = tick(armed(), world, jobs=self.MERGE)
        world.finished['shepherd'] = {'code': 0, 'output': ''}
        state = tick(state, world, now=120.0, jobs=self.MERGE)
        world.finished.clear()
        state = tick(state, world, now=180.0, jobs=self.MERGE)
        self.assertEqual(len(world.launched), 1)
        world.candidates = [{'number': 9, 'branch': 'feat/x', 'key': 'b:green'}]
        tick(state, world, now=240.0, jobs=self.MERGE)
        self.assertEqual(len(world.launched), 2)

    def test_new_work_continues_when_the_merger_is_cooling(self):
        world = World(issue(1))
        world.candidates = [{'number': 9, 'branch': 'feat/x', 'key': 'a:green'}]
        world.quota = {'claude': 9999.0}
        tick(armed(), world, jobs=self.MERGE)
        self.assertEqual([job for job, _ in world.launched], ['1'])

    def test_a_limited_merge_run_is_tried_again(self):
        world = World()
        world.candidates = [{'number': 9, 'branch': 'feat/x', 'key': 'a:green'}]
        state = tick(armed(), world, jobs=self.MERGE)
        world.finished['shepherd'] = {'code': 1, 'output': 'usage limit reached'}
        state = tick(state, world, now=120.0, jobs=self.MERGE)
        world.finished.clear()
        tick(state, world, now=5000.0, jobs=self.MERGE)
        self.assertEqual(len(world.launched), 2)

    def test_two_failures_mark_agent_failed(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1)
        world.finished['1'] = {'code': 2, 'output': 'boom'}
        state = tick(state, world, now=120.0, max_workers=1)
        state = tick(state, world, now=180.0, max_workers=1)
        self.assertIn((1, 'agent-failed'), world.moves)
        self.assertNotIn('1', state['retries'])

    def test_overrunning_worker_is_killed(self):
        world = World(issue(1))
        state = tick(armed(), world, max_workers=1)
        state = tick(state, world, now=8000.0, max_workers=1)
        self.assertEqual(world.killed, ['1'])

    def test_restart_from_disk_does_not_claim_twice(self):
        world = World(issue(1))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'state.json'
            race.save_state(path, tick(armed(), world, max_workers=1))
            tick(race.load_state(path), world, max_workers=1)
        self.assertEqual(len(world.launched), 1)

    def test_worktree_is_released_once_its_pr_closes(self):
        world = World()
        world.prs = {'feat/2-b': 9}
        state = tick({**armed(), 'ours': ['feat/1-a', 'feat/2-b']}, world)
        self.assertEqual((world.released, state['ours']), (['feat/1-a'], ['feat/2-b']))

    def test_merged_race_branches_are_recorded(self):
        world = World()
        world.merged = {'feat/1-a'}
        state = tick({**armed(), 'ours': ['feat/1-a', 'feat/2-closed']}, world, now=500.0)
        self.assertEqual(state['merged'], [{'branch': 'feat/1-a', 'at': 500.0}])

    def test_job_prompt_names_only_the_race_branches(self):
        world = World()
        prompts = []
        launch = world.launch
        world.launch = lambda job, provider, now, details: (prompts.append(details['prompt']),
                                                            launch(job, provider, now, details))[1]
        state = {**armed(), 'ours': ['feat/1-a', 'feat/2-b']}
        world.prs = {'feat/2-b': 9, 'other': 4}
        tick(state, world, jobs={'shepherd': {'provider': 'claude', 'prompt': 'merge {prs}', 'when': 'open_prs'}})
        self.assertEqual(prompts, ['merge #9 (feat/2-b)'])

    def test_periodic_job_respects_interval(self):
        world = World()
        jobs = {'refill': {'provider': 'claude', 'prompt': 'p', 'every_seconds': 3600, 'when': 'low_queue'}}
        state = tick(armed(), world, jobs=jobs)
        world.finished['refill'] = {'code': 0, 'output': ''}
        state = tick(state, world, now=120.0, jobs=jobs)
        world.finished.clear()
        state = tick(state, world, now=600.0, jobs=jobs)
        self.assertEqual(len(world.launched), 1)
        tick(state, world, now=4000.0, jobs=jobs)
        self.assertEqual(len(world.launched), 2)


if __name__ == '__main__':
    unittest.main()
