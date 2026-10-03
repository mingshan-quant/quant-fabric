"""Offline custody failure families. No network, production imports or signatures."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import os
import time
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location('hub_delivery', Path(__file__).parents[1]/'tools/hub_github_delivery.py')
d = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(d)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root/'repo'
        self.repo.mkdir()
        self.command('init', '-q')
        self.command('config', 'user.name', 'Fixture')
        self.command('config', 'user.email', 'fixture@example.invalid')
        self.source_file = self.repo/'tools/example.py'
        self.source_file.parent.mkdir()
        self.source_file.write_text("raise RuntimeError('MUST_NOT_EXECUTE')\n")
        self.command('add', '.')
        self.command('commit', '-qm', 'code')
        self.source = self.command('rev-parse', 'HEAD').strip()
        self.manifest = {'schema': d.SCHEMAS[1], 'repository': d.REPO, 'repository_id': d.REPO_ID,
                         'task_id': 'fixture-1', 'scope': 'engineering_custody_only', 'production_execution': False,
                         'commit': self.source, 'tree': self.command('rev-parse', 'HEAD^{tree}').strip(),
                         'files': [{'path': 'tools/example.py', 'sha256': d.digest(self.source_file.read_bytes()),
                                    'size_bytes': self.source_file.stat().st_size}]}
        self.commit_manifest()
        self.git = d.Git(self.repo/'.git')
        self.state = self.root/'state'
        self.reports = self.root/'reports'

    def command(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], text=True, stderr=subprocess.DEVNULL)

    def commit_manifest(self):
        target = self.repo/'evidence/packet.json'
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(d.encode(self.manifest))
        self.command('add', '.')
        self.command('commit', '-qm', 'manifest', '--allow-empty')
        self.doc = {'schema': 'quant-fabric/github-delivery-request/1', 'repository': d.REPO,
                    'repository_id': d.REPO_ID, 'task_id': 'fixture-1', 'branch': 'codex/cloud-engineering-step4',
                    'commit': self.command('rev-parse', 'HEAD').strip(), 'manifest_path': 'evidence/packet.json',
                    'manifest_sha256': d.digest(target.read_bytes()), 'scope': 'engineering_custody_only',
                    'production_execution': False}

    def test_stage_and_restart_exact_receipt(self):
        first = d.stage(self.git, self.doc, self.state, self.reports)
        second = d.stage(self.git, self.doc, self.state, self.reports)
        self.assertEqual(first, second)
        self.assertFalse(first['independent_acceptance'])
        self.assertFalse(first['production_execution'])
        self.assertFalse(first['economic_evidence_created'])
        attachment = json.loads(next(self.reports.glob('*/manifest.json')).read_text())
        self.assertEqual(attachment['registry_role'], 'PACKAGE_MANIFEST_DEPENDENCY')

    def test_divergent_branches_can_replace_only_disposable_tracking_ref(self):
        base = self.command('rev-parse', 'HEAD').strip()
        self.command('checkout', '-qb', 'codex/source-a')
        self.source_file.write_text("raise RuntimeError('A_MUST_NOT_EXECUTE')\n")
        self.command('commit', '-qam', 'source A')
        a = self.command('rev-parse', 'HEAD').strip()
        self.command('checkout', '-qb', 'codex/source-b', base)
        self.source_file.write_text("raise RuntimeError('B_MUST_NOT_EXECUTE')\n")
        self.command('commit', '-qam', 'source B')
        b = self.command('rev-parse', 'HEAD').strip()
        cache = self.root/'isolated-cache.git'
        subprocess.run(['git', 'init', '--bare', '-q', str(cache)], check=True)
        def fetch(refspec):
            return subprocess.run(['git', '--git-dir', str(cache), 'fetch', '--no-tags',
                                   str(self.repo), refspec], capture_output=True)
        def head():
            return subprocess.check_output(['git', '--git-dir', str(cache), 'rev-parse',
                                            'refs/remotes/delivery'], text=True).strip()
        before = self.command('show-ref', '--heads')
        self.assertEqual(fetch(d.delivery_refspec('codex/source-a')).returncode, 0)
        self.assertEqual(head(), a)
        self.assertNotEqual(fetch('refs/heads/codex/source-b:refs/remotes/delivery').returncode, 0)
        self.assertEqual(head(), a)
        self.assertEqual(fetch(d.delivery_refspec('codex/source-b')).returncode, 0)
        self.assertEqual(head(), b)
        self.assertEqual(fetch(d.delivery_refspec('codex/source-b')).returncode, 0)
        self.assertEqual(fetch(d.delivery_refspec('codex/source-a')).returncode, 0)
        self.assertEqual(head(), a)
        self.assertEqual(self.command('show-ref', '--heads'), before)
        with self.assertRaisesRegex(ValueError, 'INVALID_BRANCH'):
            d.delivery_refspec('codex/source-a:refs/heads/main')

    def test_request_failures(self):
        failures = [{'repository_id': 1400610610}, {'repository_id': True}, {'task_id': '../escape'},
                    {'branch': 'main'}, {'commit': 'HEAD'}, {'manifest_path': '../escape'},
                    {'scope': 'deploy'}, {'production_execution': True}, {'manifest_sha256': 'a'*63}]
        for patch in failures:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                d.request({**self.doc, **patch}, [self.doc['branch']])

    def test_valid_request(self):
        self.assertEqual(d.request(self.doc, [self.doc['branch']]), self.doc)

    def test_future_codex_branch_needs_no_mac_transport_or_policy_edit(self):
        future = {**self.doc, 'branch': 'codex/next-reviewed-engineering'}
        self.assertEqual(d.request(future, [], ['codex/']), future)
        with self.assertRaisesRegex(ValueError, 'INVALID_BRANCH_PREFIX_POLICY'):
            d.request(future, [], [''])

    def test_hash_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'MANIFEST_HASH'):
            d.stage(self.git, {**self.doc, 'manifest_sha256': '0'*64}, self.state, self.reports)

    def test_identity_conflict_retains_original(self):
        original = d.stage(self.git, self.doc, self.state, self.reports)
        self.command('commit', '-qm', 'evidence successor', '--allow-empty')
        changed = {**self.doc, 'commit': self.command('rev-parse', 'HEAD').strip()}
        with self.assertRaisesRegex(ValueError, 'TASK_IDENTITY_CONFLICT'):
            d.stage(self.git, changed, self.state, self.reports)
        self.assertEqual(len(list((self.state/'receipts').glob('*.json'))), 1)
        self.assertEqual(d.stage(self.git, self.doc, self.state, self.reports), original)

    def test_mutated_stage_fail_closed(self):
        receipt = d.stage(self.git, self.doc, self.state, self.reports)
        destination = self.state/'staged'/receipt['delivery_identity']
        (destination/'payload/tools/example.py').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'STAGED_BYTES_CHANGED'):
            d.stage(self.git, self.doc, self.state, self.reports)

    def test_extra_stage_file_fail_closed(self):
        receipt = d.stage(self.git, self.doc, self.state, self.reports)
        (self.state/'staged'/receipt['delivery_identity']/'extra').write_text('x')
        with self.assertRaisesRegex(ValueError, 'STAGED_FILE_SET_CHANGED'):
            d.stage(self.git, self.doc, self.state, self.reports)

    def test_receipt_cannot_be_mutated_to_accepted(self):
        receipt = d.stage(self.git, self.doc, self.state, self.reports)
        path = self.state/'receipts'/(receipt['delivery_identity']+'.json')
        path.write_bytes(d.encode({**receipt, 'independent_acceptance': True}))
        with self.assertRaisesRegex(ValueError, 'RECEIPT_CONFLICT'):
            d.stage(self.git, self.doc, self.state, self.reports)

    def test_symlink_fail_closed(self):
        receipt = d.stage(self.git, self.doc, self.state, self.reports)
        path = self.state/'staged'/receipt['delivery_identity']/'payload/tools/example.py'
        path.unlink()
        path.symlink_to(self.source_file)
        with self.assertRaisesRegex(ValueError, 'SYMLINK_PATH'):
            d.stage(self.git, self.doc, self.state, self.reports)

    def test_manifest_semantic_failures(self):
        for patch in ({'schema': 'unknown'}, {'task_id': 'other'}, {'repository_id': 3},
                      {'tree': '0'*40}, {'production_execution': True}, {'files': []},
                      {'commit': '0'*40}):
            with self.subTest(patch=patch):
                original = copy.deepcopy(self.manifest)
                self.manifest.update(patch)
                self.commit_manifest()
                with self.assertRaises(ValueError):
                    d.validate_packet(self.git, self.doc)
                self.manifest = original

    def test_duplicate_and_unsafe_entries(self):
        for name in ('../escape', '/tmp/escape', 'tools/.env', 'tools/x.key', 'tools//x', 'tools/../x'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                d.safe_path(name)
        self.manifest['files'] *= 2
        self.commit_manifest()
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_PATH'):
            d.validate_packet(self.git, self.doc)

    def test_authorized_candidate_path_is_custody_only(self):
        name = 'candidates/g1g2/' + ('bounded-scope/' * 15) + 'example.py'
        self.assertLessEqual(len(name), 250)
        self.assertEqual(d.safe_path(name), name)
        target = self.repo/name
        target.parent.mkdir(parents=True)
        target.write_text("raise RuntimeError('CANDIDATE_MUST_NOT_EXECUTE')\n")
        self.command('add', '.')
        self.command('commit', '-qm', 'candidate')
        self.manifest.update(commit=self.command('rev-parse', 'HEAD').strip(),
                             tree=self.command('rev-parse', 'HEAD^{tree}').strip(),
                             files=[{'path': name, 'sha256': d.digest(target.read_bytes()),
                                     'size_bytes': target.stat().st_size}])
        self.commit_manifest()
        first = d.stage(self.git, self.doc, self.state, self.reports)
        self.assertEqual(first, d.stage(self.git, self.doc, self.state, self.reports))
        for field in ('independent_acceptance', 'production_execution', 'economic_evidence_created'):
            self.assertFalse(first[field])

    def test_candidate_scope_does_not_admit_other_roots_or_secrets(self):
        for name in ('candidates/other/a.py', 'candidates/g1g2-other/a.py',
                     'candidates/g1g2/../a.py', 'candidates/g1g2//a.py',
                     'candidates/g1g2/.hidden/a.py', 'candidates/g1g2/secrets/a.json',
                     'candidates/g1g2/a.db', 'candidates/g1g2/a.pem',
                     'candidates/g1g2/' + 'a'*256 + '.py',
                     'candidates/g1g2/' + 'a/'*120 + 'a.py',
                     'candidates/g1g2/' + 'a/'*510 + 'a.py'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                d.safe_path(name)

    def test_newer_commit_cannot_silently_change_nested_packet(self):
        self.source_file.write_text('modified source')
        self.command('add', '.')
        self.command('commit', '-qm', 'mutation')
        doc = {**self.doc, 'commit': self.command('rev-parse', 'HEAD').strip()}
        with self.assertRaisesRegex(ValueError, 'FILE_HASH_MISMATCH'):
            d.validate_packet(self.git, doc)

    def test_json_duplicate_key(self):
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_JSON_KEY'):
            d.parse(b'{"commit":"one","commit":"two"}')

    def test_unsafe_git_mode(self):
        self.source_file.unlink()
        self.source_file.symlink_to('/etc/passwd')
        self.command('add', '.')
        self.command('commit', '-qm', 'symlink')
        doc = {**self.doc, 'commit': self.command('rev-parse', 'HEAD').strip()}
        with self.assertRaisesRegex(ValueError, 'UNSAFE_GIT_MODE'):
            d.validate_packet(self.git, doc)

    def test_lock_prevents_duplicate_concurrent_cycle(self):
        with d.locked(self.state), self.assertRaisesRegex(ValueError, 'RECEIVER_BUSY'):
            with d.locked(self.state):
                pass

    def test_disabled_and_timeout(self):
        with self.assertRaisesRegex(ValueError, 'RECEIVER_DISABLED'):
            d.run({'schema': 'quant-fabric/hub-github-receiver-config/1', 'enabled': False})
        git = d.Git(self.repo/'.git', deadline=0.001)
        with self.assertRaisesRegex(ValueError, 'CYCLE_TIMEOUT'):
            git.run('status')

    def test_feedback_replay_no_push_and_conflict(self):
        receipt = d.stage(self.git, self.doc, self.state, self.reports)
        parent = 'a'*40
        calls = []
        class FakeGit:
            def run(self, *args, **kwargs):
                calls.append(args)
                if args[0] == 'ls-remote':
                    return 0, (parent+' refs/heads/'+d.FEEDBACK+'\n').encode()
                if args[0] == 'show':
                    return 0, d.encode(receipt)
                return 0, b''
        self.assertEqual(d.publish(FakeGit(), receipt, self.state), parent)
        self.assertFalse(any(call[0] == 'push' for call in calls))
        with self.assertRaisesRegex(ValueError, 'FEEDBACK_IDENTITY_CONFLICT'):
            d.publish(FakeGit(), {**receipt, 'status': 'FAKE_ACCEPTED'}, self.state)

    def test_remote_success_local_receipt_loss_recovers_original_timestamp(self):
        original = d.stage(self.git, self.doc, self.state, self.reports)
        receipt_path = self.state/'receipts'/(original['delivery_identity']+'.json')
        receipt_path.unlink()
        replacement = d.stage(self.git, self.doc, self.state, self.reports)
        class RemoteSuccess:
            def run(self, *args, **kwargs):
                if args[0] == 'ls-remote':
                    return 0, b'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa refs/heads/codex/hub-receipts\n'
                if args[0] == 'show':
                    return 0, d.encode(original)
                return 0, b''
        d.publish(RemoteSuccess(), replacement, self.state)
        self.assertEqual(json.loads(receipt_path.read_text()), original)
        self.assertEqual(d.stage(self.git, self.doc, self.state, self.reports), original)
        self.assertTrue((self.state/'published'/(original['delivery_identity']+'.json')).is_file())

    def test_git_environment_and_cache_rewrite_rejected(self):
        env = d.clean_git_env({'PATH': '/bin', 'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'url.evil.insteadOf',
                               'GIT_CONFIG_VALUE_0': d.REMOTE, 'GIT_SSH_COMMAND': 'evil', 'SSH_ASKPASS': 'evil'})
        self.assertEqual(env, {'PATH': '/bin'})
        cache = self.root/'cache.git'
        cache.mkdir()
        (cache/'config').write_text('[core]\n bare=true\n[url "evil"]\n insteadOf=ssh://\n')
        with self.assertRaisesRegex(ValueError, 'CACHE_CONFIG_NOT_CONTROLLED'):
            d.cache_config_guard(cache)

    def test_hard_cache_limit(self):
        cache = self.root/'cache'
        cache.mkdir()
        with (cache/'oversized').open('wb') as out:
            out.truncate(d.CACHE_LIMIT+1)
        with self.assertRaisesRegex(ValueError, 'CACHE_SIZE_LIMIT'):
            d.cache_bytes(cache)

    def test_output_limit_and_descendant_timeout_cleanup(self):
        with self.assertRaisesRegex(ValueError, 'GIT_OUTPUT_LIMIT'):
            d.bounded_process([sys.executable, '-c', 'print("x"*2000)'], os.environ, 2, 20)
        marker = self.root/'late-write'
        child = 'import time,pathlib;time.sleep(0.8);pathlib.Path('+repr(str(marker))+').write_text("orphan")'
        parent = 'import subprocess,time;subprocess.Popen(['+repr(sys.executable)+',"-c",'+repr(child)+']);time.sleep(20)'
        with self.assertRaisesRegex(ValueError, 'CYCLE_TIMEOUT'):
            d.bounded_process([sys.executable, '-c', parent], os.environ, 0.15, 1024)
        time.sleep(0.9)
        self.assertFalse(marker.exists())

    def test_nested_receiver_git_group_timeout_has_no_late_write(self):
        marker = self.root/'nested-late-write'
        child = 'import time,pathlib;time.sleep(0.8);pathlib.Path('+repr(str(marker))+').write_text("orphan")'
        git_child = 'import subprocess,time;subprocess.Popen(['+repr(sys.executable)+',"-c",'+repr(child)+']);time.sleep(20)'
        receiver = ('import importlib.util,os; s=importlib.util.spec_from_file_location("d",'+repr(SPEC.origin)+');'
                    'd=importlib.util.module_from_spec(s);s.loader.exec_module(d);'
                    'd.bounded_process(['+repr(sys.executable)+',"-c",'+repr(git_child)+'],os.environ,20,1024,private_group=False)')
        with self.assertRaisesRegex(ValueError, 'CYCLE_TIMEOUT'):
            d.bounded_process([sys.executable, '-c', receiver], os.environ, 0.15, 1024)
        time.sleep(0.9)
        self.assertFalse(marker.exists())


if __name__ == '__main__':
    unittest.main()
