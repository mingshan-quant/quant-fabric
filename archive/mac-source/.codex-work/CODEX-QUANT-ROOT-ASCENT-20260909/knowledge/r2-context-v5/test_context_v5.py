"""Real local projection functions and pinned provenance; no remote tools."""
import ast
import copy
from decimal import Decimal
import difflib
import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
KNOWLEDGE = HERE.parent
MISSION = KNOWLEDGE.parent
OLD = KNOWLEDGE / 'r2-context-update/candidate/observer_knowledge_projection.py'
CANDIDATE = HERE / 'candidate/observer_knowledge_projection.py'
BASE_SHA = 'e8e501252463ebee4b21602b3801d328262ffe2c88a70234ad0848f55366def9'
V5 = '20260909-owner-authority-and-automation-deleted-v5'
R2_SHA = '075d243f11ee4b1c5315c32c7a08e82bd0afa3ec1c91d63c1b00a3fade3844bd'
RECOMPUTE_SHA = '49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733'
S1_SHA = '3dd7f1243b9b8b885e4e9150d2a75cb47f38fa91b9d9158c828e8c5efd8e656d'
INPUTS = {
    'knowledge/r2-received/R2.txt': R2_SHA,
    'knowledge/r2-received/00_START_HERE.md': '4d098002898a192db37a1e2f75539ccc16f9383758fb7d63362d08086cfa4af4',
    'knowledge/r2-received/receipt.json': 'aa7d448088ee3b1a4a251adfedab56c358de515848be8c45862be95422ccfc45',
    'research/v7-economic-recompute/EVIDENCE.json': RECOMPUTE_SHA,
    'research/v7-native.zip': '0f11f202340f5022befa78f4da88c77ed3b5a0264425c26bde71cb3170157001',
    'research/v7-result.json': '1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c',
    'closure_S1_manifest.json': S1_SHA,
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


assert sha(OLD.read_bytes()) == BASE_SHA, 'PREIMAGE_REBASE_REQUIRED'
sys.path.insert(0, str(HERE / 'candidate'))
from qf_knowledge_publication import contract
sys.modules['publication_contract'] = contract
import observer_knowledge_projection as candidate
base = load('projection_v4_preimage', OLD)
original = load('pinned_original_tests', KNOWLEDGE / 'owner-role-correction/fixtures/test_original.py')
original.k, original.c, original.HERE = candidate, contract, HERE / 'candidate'


class ProjectionRegression(original.ProjectionTests):
    def test_real_shapes_and_main_engineering_history(self):
        p = self.project()
        self.assertEqual(p['payload']['program_state_status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')
        self.assertEqual(self.commit()['revision'], 2)
        raw = (self.out / 'latest_handoff.md').read_text()
        for phrase in ('RECEIVED_AND_READ', 'Hermes belongs to cloud-hub-01, not local-01',
                       '7 short trades', 'not independent positive expectancy',
                       'S1 remains NEW_UNREVIEWED', 'notification ACK != Acceptance',
                       'not the current queue'):
            self.assertIn(phrase, raw)
        self.assertNotIn('were not read', raw)
        self.assertEqual(contract.load_projection(self.out / 'publication.json')[0]['revision'], 2)

    def test_old_context_transaction_recovers_before_new_context(self):
        old = self.project()
        old['payload']['schema'] = 'quant-knowledge-status-projection/v1'
        for key in candidate.V2_KEYS:
            old['payload'].pop(key)
        old['payload']['main_context_version'] = '20260909-carry-pre-engine-failure-v1'
        old['semantic_sha256'] = candidate.semantic_sha(old['payload'])
        def fault(stage):
            if stage == 'after_document':
                raise RuntimeError('old renderer interrupted')
        with self.assertRaises(RuntimeError):
            candidate.commit_projection(self.out, old, fault)
        result = self.commit()
        self.assertTrue(result['recovered_transaction'])
        self.assertEqual(result['revision'], 3)
        self.assertIn('RECEIVED_AND_READ', (self.out / 'latest_handoff.md').read_text())
        self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')

    def test_v4_transaction_recovers_before_v5_for_every_boundary(self):
        for stage in ('after_journal', 'after_document', 'after_manifest', 'before_journal_remove'):
            with self.subTest(stage=stage):
                old = base.project_status(self.root, original.NOW)
                rev = candidate.current_publication(self.out)[1]['revision']
                def fault(actual):
                    if actual == stage:
                        raise RuntimeError('v4 interrupted')
                with self.assertRaises(RuntimeError):
                    base.commit_projection(self.out, old, fault)
                result = self.commit()
                self.assertTrue(result['recovered_transaction'])
                self.assertEqual(result['revision'], rev + 2)
                self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')
                self.assertNotIn('were not read', (self.out / 'latest_handoff.md').read_text())

    def test_only_context_changes_projection_payload(self):
        before = base.project_status(self.root, original.NOW)
        after = self.project()
        self.assertEqual(after['source_generated_at'], before['source_generated_at'])
        a, b = dict(before['payload']), dict(after['payload'])
        self.assertNotEqual(a.pop('main_context_version'), b.pop('main_context_version'))
        self.assertEqual(a, b)
        self.assertNotEqual(before['semantic_sha256'], after['semantic_sha256'])

    def test_old_history_renders_are_byte_identical(self):
        for context in base.MAIN_HISTORY:
            p = base.project_status(self.root, original.NOW)
            p['payload']['main_context_version'] = context
            p['semantic_sha256'] = base.semantic_sha(p['payload'])
            self.assertEqual(base.render(p, 11), candidate.render(p, 11))

    def test_registry_successor_is_not_a_static_v8_registration_claim(self):
        self.program['program_id'] = 'test-only-successor-v8'
        self.state['programs'][0]['program_id'] = self.program['program_id']
        self.save()
        p = self.project()
        self.assertEqual(p['payload']['program_id'], 'test-only-successor-v8')
        self.assertNotIn('v8', candidate.MAIN_HISTORY[V5])
        self.assertNotIn('17:07', candidate.MAIN_HISTORY[V5])

    def test_terminal_cache_never_becomes_economic_acceptance(self):
        for state in ('success', 'completed', 'failed', 'RECOVERY_UNKNOWN', 'WAIT_IN_FLIGHT'):
            self.state['programs'][0]['status'] = state
            self.save()
            p = self.project()
            self.assertEqual(p['payload']['economic_acceptance'], 'NOT_ASSERTED')
            self.assertEqual(p['payload']['worker_runtime_identity'], 'NOT_ASSERTED')
            self.assertFalse(p['payload']['canonical'])
            self.assertIn('RECOVERY_UNKNOWN means unknown', candidate.render(p, 2).decode())

    def test_r2_read_does_not_erase_unproven_other_consumers(self):
        raw = candidate.render(self.project(), 2).decode()
        for phrase in ('RECEIVED_AND_READ', 'proof of all downstream consumers',
                       'offline Google authorization remains unestablished',
                       'Full-account ChatGPT conversation auto-export is not established',
                       'No raw evidence or conversation archive is copied'):
            self.assertIn(phrase, raw)
        self.assertNotIn('sediment://', raw)
        self.assertNotIn('Codex ACK尚未观察', raw)

    def test_render_length_no_larger_than_deployed_context(self):
        old = base.render(base.project_status(self.root, original.NOW), 100)
        new = candidate.render(self.project(), 100)
        self.assertLessEqual(len(new), len(old))


class ContextBoundaryTests(unittest.TestCase):
    def test_exact_two_assignments_only(self):
        before, after = ast.parse(OLD.read_bytes()), ast.parse(CANDIDATE.read_bytes())
        index = next(i for i,n in enumerate(before.body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'STATES' for t in n.targets))
        added = after.body[index:index+2]
        self.assertEqual(len(after.body), len(before.body)+2)
        self.assertEqual(ast.unparse(added[0].targets[0]), 'CURRENT_MAIN_CONTEXT')
        self.assertEqual(ast.literal_eval(added[0].value), V5)
        self.assertEqual(ast.unparse(added[1].targets[0]), 'MAIN_HISTORY[CURRENT_MAIN_CONTEXT]')
        self.assertIsInstance(ast.literal_eval(added[1].value), str)
        after.body[index:index+2] = []
        self.assertEqual(ast.dump(before), ast.dump(after))

    def test_all_functions_imports_and_old_contexts_unchanged(self):
        for key, text in base.MAIN_HISTORY.items():
            self.assertEqual(candidate.MAIN_HISTORY[key], text)
        self.assertEqual(set(candidate.MAIN_HISTORY)-set(base.MAIN_HISTORY), {V5})
        kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)
        for kind in kinds:
            self.assertEqual([ast.dump(n) for n in ast.parse(OLD.read_bytes()).body if isinstance(n,kind)],
                             [ast.dump(n) for n in ast.parse(CANDIDATE.read_bytes()).body if isinstance(n,kind)])

    def test_real_local_provenance_pins(self):
        for relative, expected in INPUTS.items():
            with self.subTest(relative=relative):
                self.assertEqual(sha((MISSION/relative).read_bytes()), expected)

    def test_actual_receipt_not_fabricated_or_acceptance(self):
        receipt = json.loads((KNOWLEDGE/'r2-received/receipt.json').read_text())
        self.assertEqual(receipt['status'], 'RECEIVED_AND_READ')
        self.assertEqual(receipt['received_at'], '2026-09-09T16:31:50Z')
        self.assertEqual(receipt['r2']['sha256'], R2_SHA)
        self.assertEqual(receipt['r2']['bytes'], len((KNOWLEDGE/'r2-received/R2.txt').read_bytes()))
        self.assertEqual(receipt['companion']['sha256'], INPUTS['knowledge/r2-received/00_START_HERE.md'])
        self.assertFalse(receipt['independent_acceptance'])
        self.assertFalse(receipt['mission_complete'])
        self.assertIn('DeepSeek Harness; no Hermes', receipt['roles']['local01'])
        self.assertIn(R2_SHA, candidate.MAIN_HISTORY[V5])

    def test_seven_actual_development_trades_and_filtered_raw_scope(self):
        evidence = json.loads((MISSION/'research/v7-economic-recompute/EVIDENCE.json').read_text())
        self.assertEqual(len(evidence['trades']), 7)
        self.assertGreater(Decimal(evidence['totals']['net_after_slippage_native_anchor']), 0)
        self.assertFalse(evidence['formal_hermes_acceptance'])
        self.assertFalse(evidence['promotion_authorized'])
        self.assertFalse(evidence['original_full_native_zip']['locally_recomputed'])
        self.assertEqual(evidence['inputs']['capsule']['sha256'], INPUTS['research/v7-native.zip'])
        self.assertEqual(evidence['inputs']['summary']['sha256'], INPUTS['research/v7-result.json'])
        text = candidate.MAIN_HISTORY[V5]
        for phrase in ('7 short trades', 'thin exposed', 'not independent positive expectancy',
                       'not full original ZIP proof', RECOMPUTE_SHA):
            self.assertIn(phrase, text)

    def test_owner_roles_and_anti_error_semantics(self):
        text = candidate.MAIN_HISTORY[V5]
        for phrase in ('Hermes belongs to cloud-hub-01, not local-01', 'DeepSeek Harness',
                       'CodeBuddy is local emergency-only', 'normally off',
                       'not a production node', 'not a fresh liveness',
                       'Stale heartbeat is not proof of shutdown or network loss',
                       'not a new discovery', 'do not execute old instructions',
                       'no self-restart after Owner stop',
                       'Codex is Builder/delivery coordinator',
                       'Hermes is independent Acceptor/canonical acceptance role',
                       'Context grants no authorization; Owner controls stop/resume',
                       'Main reports R2 automation DELETED at Owner request 2026-09-09T17:59:26Z',
                       'no Codex scheduled next wake'):
            self.assertIn(phrase, text)
        self.assertNotIn('were not read', text)
        self.assertNotIn('connector unavailable', text)
        self.assertNotIn('Main owns Mission, acceptor and policy', text)
        self.assertNotIn('PAUSED', text)
        self.assertNotIn('native worker', text)
        self.assertNotIn('Tirith', text)

    def test_s1_remains_unreviewed_and_ack_is_not_acceptance(self):
        text = candidate.MAIN_HISTORY[V5]
        for phrase in ('S1 remains NEW_UNREVIEWED', 'not self-accepted', S1_SHA,
                       'exact identity-bound registry/receipt', 'notification ACK != Acceptance'):
            self.assertIn(phrase, text)
        self.assertNotIn('CANONICAL_ACCEPTED', text)

    def test_context_does_not_copy_raw_sources_or_claim_archive(self):
        text = candidate.MAIN_HISTORY[V5]
        self.assertTrue(text.isascii())
        self.assertNotIn('raw_reference', text)
        self.assertNotIn('Full-account export completed', text)
        self.assertNotIn('https://', text)
        self.assertLessEqual(len(text), len(base.MAIN_HISTORY[base.CURRENT_MAIN_CONTEXT]))

    def test_deployer_template_only_compiles_and_has_current_guards(self):
        text = (HERE/'deploy_context_template.py').read_text()
        compile(text, '<UNEXECUTED-template>', 'exec')
        self.assertIn(BASE_SHA, text)
        for phrase in ('source_cas', 'proof_cas', 'non_context_source_change',
                       'historical_context_removed_or_changed', 'preimage_behavior_mismatch',
                       'installed_behavior_mismatch', 'rollback_behavior_mismatch', 'LOCK_NB'):
            self.assertIn(phrase, text)
        self.assertNotIn('r2_read_not_claimed', text)


LOCAL_SUBPROCESSES = []


def within(path):
    return Path(path).absolute().is_relative_to(HERE)


def mutation_path(path, dir_fd=None):
    path = Path(path)
    if not path.is_absolute() and isinstance(dir_fd, int) and dir_fd >= 0:
        if sys.platform == 'darwin':
            raw = fcntl.fcntl(dir_fd, fcntl.F_GETPATH, b'\0' * 1024)
            parent = Path(os.fsdecode(raw.split(b'\0', 1)[0]))
        else:
            parent = Path(os.readlink('/proc/self/fd/' + str(dir_fd)))
        path = parent / path
    return path


def safety(event, args):
    if event.startswith('socket.') or event in ('os.system', 'os.posix_spawn'):
        raise RuntimeError('NETWORK_OR_SHELL_FORBIDDEN')
    if event == 'subprocess.Popen':
        executable, argv, cwd, _env = args
        assert executable == sys.executable and argv[1] == '-B', 'LOCAL_PYTHON_ONLY'
        if '--root' in argv:
            assert Path(argv[2]).resolve() == CANDIDATE.resolve()
            assert within(argv[argv.index('--root')+1]), 'CLI_ROOT_OUTSIDE_SCOPE'
        else:
            assert argv[2] == '-c' and within(argv[-1]) and Path(cwd).resolve() == CANDIDATE.parent
            assert 'os._exit(77)' in argv[3] and 'import observer_knowledge_projection as k' in argv[3]
        LOCAL_SUBPROCESSES.append('isolated_projection_test')
    if event == 'open' and not isinstance(args[0], int):
        path, mode, flags = args
        p = Path(path).absolute()
        assert not str(p).startswith('/opt/quant-fabric'), 'NO_HUB_PATH_ACCESS'
        assert p.name != '.env' and p.suffix != '.key', 'NO_SECRET_READ'
        if (mode and any(c in mode for c in 'wax+')) or (flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):
            assert within(p), 'WRITE_OUTSIDE_SCOPE'
    if event in ('os.remove', 'os.rmdir'):
        assert within(mutation_path(args[0], args[1])), 'MUTATION_OUTSIDE_SCOPE'
    if event in ('os.mkdir', 'os.chmod'):
        assert within(mutation_path(args[0], args[2])), 'MUTATION_OUTSIDE_SCOPE'
    if event in ('os.rename', 'os.replace'):
        assert within(args[0]) and within(args[1]), 'RENAME_OUTSIDE_SCOPE'
    if event == 'os.symlink':
        assert within(args[1]), 'SYMLINK_OUTSIDE_SCOPE'


def package(result):
    old, new = OLD.read_bytes(), CANDIDATE.read_bytes()
    delta = ''.join(difflib.unified_diff(old.decode().splitlines(True), new.decode().splitlines(True),
                                       fromfile='a/observer_knowledge_projection.py',
                                       tofile='b/observer_knowledge_projection.py'))
    (HERE/'candidate.patch').write_text(delta)
    recorded = json.loads((KNOWLEDGE/'owner-role-correction/deployment-receipt.json').read_text())['live']
    projection = {k:copy.deepcopy(recorded[k]) for k in ('payload','source_generated_at','semantic_sha256')}
    projection['payload']['main_context_version'] = base.CURRENT_MAIN_CONTEXT
    projection['semantic_sha256'] = base.semantic_sha(projection['payload'])
    old_render = base.render(projection, 100)
    projection['payload']['main_context_version'] = V5
    projection['semantic_sha256'] = candidate.semantic_sha(projection['payload'])
    new_render = candidate.render(projection, 100)
    (HERE/'offline-render-from-recorded-payload-v5.md').write_bytes(new_render)
    report = {'success':result.wasSuccessful(), 'tests_run':result.testsRun,
              'failures':len(result.failures), 'errors':len(result.errors), 'skipped':len(result.skipped),
              'scope':'LOCAL_ACTUAL_PROJECTION_FUNCTIONS_NOT_LIVE_PUBLICATION_OR_ACCEPTANCE',
              'preimage_sha256':BASE_SHA, 'candidate_sha256':sha(new), 'patch_sha256':sha(delta.encode()),
              'old_context_version':base.CURRENT_MAIN_CONTEXT, 'new_context_version':V5,
              'old_context_bytes':len(base.MAIN_HISTORY[base.CURRENT_MAIN_CONTEXT].encode()),
              'new_context_bytes':len(candidate.MAIN_HISTORY[V5].encode()),
              'old_render_bytes':len(old_render), 'new_render_bytes':len(new_render),
              'render_fixture_source':'owner-role-correction/deployment-receipt.json live payload at 16:05; not current registry',
              'all_functions_imports_and_previous_contexts_unchanged':True,
              'ast_delta':'TWO_CONTEXT_LITERAL_ASSIGNMENTS_ONLY',
              'authority_from_context':False,
              'automation_deletion_source':'MAIN_REPORTED_OWNER_REQUEST_2026-09-09T17:59:26Z',
              'codex_scheduled_next_wake_claimed':False,
              'input_pins':INPUTS, 'local_projection_subprocess_tests':len(LOCAL_SUBPROCESSES),
              'ssh_calls':0, 'google_calls':0, 'deployer_executed':False, 'hub_writes':0,
              'independent_acceptance':False, 'publication_written':False,
              'test_sha256':sha(Path(__file__).read_bytes()),
              'template_sha256':sha((HERE/'deploy_context_template.py').read_bytes())}
    (HERE/'test_results.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    sys.addaudithook(safety)
    leftovers = list((HERE/'candidate/runtime').glob('projection-test-*'))
    assert len(leftovers) <= 100
    for path in leftovers:
        assert path.is_dir() and not path.is_symlink() and path.resolve().parent == HERE/'candidate/runtime'
        shutil.rmtree(path)
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(ProjectionRegression),
                               unittest.defaultTestLoader.loadTestsFromTestCase(ContextBoundaryTests)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.wasSuccessful():
        package(result)
    else:
        (HERE/'failed_test_run.json').write_text(json.dumps({'success':False,'tests_run':result.testsRun,
            'failures':len(result.failures),'errors':len(result.errors)},indent=2)+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
