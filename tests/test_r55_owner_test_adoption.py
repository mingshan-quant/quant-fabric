"""Exact external Owner TEST authorization; inert Git fixtures, no model or deploy."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('owner_test_gate', ROOT/'tools/r53_review_receipt_gate.py')
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
ENV_KEYS = ('R55_TEST_AUTHORIZED_HEAD', 'R55_TEST_OWNER_AUTHORIZATION_SHA256',
            'BASE_REPOSITORY', 'EXPECTED_BASE')


class OwnerTestAdoption(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.repo = Path(self.temporary.name)/'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'Synthetic Owner TEST fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (self.repo/'README.md').write_text('inert base\n')
        self.base = self.commit()
        self.policy = json.loads((ROOT/g.OWNER_TEST_POLICY_PATH).read_bytes())
        self.put(g.OWNER_TEST_SOURCE_PATH, (ROOT/g.OWNER_TEST_SOURCE_PATH).read_bytes())
        self.put(g.OWNER_TEST_POLICY_PATH, g.canon(self.policy))
        self.head = self.commit()
        self.pin = g.sha(Path(g.__file__).read_bytes())

    def git(self, *args):
        result = subprocess.run(['git', '-C', str(self.repo), *args],
                                capture_output=True, check=True,
                                env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull,
                                         GIT_CONFIG_NOSYSTEM='1'))
        return result.stdout.decode().strip()

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'Synthetic inert fixture')
        return self.git('rev-parse', 'HEAD')

    def put(self, name, raw):
        path = self.repo/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def environment(self, **overrides):
        env = dict(os.environ)
        for key in ENV_KEYS:
            env.pop(key, None)
        env.update(R55_TEST_AUTHORIZED_HEAD=self.head,
                   R55_TEST_OWNER_AUTHORIZATION_SHA256=g.OWNER_TEST_SOURCE_SHA,
                   BASE_REPOSITORY=g.OWNER_TEST_REPOSITORY,
                   EXPECTED_BASE=self.base)
        env.update(overrides)
        return env

    def checked(self, base=None, head='HEAD', artifact=None):
        return g.verify_tiers(self.repo, self.pin, head, base or self.base, artifact)

    def cli(self, mode, env, extra=(), pin=None):
        return subprocess.run([sys.executable, '-I', '-B', '-S', g.__file__, mode,
            '--repo', str(self.repo), '--head', self.head, '--expected-base', self.base,
            '--trusted-checker-sha256', pin or self.pin, *extra],
            capture_output=True, env=env)

    def test_all_three_modes_no_test_debt_and_no_fake_review(self):
        for mode in ('verify', 'verify-tiers', 'verify-release'):
            with self.subTest(mode=mode):
                result = self.cli(mode, self.environment())
                self.assertEqual(result.returncode, 0, result.stderr+result.stdout)
                value = json.loads(result.stdout)
                self.assertEqual(value['state'], 'OWNER_AUTHORIZED_TEST_NO_REVIEW_REQUIRED')
                self.assertEqual(value['head'], self.head)
                self.assertEqual(value['review_debt'], 'NONE_OWNER_B_STOPPED_TEST_BACKFILL')
                self.assertIsNone(value['model'])
                self.assertFalse(value['artifact_verified'])
                self.assertFalse(value['actual_runtime_live_off_verified'])
                self.assertFalse(value['business_acceptance'])
                self.assertTrue(value['not_a_Claude_GO'])

    def test_checked_in_policy_cannot_enable_it_without_external_head(self):
        env = self.environment(R55_TEST_AUTHORIZED_HEAD='')
        with patch.dict(os.environ, env, clear=True):
            self.assertIsNone(g.owner_test_authorization(self.repo, 'HEAD', self.base))
        result = self.cli('verify-release', env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('RELEASE_PRIVATE_INPUTS_REQUIRED', result.stdout.decode())
        result = self.cli('verify-tiers', env)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)['state'], 'CI_ONLY_VERIFIED')

    def test_external_literal_hash_and_repository_are_required(self):
        cases = [('R55_TEST_AUTHORIZED_HEAD', 'main'),
                 ('R55_TEST_AUTHORIZED_HEAD', '0'*40),
                 ('R55_TEST_OWNER_AUTHORIZATION_SHA256', ''),
                 ('R55_TEST_OWNER_AUTHORIZATION_SHA256', '0'*64),
                 ('BASE_REPOSITORY', 'other/repo')]
        for key, value in cases:
            with self.subTest(key=key, value=value), patch.dict(
                    os.environ, self.environment(**{key: value}), clear=True):
                with self.assertRaises(g.Refused):
                    self.checked()

    def test_exact_checked_out_head_cannot_be_reused_for_later_source(self):
        old = self.head
        self.put('README.md', b'new later source\n')
        later = self.commit()
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'OWNER_TEST_EXACT_AUTHORIZED_HEAD'):
                self.checked(head=old)
        self.assertNotEqual(later, old)

    def test_external_expected_base_is_literal_matching_and_ancestor(self):
        with patch.dict(os.environ, self.environment(), clear=True):
            for base in ('HEAD', self.head):
                with self.subTest(base=base), self.assertRaises(g.Refused):
                    self.checked(base=base)
        tree = self.git('rev-parse', 'HEAD^{tree}')
        unrelated = self.git('commit-tree', tree, '-m', 'Unrelated inert root')
        with patch.dict(os.environ, self.environment(EXPECTED_BASE=unrelated), clear=True):
            with self.assertRaises(g.Refused):
                self.checked(base=unrelated)

    def test_money_scope_review_debt_and_policy_shape_cannot_change(self):
        original = dict(self.policy)
        for key, value in [('live_enabled', True), ('live_enabled', 0), ('scope', 'LIVE'),
                           ('repository', 'other/repo'), ('claude_review', 'NOT_REQUIRED'),
                           ('owner_source', 'other.md'), ('owner_sha256', '0'*64),
                           ('extra', 'unexpected')]:
            changed = dict(original, **{key: value})
            self.put(g.OWNER_TEST_POLICY_PATH, g.canon(changed))
            self.head = self.commit()
            with self.subTest(key=key, value=value), patch.dict(
                    os.environ, self.environment(), clear=True):
                with self.assertRaisesRegex(g.Refused, 'OWNER_TEST_FIXED_TEST_POLICY'):
                    self.checked()
        self.put(g.OWNER_TEST_POLICY_PATH, json.dumps(original, indent=2).encode())
        self.head = self.commit()
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'OWNER_TEST_FIXED_TEST_POLICY'):
                self.checked()

    def test_owner_original_and_regular_tracked_files_are_bound(self):
        path = self.repo/g.OWNER_TEST_SOURCE_PATH
        original = path.read_bytes()
        path.write_bytes(original+b'changed source\n')
        self.head = self.commit()
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'OWNER_TEST_ORIGINAL_SOURCE_HASH'):
                self.checked()
        path.unlink()
        target = self.repo/'other.md'
        target.write_bytes(original)
        path.symlink_to(target.name)
        self.head = self.commit()
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'OWNER_TEST_TRACKED_REGULAR_SOURCE'):
                self.checked()

    def test_dirty_untracked_and_hidden_index_cannot_claim_fixed_source(self):
        self.put('README.md', b'dirty\n')
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'DIRTY_TRACKED_SOURCE'):
                self.checked()
        self.git('checkout', '--', 'README.md')
        self.put('untracked.txt', b'not declared\n')
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'UNTRACKED_SOURCE'):
                self.checked()
        (self.repo/'untracked.txt').unlink()
        self.git('update-index', '--assume-unchanged', 'README.md')
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'HIDDEN_INDEX_WORKTREE_FLAGS'):
                self.checked()

    def test_external_checker_pin_and_artifact_verification_stay_separate(self):
        result = self.cli('verify-tiers', self.environment(), pin='0'*64)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('EXTERNAL_FROZEN_CHECKER_PIN', result.stdout.decode())
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(g.Refused, 'OWNER_TEST_ARTIFACT_REQUIRES_SEPARATE_FIXED_MANIFEST_CHECK'):
                self.checked(artifact=self.repo)

    def test_real_workflow_only_uses_external_variables_and_runs_this_suite(self):
        workflow=(ROOT/'.github/workflows/r53-review-receipt.yml').read_text()
        for name in ('R55_TEST_AUTHORIZED_HEAD', 'R55_TEST_OWNER_AUTHORIZATION_SHA256'):
            self.assertIn(name+': ${{ vars.'+name+' }}',workflow)
        entry=(ROOT/'.github/workflows/entry-contract.yml').read_text()
        self.assertIn("      - 'tests/test_r55_owner_test_adoption.py'",entry)
        commands=[line.strip() for line in entry.splitlines()
                  if line.strip().startswith('python3 ') and 'tests/test_r55_owner_test_adoption.py' in line]
        self.assertEqual(commands,['python3 -I -B -S tests/test_r55_owner_test_adoption.py -v'])


if __name__ == '__main__':
    unittest.main()
