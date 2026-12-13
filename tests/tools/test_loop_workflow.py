"""Invariants of the continuous loop workflow (docs/CONTINUOUS_LOOP.md v4).

Each check names the loss it prevents.
"""
import pathlib
import subprocess
import unittest

import yaml

ROOT = next(path for path in pathlib.Path(__file__).resolve().parents if (path / 'AGENTS.md').is_file())
WF = yaml.safe_load((ROOT / 'tools/loop/loop.yml').read_text())
ON = WF.get('on', WF.get(True))


class LoopWorkflow(unittest.TestCase):
    def test_no_pull_request_trigger(self):
        # PR code must never choose what runs on the self-hosted runners.
        self.assertFalse([t for t in ON if str(t).startswith('pull_request')])

    def test_default_token_has_no_permissions(self):
        self.assertEqual(WF['permissions'], {})

    def test_self_hosted_jobs_cannot_write_statuses_or_code(self):
        # A builder or reviewer runner must not be able to forge the merge signal.
        for name, job in WF['jobs'].items():
            if 'self-hosted' in str(job['runs-on']):
                self.assertEqual(job['permissions'], {'contents': 'read'}, name)

    def test_no_workflow_token_can_write_the_merge_signal(self):
        # Only the gate App (key in the main-only loop-gate environment) writes it,
        # so a branch workflow or a runner cannot forge review/other-family.
        writers = [n for n, j in WF['jobs'].items() if j.get('permissions', {}).get('statuses')]
        self.assertEqual(writers, [])
        gate = WF['jobs']['gate']
        self.assertEqual((gate['runs-on'], gate['environment']), ('ubuntu-latest', 'loop-gate'))
        self.assertIn('secrets.GATE_KEY', str(gate))

    def test_app_keys_come_only_from_main_only_environments(self):
        # Repository-level secrets are readable by any branch workflow.
        for name, job in WF['jobs'].items():
            if 'secrets.' in str(job):
                self.assertIn('environment', job, name)
        self.assertEqual(WF['jobs']['review']['environment'], 'review-${{ matrix.family }}')

    def test_quota_is_judged_from_cli_errors_not_from_the_review_text(self):
        # A PR that mentions quota must not stop the loop.
        run = WF['jobs']['review']['steps'][-1]['run']
        for line in run.splitlines():
            if 'usage limit' in line or 'rate.?limit' in line:
                self.assertIn('err.log', line)
                self.assertNotIn('out.', line.split('err.log')[-1])
                self.assertNotIn('verdict', line)
        self.assertIn('[ "$code" = 0 ] && break', run)

    def test_review_inputs_are_read_at_fixed_commits(self):
        # A push between reads must not mix versions under one commit_id.
        run = WF['jobs']['review']['steps'][-1]['run']
        self.assertNotIn("pulls/$PR\" -H 'Accept: application/vnd.github.diff'", run)
        self.assertIn('compare/$BASE...$SHA', run)
        self.assertIn('contents/AGENTS.md?ref=$RULES', run)

    def test_second_run_on_the_same_head_skips_the_model(self):
        run = WF['jobs']['review']['steps'][-1]['run']
        self.assertLess(run.index('already reviewed at'), run.index('claude -p'))

    def test_model_never_sees_the_github_token(self):
        run = WF['jobs']['review']['steps'][-1]['run']
        for line in run.splitlines():
            if line.strip().startswith(('claude ', 'codex ')) or ' claude -p' in line or ' codex exec' in line:
                self.assertIn('env -u GH_TOKEN', line)

    def test_reviewer_never_checks_out_pr_code(self):
        steps = WF['jobs']['review']['steps']
        self.assertFalse([s for s in steps if 'checkout' in str(s.get('uses', ''))])

    def test_reviewer_reads_rules_from_main_in_an_empty_folder_without_tools(self):
        # A later edit must not let PR-side CLAUDE.md, AGENTS.md or rules reach the model:
        # rules come from main's commit, the model starts in a fresh empty folder (a clone
        # line there would bypass the no-checkout check) and runs without tools or writes.
        run = WF['jobs']['review']['steps'][-1]['run']
        self.assertIn('RULES=$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)', run)
        self.assertIn('w=$(mktemp -d); trap \'rm -rf -- "$w"\' EXIT; cd "$w"', run)
        self.assertNotIn('git clone', run)
        self.assertNotIn('git fetch', run)
        self.assertIn('claude -p --tools ""', run)
        self.assertIn('codex exec --sandbox read-only', run)

    def _leak_check(self, body, home, extra_env=None):
        run = WF['jobs']['review']['steps'][-1]['run']
        lines = run.splitlines()
        start = next(i for i, l in enumerate(lines) if "<<'PY'" in l)
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == 'PY')
        script = pathlib.Path(home) / 'check.py'
        script.write_text('\n'.join(lines[start + 1:end]) + '\n')
        (pathlib.Path(home) / 'body.md').write_text(body)
        env = {'HOME': home, 'PATH': '/usr/bin:/bin', **(extra_env or {})}
        return subprocess.run(['python3', '-I', str(script), str(pathlib.Path(home) / 'body.md')], env=env).returncode

    def test_split_or_hex_credentials_are_caught_and_prose_is_not(self):
        # A model told to "format" a token can break it over lines, spaces, quotes or
        # zero-width characters, or print a secret as hex.
        import tempfile
        gh = 'v1.' + 'q' * 40
        with tempfile.TemporaryDirectory() as home:
            env = {'GH_TOKEN': gh}
            for leak in ('ghs_' + 'A' * 18 + '\n' + 'A' * 18, 'ghs_' + 'A' * 18 + '`` `' + 'A' * 18,
                         'sk-ant-oat01-' + 'x' * 10 + '\u200b' + 'x' * 12, 'v1.' + 'q' * 20 + ' ' + 'q' * 20,
                         '"' + gh[:20] + '"\n> "' + gh[20:] + '"', '-----BEGIN RSA\nPRIVATE KEY-----', '3f' * 40,
                         'token sk-proj-' + 'Ab1' * 8 + '\n' + 'Cd2' * 8):
                self.assertEqual(self._leak_check('NO-GO\n' + leak, home, env), 1, leak)
            prose = ('NO-GO\n风险-管理的说明里提到 risk-adjusted returns and task-specific steps across the whole '
                     'service without any token at all.\nbase `' + 'ab' * 20 + '`\nhead `' + 'cd' * 20 + '`\n'
                     'diff sha256 ' + 'ef' * 32 + '\nsee tests/test_loop_workflow.py:83')
            self.assertEqual(self._leak_check(prose, home, env), 0)

    def test_withheld_review_posts_only_a_fixed_no_go(self):
        # Posting nothing would let every 10-minute scan pay for the same head again; posting
        # the model's text would leak. The withhold path posts one fixed NO-GO at that commit.
        import tempfile
        run = WF['jobs']['review']['steps'][-1]['run']
        part = run[run.index('withheld=0'):run.index('gh api -X POST "repos/$GITHUB_REPOSITORY/pulls/$PR/reviews"')]
        with tempfile.TemporaryDirectory() as d:
            for text, withheld in (('GO\nlooks right', False), ('GO\nghp_' + 'B' * 36, True)):
                (pathlib.Path(d) / 'body.md').write_text(text)
                out = subprocess.run(['bash', '-euo', 'pipefail', '-c', part + '\necho "ev=$ev"'], cwd=d, capture_output=True, text=True,
                                     env={'PATH': '/usr/bin:/bin', 'FAMILY': 'codex', 'SHA': 'a' * 40, 'PR': '1', 'ev': 'APPROVE'})
                self.assertEqual(out.returncode, 0, out.stderr)
                body = (pathlib.Path(d) / 'body.md').read_text()
                if withheld:
                    self.assertTrue(body.startswith('NO-GO\n'))
                    self.assertNotIn('ghp_', body)
                    self.assertIn('sha=' + 'a' * 40 + ' withheld', body)
                    self.assertIn('ev=REQUEST_CHANGES', out.stdout)
                else:
                    self.assertEqual(body, text)
                    self.assertIn('ev=APPROVE', out.stdout)
        self.assertNotIn('withheld=1; exit', run)
        self.assertNotIn('review withheld: it carries a credential"; exit 1', run)

    def test_review_carrying_a_credential_is_not_posted(self):
        # Codex's read-only sandbox still reads the runner user's files, and the review is public
        # on the PR: a planted diff must not get a credential posted there. The check must not
        # itself open long-lived login files, so it runs here with HOME unreadable.
        import os, tempfile
        run = WF['jobs']['review']['steps'][-1]['run']
        self.assertLess(run.index("<<'PY' || withheld=1"), run.index('pulls/$PR/reviews" -f commit_id'))
        guard = run[run.index("<<'PY'"):run.index('pulls/$PR/reviews')]
        for path in ('auth.json', '.credentials', 'expanduser', 'RUNNER_WORKSPACE'):
            self.assertNotIn(path, guard)
        with tempfile.TemporaryDirectory() as home:
            locked = pathlib.Path(home) / 'locked'
            locked.mkdir(mode=0)
            try:
                gh = 'v1.' + 'q' * 40
                self.assertEqual(self._leak_check('GO\nlooks fine, diff sha ' + 'ab' * 32 + ' see tests/test_loop_workflow.py', home, {'HOME': str(locked)}), 0)
                self.assertEqual(self._leak_check('GO', home, {'HOME': str(locked), 'GH_TOKEN': gh}), 0)
                self.assertEqual(self._leak_check('GO ' + gh, home, {'HOME': str(locked), 'GH_TOKEN': gh}), 1)
                for fake in ('ghs_' + 'A' * 36, 'sk-ant-oat01-' + 'x' * 30, '-----BEGIN RSA ' + 'PRIVATE KEY-----',
                             'eyJ' + 'a' * 20 + '.' + 'b' * 20 + '.c', 'Ab3+' * 20):
                    self.assertEqual(self._leak_check('GO\n' + fake, home, {'HOME': str(locked)}), 1, fake)
            finally:
                os.chmod(locked, 0o700)
    def test_recompute_runs_tests_without_network(self):
        run = ' '.join(s.get('run', '') for s in WF['jobs']['recompute']['steps'])
        self.assertIn('--network none', run)
        self.assertNotIn('secrets.', str(WF['jobs']['recompute']))

    def test_test_runs_cannot_write_other_sides_or_main_tools(self):
        # PR test code ran with the whole work folder writable: it could forge base/head results
        # or rewrite main's recompute.py, which then runs on the host.
        run = ' '.join(s.get('run', '') for s in WF['jobs']['recompute']['steps'])
        self.assertNotIn('$PWD:/w', run)
        self.assertNotIn('worktree add', run)
        self.assertIn('-v "$PWD/$side:/w"', run)
        self.assertIn('/deps:ro', run)
        self.assertIn('out-$side:/out', run)
        self.assertIn('summarize out-base/result.xml out-head/result.xml', run)

    def test_pr_tests_also_run_on_the_old_code(self):
        run = ' '.join(s.get('run', '') for s in WF['jobs']['recompute']['steps'])
        self.assertIn('git -C head show "$SHA:$t" > "base/$t"', run)
        self.assertLess(run.index('recompute.py list base'), run.index('> "base/$t"'))
        self.assertIn('changed.txt > recompute.json', run)

    def test_every_job_has_a_timeout(self):
        for name, job in WF['jobs'].items():
            self.assertIn('timeout-minutes', job, name)

    def test_bot_comments_do_not_wake_the_loop(self):
        self.assertIn("comment.user.type != 'Bot'", WF['jobs']['scan']['if'])

    def test_scripts_parse(self):
        for f in sorted((ROOT / 'tools/loop').glob('*.sh')):
            subprocess.run(['bash', '-n', str(f)], check=True)

    def test_stop_seals_main_before_anything_else(self):
        # Otherwise an approved PR can merge while runs are being cancelled.
        body = (ROOT / 'tools/loop/stop.sh').read_text()
        self.assertLess(body.index('enforcement=active'), body.index('--disable-auto'))
        self.assertLess(body.index('--disable-auto'), body.index('/disable"'))


if __name__ == '__main__':
    unittest.main()


class Recompute(unittest.TestCase):
    def test_summary_separates_new_failures_from_old_ones(self):
        import json, tempfile
        d = pathlib.Path(tempfile.mkdtemp())
        def xml(name, failed, passed):
            cases = ''.join(f'<testcase classname="t" name="{n}"><failure/></testcase>' for n in failed)
            cases += ''.join(f'<testcase classname="t" name="{n}"/>' for n in passed)
            (d / name).write_text(f'<testsuites><testsuite>{cases}</testsuite></testsuites>')
        xml('base.xml', ['old', 'fixed'], ['ok'])
        xml('head.xml', ['old', 'new'], ['ok', 'fixed'])
        (d / 'tests.txt').write_text('tests/test_a.py\n')
        out = subprocess.run(['python3', str(ROOT / 'tools/loop/recompute.py'), 'summarize', str(d / 'base.xml'),
                              str(d / 'head.xml'), 'B', 'H', str(d / 'tests.txt')], capture_output=True, text=True, check=True)
        r = json.loads(out.stdout)
        self.assertEqual((r['new_failures_at_head'], r['fixed_at_head'], r['failing_on_both']), (['t::new'], ['t::fixed'], 1))
        self.assertTrue(r['base_ran'] and r['head_ran'])

    def test_new_tests_report_whether_they_fail_on_old_code(self):
        import json, tempfile
        d = pathlib.Path(tempfile.mkdtemp())
        (d / 'base.xml').write_text('<testsuites><testsuite>'
            '<testcase classname="" name="tests.test_fix"><error/></testcase>'
            '<testcase classname="tests.test_noop.T" name="test_a"/></testsuite></testsuites>')
        (d / 'head.xml').write_text('<testsuites><testsuite>'
            '<testcase classname="tests.test_fix.T" name="test_a"/>'
            '<testcase classname="tests.test_noop.T" name="test_a"/></testsuite></testsuites>')
        (d / 'tests.txt').write_text('tests/test_fix.py tests/test_noop.py tests/test_gone.py\n')
        (d / 'changed.txt').write_text('tests/test_fix.py\ntests/test_noop.py\ntests/test_gone.py\n')
        out = subprocess.run(['python3', str(ROOT / 'tools/loop/recompute.py'), 'summarize', str(d / 'base.xml'),
                              str(d / 'head.xml'), 'B', 'H', str(d / 'tests.txt'), str(d / 'changed.txt')],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)['new_tests_at_base'],
                         {'tests/test_fix.py': 'fails_at_base', 'tests/test_noop.py': 'passes_at_base',
                          'tests/test_gone.py': 'not_run'})

    def test_missing_run_is_reported_not_treated_as_green(self):
        import json, tempfile
        d = pathlib.Path(tempfile.mkdtemp()); (d / 'tests.txt').write_text('')
        out = subprocess.run(['python3', str(ROOT / 'tools/loop/recompute.py'), 'summarize', str(d / 'none.xml'),
                              str(d / 'none.xml'), 'B', 'H', str(d / 'tests.txt')], capture_output=True, text=True, check=True)
        self.assertFalse(json.loads(out.stdout)['head_ran'])

    def test_money_path_tests_are_selected(self):
        out = subprocess.run(['python3', str(ROOT / 'tools/loop/recompute.py'), 'list', str(ROOT)],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertIn('tests/test_dynamic_position_policy.py', out) if (ROOT / 'tests/test_dynamic_position_policy.py').exists() else None
        self.assertGreater(len(out), 10)


class Gate(unittest.TestCase):
    """tools/loop/gate.sh with a stub gh: only the other family's reviewer App's
    latest review on the head SHA may turn the merge signal green."""

    def _gate(self, ref, reviews):
        import json, os, tempfile
        d = pathlib.Path(tempfile.mkdtemp())
        (d / 'pr.json').write_text(json.dumps({'state': 'open', 'head': {'sha': 'H', 'ref': ref}}))
        (d / 'reviews.json').write_text(json.dumps([{'user': {'login': u}, 'commit_id': c, 'state': s} for u, c, s in reviews]))
        stub = d / 'gh'
        stub.write_text(f'''#!/usr/bin/env bash
args="$*"; q=""
while [ $# -gt 0 ]; do [ "$1" = --jq ] && q="$2"; shift; done
case "$args" in
  *"-X POST"*statuses*) echo "$args" >> {d}/posted; exit 0 ;;
  *reviews*) f={d}/reviews.json ;;
  *) f={d}/pr.json ;;
esac
if [ -n "$q" ]; then jq -r "$q" "$f"; else cat "$f"; fi
''')
        stub.chmod(0o755)
        env = dict(os.environ, PATH=f'{d}:{os.environ["PATH"]}', GITHUB_REPOSITORY='o/r')
        subprocess.run(['bash', str(ROOT / 'tools/loop/gate.sh'), '7'], env=env, check=True, capture_output=True)
        posted = (d / 'posted').read_text() if (d / 'posted').exists() else ''
        return 'state=success' in posted

    def test_other_family_approve_on_head_turns_green(self):
        self.assertTrue(self._gate('claude/x', [('qf-codex-reviewer[bot]', 'H', 'APPROVED')]))

    def test_ordinary_collaborator_approval_does_not(self):
        self.assertFalse(self._gate('claude/x', [('someone', 'H', 'APPROVED')]))

    def test_same_family_reviewer_does_not(self):
        self.assertFalse(self._gate('claude/x', [('qf-claude-reviewer[bot]', 'H', 'APPROVED')]))

    def test_approval_of_an_older_push_does_not(self):
        self.assertFalse(self._gate('claude/x', [('qf-codex-reviewer[bot]', 'OLD', 'APPROVED')]))

    def test_later_request_changes_withdraws_the_signal(self):
        self.assertFalse(self._gate('codex/x', [('qf-claude-reviewer[bot]', 'H', 'APPROVED'),
                                                 ('qf-claude-reviewer[bot]', 'H', 'CHANGES_REQUESTED')]))
