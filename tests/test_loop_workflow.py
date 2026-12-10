"""Invariants of the continuous loop workflow (docs/CONTINUOUS_LOOP.md v4).

Each check names the loss it prevents.
"""
import pathlib
import subprocess
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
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

    def test_only_hosted_jobs_write_the_merge_signal(self):
        writers = [n for n, j in WF['jobs'].items() if j.get('permissions', {}).get('statuses') == 'write']
        self.assertEqual(sorted(writers), ['gate', 'scan'])
        for n in writers:
            self.assertEqual(WF['jobs'][n]['runs-on'], 'ubuntu-latest')

    def test_reviewer_never_checks_out_pr_code(self):
        steps = WF['jobs']['review']['steps']
        self.assertFalse([s for s in steps if 'checkout' in str(s.get('uses', ''))])

    def test_recompute_runs_tests_without_network(self):
        run = ' '.join(s.get('run', '') for s in WF['jobs']['recompute']['steps'])
        self.assertIn('--network none', run)
        self.assertNotIn('secrets.', str(WF['jobs']['recompute']))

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
