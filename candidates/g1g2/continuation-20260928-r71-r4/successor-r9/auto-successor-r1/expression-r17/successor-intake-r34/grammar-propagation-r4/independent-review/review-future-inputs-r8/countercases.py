"""Independent R8 report-only boundaries. All Main/authority data is synthetic."""
import contextlib
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import review_driver as D
T = importlib.import_module('test_main_inputs_r8')


def snapshot(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(),
                p.stat().st_mode & 0o777, p.stat().st_ino)
            for p in root.rglob('*') if p.is_file()}


class IndependentCases(unittest.TestCase):
    def setUp(self):
        T.AssemblyTests.setUp(self)

    def tearDown(self):
        T.AssemblyTests.tearDown(self)

    def assemble(self, **updates):
        return self.H.assemble(**dict(self.kw, **updates))

    def output_input(self, result):
        return self.G.decode(self.G.checked(self.root, result['main_input']))

    def test_01_dynamic_later_source_not_fixed_h60_and_original_material_bytes(self):
        source = self.G.decode(self.G.checked(self.root, self.f.source))
        new_source = self.f.write('04_reports/later-current-accepted-source/manifest.json', source)
        self.f.proof_source['source_manifest'] = new_source
        registry_path = self.root / '09_configs/research_programs_v1.json'
        registry_bytes = registry_path.read_bytes()
        original = snapshot(self.root)
        result = self.assemble(source_ref=new_source)
        inputs = self.output_input(result)
        self.assertEqual(inputs['source_manifest'], new_source)
        self.assertNotEqual(inputs['source_manifest'], self.f.actual['release'])
        config = self.G.decode(self.G.checked(self.root, inputs['configuration']))
        self.assertEqual(config['release'], new_source)
        old = self.G.decode(self.G.checked(self.root, self.f.old_template))
        new = self.G.decode(self.G.checked(self.root, inputs['template_update']['new_template']))
        self.assertEqual({k: v for k, v in new.items() if k != 'model_observations'},
                         {k: v for k, v in old.items() if k != 'model_observations'})
        self.assertEqual(new['model_observations'][:-1], old['model_observations'])
        self.assertEqual(registry_path.read_bytes(), registry_bytes)
        self.assertEqual((self.out / 'original-registry.preimage.json').read_bytes(), registry_bytes)
        after = snapshot(self.root)
        self.assertEqual(original, {k: after[k] for k in original})
        self.assertFalse(result['resource_created'])

    def test_02_raw_compiler_rejection_cannot_replace_missing_formal002(self):
        (self.f.dirs[1] / 'decision.json').unlink()
        self.f.write(str(self.f.dirs[1].relative_to(self.root) / 'compiler-feedback.json'),
                     {'status': 'PROPOSAL_REJECTED', 'reason': 'RAW_COMPILER_FIXTURE_NOT_FORMAL_CONSUMER'})
        before = snapshot(self.root)
        with self.assertRaisesRegex(ValueError, 'original_consumer_not_settled'):
            self.assemble()
        self.assertFalse(self.out.exists())
        self.assertEqual(snapshot(self.root), before)

    def test_03_wrong_literal002_status_never_upgraded(self):
        for status in ('HONEST_ABSTAIN', 'EXECUTION_FAILURE', 'PROPOSAL_VALIDATED_NO_EXECUTION'):
            self.f.write(str(self.f.dirs[1].relative_to(self.root) / 'decision.json'), {'status': status})
            before = snapshot(self.root)
            with self.assertRaisesRegex(ValueError, 'original_002_literal_rejection_required'):
                self.assemble()
            self.assertFalse(self.out.exists())
            self.assertEqual(snapshot(self.root), before)

    def test_04_rejection_requires_original_f_settlement_not_just_label(self):
        with patch.object(self.f.F, 'settled_predecessor', side_effect=ValueError('MOCK_ORIGINAL_CONSUMER_DENIES_CUSTODY')):
            with self.assertRaisesRegex(ValueError, 'MOCK_ORIGINAL_CONSUMER_DENIES_CUSTODY'):
                self.assemble()
        self.assertFalse(self.out.exists())

    def test_05_fresh_complete_n_with_unknown_attempt_no_old_label_default(self):
        extra = self.f.write(str(self.G.STATE / 'new-unknown/native-attempts/governance/launch-intent.json'),
            {'unit': 'qf-native-unknown-previous', 'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
             'at': self.f.created, 'authorization_ref': 'UNKNOWN_OLD_SUBMISSION_FIXTURE'})
        with self.assertRaisesRegex(ValueError, 'main_fresh_exact_n'):
            self.assemble()
        self.assertFalse(self.out.exists())
        result = self.assemble(historical_debits=3, global_total=6)
        inputs = self.output_input(result)
        rows = self.G.decode(self.G.checked(self.root, inputs['historical_intents']))
        self.assertEqual({r['path'] for r in rows}, set(T.OLD_TEST.OLD.inventory(self.root)))
        self.assertIn(extra, rows)
        self.assertEqual(inputs['limits']['global_total'], 6)

    def test_06_foreign_fourth_and_false_history_reject_before_report(self):
        self.f.write(str(self.G.STATE / ('f' * 64) / 'received.json'),
                     {'event_id': 'f' * 64, 'economic_allocation': False})
        with self.assertRaisesRegex(ValueError, 'exact_three_old_receipts'):
            self.assemble()
        self.assertFalse(self.out.exists())

    def test_07_exact_full_receipt_hashes_preserved_in_report(self):
        for ref in self.f.receipts:
            path = self.root / ref['path']
            value = json.loads(path.read_bytes())
            value.update(legacy_charge='PRESERVE_FULL_BYTES', original_config_hash='a' * 64,
                         old_policy_fees={'debit': 7}, receipt_material={'facts': [1, 2, 3]})
            path.write_bytes(json.dumps(value, indent=1).encode() + b'\n\n')
        before = [(self.root / r['path']).read_bytes() for r in self.f.receipts]
        result = self.assemble()
        inputs = self.output_input(result)
        receipt_refs = self.G.decode(self.G.checked(self.root, inputs['historical_receipts']))
        self.assertEqual(len(receipt_refs), 3)
        self.assertEqual(receipt_refs, [self.f.ref(self.root / r['path']) for r in self.f.receipts])
        self.assertEqual(before, [self.G.checked(self.root, r) for r in receipt_refs])

    def test_08_fifth_fence_busy_no_authority_or_report_write(self):
        lock = self.root / self.G.STATE / '.native-call-reservations.lock'
        before = snapshot(self.root)
        with lock.open('rb') as owner:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(self.G, 'epoch_source', side_effect=AssertionError('SOURCE_MUST_NOT_RUN_WITH_BUSY_FENCE')):
                with self.assertRaises(BlockingIOError):
                    self.assemble()
        self.assertEqual(snapshot(self.root), before)
        self.assertFalse(self.out.exists())

    def test_09_readonly_fences_keep_all_inodes_modes_and_contents(self):
        locks = [self.H.OBSERVER_LOCK, self.root / '14_ledgers/.research_development_supply.lock',
                 self.root / '14_ledgers/.research_program_admission.lock', self.root / self.G.STATE / '.lock',
                 self.root / self.G.STATE / '.native-call-reservations.lock']
        for p in locks:
            p.write_bytes(b'EXISTING_LOCK_CUSTODY\n')
            p.chmod(0o400)
        before = {str(p): (p.stat().st_ino, p.stat().st_mode, p.read_bytes()) for p in locks}
        self.assemble()
        self.assertEqual(before, {str(p): (p.stat().st_ino, p.stat().st_mode, p.read_bytes()) for p in locks})

    def test_10_stale_source_proof_cannot_match_explicit_later_source(self):
        source = self.G.decode(self.G.checked(self.root, self.f.source))
        later = self.f.write('04_reports/later-dynamic-source/manifest.json', source)
        with self.assertRaisesRegex(ValueError, 'exact_accepted_source_proof'):
            self.assemble(source_ref=later)
        self.assertFalse(self.out.exists())

    def test_11_foreign_owner_import_path_does_not_become_accepted_authority(self):
        source = self.G.decode(self.G.checked(self.root, self.f.source))
        source['consumer_owner_scope']['import_modules'] = {
            'foreign_module': {'path': '/outside/root/module.py', 'sha256': 'a' * 64}}
        self.f.source = self.f.write('04_reports/foreign-owner-source.json', source)
        self.f.proof_source['source_manifest'] = self.f.source
        with self.assertRaisesRegex(ValueError, 'owner_import_root'):
            self.assemble(source_ref=self.f.source)
        self.assertFalse(self.out.exists())

    def test_12_capability_metadata_missing_no_report_or_template_copy(self):
        capability = self.f.write('04_reports/capability-without-grammar.json', {'not_authority': True})
        source = self.G.decode(self.G.checked(self.root, self.f.source))
        source['consumer_migration_scope']['replacement_descriptors']['proposal_interface'] = capability
        self.f.source = self.f.write('04_reports/source-without-capability.json', source)
        self.f.proof_source['source_manifest'] = self.f.source
        with self.assertRaisesRegex(ValueError, 'authenticated_capability_metadata'):
            self.assemble(source_ref=self.f.source)
        self.assertFalse(self.out.exists())

    def test_13_post_snapshot_owner_drift_retains_inert_reports_not_input(self):
        calls = []
        def recheck(*args):
            calls.append(1)
            if len(calls) == 2:
                (self.root / self.owner_entry['path']).write_bytes(b'OWNER_DRIFT_FIXTURE')
        with patch.object(self.f.factory, 'recheck', side_effect=recheck):
            with self.assertRaisesRegex(ValueError, 'original_changed'):
                self.assemble()
        self.assertFalse((self.out / 'main-input.json').exists())
        outcome = json.loads((self.out / 'assembly-failure.json').read_bytes())
        self.assertEqual(outcome['status'], 'PARTIAL_REPORTS_PRESERVED_INERT')
        self.assertFalse(outcome['resource_created'])
        before = snapshot(self.root)
        with self.assertRaisesRegex(ValueError, 'fresh_report_namespace'):
            self.assemble()
        self.assertEqual(snapshot(self.root), before)

    def test_14_request_oversize_after_context_no_partial_namespace(self):
        request = self.f.write('04_reports/oversized-Main-request.txt', b'X' * 65536)
        with self.assertRaisesRegex(ValueError, 'fresh_request_bound'):
            self.assemble(request_ref=request)
        self.assertFalse(self.out.exists())

    def test_15_report_write_failure_no_resource_and_no_reentry(self):
        original_freeze = self.G.freeze
        def fail(path, value):
            if path.name == 'receiver-config.snapshot.json':
                path.write_bytes(b'{"INJECTED_PARTIAL_REPORT":')
                raise OSError('MOCK_REPORT_WRITE_FAILURE_NOT_REAL_DISK_EVENT')
            return original_freeze(path, value)
        before = {r['path']: (self.root / r['path']).read_bytes() for r in self.f.receipts + self.f.history}
        with patch.object(self.G, 'freeze', side_effect=fail):
            with self.assertRaises(OSError):
                self.assemble()
        self.assertFalse((self.out / 'main-input.json').exists())
        self.assertFalse((self.root / self.G.STATE / 'resource-revisions/inputs-r8-fixture').exists())
        self.assertEqual(before, {k: (self.root / k).read_bytes() for k in before})
        preserved = snapshot(self.root)
        with self.assertRaisesRegex(ValueError, 'fresh_report_namespace'):
            self.assemble()
        self.assertEqual(snapshot(self.root), preserved)

    def test_16_real_guard_loader_literal_pins_only_read_source(self):
        real = T.load(self.helper_path, 'real_guard_loader_r8')
        real.ROOT = self.root
        before = snapshot(self.root)
        guard = real.guard_module()
        self.assertEqual(guard.EPOCH_RESOURCE, 'receiver_epoch_resource_r7_v1')
        self.assertEqual(snapshot(self.root), before)
        path = self.root / self.H.R7 / 'candidate/bounded_receiver_resource34_r2.py'
        path.write_bytes(path.read_bytes() + b'\n# DRIFT_FIXTURE\n')
        with self.assertRaisesRegex(ValueError, 'frozen_r7_guard'):
            real.guard_module()


def main():
    before = D.hashes()
    output = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(IndependentCases)
    with patch.object(tempfile, 'TemporaryDirectory', side_effect=D.confined_temp), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    raw = D.HERE / 'countercases.raw.txt'
    if raw.exists():
        (D.HERE / 'countercases.previous.raw.txt').write_bytes(raw.read_bytes())
    raw.write_text(output.getvalue())
    after = D.hashes()
    assert before == after, 'FROZEN_INPUT_DRIFT'
    report = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        success=result.wasSuccessful(), authority='MOCK_ROOT_API_SIGNATURE_REGISTRY_SOURCE_DOMAIN_DATA',
        real_fcntl_existing_readonly_fences=True, real_r7_guard_module_pin_check=True,
        actual_main_refs_collected=False, source_h60_or_later_actual_acceptance='NOT_CHECKED',
        formal_original002_actual_consumer='NOT_EXECUTED', report_assembly_only=True,
        real_hub_model_signature_payment_deploy=0, frozen_r7_and_r8_unchanged=before == after)
    (D.HERE / 'countercases.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report, indent=2))
    return int(not result.wasSuccessful())


if __name__ == '__main__':
    raise SystemExit(main())
