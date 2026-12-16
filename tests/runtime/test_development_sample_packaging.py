"""Resident packaging and original receipt recovery with an isolated TEST key."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core/producer'))
import pack_new as package
import refresh_hub_status as transport
import supply_core as supply


class DevelopmentSample(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.originals = self.root / 'freeze/development'
        self.originals.mkdir(parents=True)
        self.signer = Ed25519PrivateKey.generate()
        supply.atomic(self.root / 'handoff/HANDOFF.json', dict(
            producer_id='research-01', public_key=self.signer.public_key().public_bytes_raw().hex()))
        self.now = datetime.now(timezone.utc).replace(microsecond=0)

    def put(self, value, suffix='json'):
        raw = value if isinstance(value, bytes) else supply.canonical(value)
        pin = supply.digest(raw)
        (self.originals / f'{pin}.{suffix}').write_bytes(raw)
        return pin

    def request(self, *, gross='4.00', net='2.10', cutoff=45, strategy=None):
        stamp = lambda minutes: package.C.rfc3339_z(self.now + timedelta(minutes=minutes))
        history = 'a' * 64
        files = {'strategy.py': strategy if strategy is not None else b'class QFDevelopment:\n    pass\n', 'params.json': b'{}',
                 'config_fragment.json': b'{"pairs":["BTC/USDT:USDT","ETH/USDT:USDT"],"timeframe":"1h"}'}
        strategy_pins = {name: self.put(raw, 'blob') for name, raw in files.items()}
        model = self.put(dict(schema='qf.live.development-cost-model.v1', commission_multiplier=2,
                              evaluator_sha256='e' * 64))
        freeze = self.put(dict(schema='qf.live.development-freeze.v1', engine='2026.11',
            candidate_sha256=supply.digest(package.C.canonical_bytes(strategy_pins)),
            end=stamp(-61), history_sha256=history, cost_model_sha256=model))
        registration = self.put(dict(schema='qf.live.holdout-registration.v1',
            freeze_sha256=freeze, observed_at=stamp(-60)))
        costs = self.put(dict(schema='qf.live.development-cost-result.v1', engine='2026.11',
            history_sha256=history, freeze_sha256=freeze, cost_model_sha256=model,
            evaluator_sha256='e' * 64, gross_usdt=gross, commission_usdt='1.00', funding_usdt='0.10'))
        evaluation = self.put(dict(schema='qf.live.development-evaluation.v1', freeze_sha256=freeze,
            evaluated_at=stamp(-59), raw_evaluation_sha256=costs, lookahead='PASS', recursive='PASS'))
        evidence = self.put(dict(decision='TEST', freqtrade_version='2026.11',
            qualification=package.DEVELOPMENT_QUALIFICATION, formal_qualification='NOT_GRANTED',
            data_sha256=history, lookahead='PASS', recursive='PASS', profit=net), 'blob')
        return self.put(dict(schema='qf.native.development-package.v1', strategy_class='QFDevelopment',
            not_after=stamp(cutoff), files=dict(strategy_pins, **{'evidence.json':evidence}),
            freeze_sha256=freeze, registration_sha256=registration, evaluation_sha256=evaluation))

    def test_development_source_above_old_limit_is_bound_and_recovered(self):
        source = b'class QFDevelopment:\n    pass\n' + b'#' * (50828 - len(b'class QFDevelopment:\n    pass\n'))
        pin = self.request(strategy=source)
        path = self.root / 'config/forward_prepare.json'
        supply.atomic(path, dict(development_sample_sha256=pin, paper_engine='2026.11',
                                 generated_return_selection=None))
        first = transport.native_prepare_forward_paper(self.root, signer=self.signer)
        self.assertEqual(first['development_sample']['state'], 'DEVELOPMENT_PACKAGE_QUEUED')
        queue, row, archive, manifest = transport._native_package_rows(self.root)[0]
        import zipfile
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(z.read('strategy.py'), source)
        self.assertEqual(manifest['files']['strategy.py']['sha256'], supply.digest(source))
        self.assertEqual(transport.native_prepare_forward_paper(self.root, signer=self.signer), first)
        saved = self.originals / (supply.digest(source) + '.blob')
        saved.write_bytes(source[:-1])
        with self.assertRaises(ValueError):
            package._development_inputs(self.root, pin)

    def test_development_source_member_contract_boundary(self):
        allowed = b'#' * 1_000_000
        request = self.request(strategy=allowed)
        _, files, _, _ = package._development_inputs(self.root, request)
        self.assertEqual(files['strategy.py'], allowed)
        oversized = self.request(strategy=b'#' * 1_000_001)
        with self.assertRaisesRegex(ValueError, 'development_original'):
            package._development_inputs(self.root, oversized)

    def test_forward_work_uses_original_signer_and_reuses_identical_archive(self):
        pin = self.request()
        path = self.root / 'config/forward_prepare.json'
        # Retain the original paper configuration independently of the added request.
        supply.atomic(path, dict(development_sample_sha256=pin, paper_engine='2026.11',
                                 generated_return_selection=None))
        paused = transport.native_prepare_forward_paper(self.root)
        self.assertEqual(paused['development_sample']['state'], 'WAIT_DEVELOPMENT_SIGNER')
        self.assertFalse((self.root/'outbox').exists())
        first = transport.native_prepare_forward_paper(self.root, signer=self.signer)
        package_id = 'research-01-dev-' + pin
        self.assertEqual(first['development_sample'], dict(state='DEVELOPMENT_PACKAGE_QUEUED', package_id=package_id))
        self.assertEqual(first['missing'], ['native_return_mixed_selection'])
        queue, row, archive, manifest = transport._native_package_rows(self.root)[0]
        original = archive.read_bytes()
        saved = queue.read_bytes()
        self.assertEqual(transport.native_prepare_forward_paper(self.root, signer=self.signer), first)
        self.assertEqual((archive.read_bytes(), queue.read_bytes()), (original, saved))
        self.assertTrue(manifest['test'])
        self.assertEqual(row['manifest_sha256'], supply.digest(package.C.canonical_bytes(
            {key:value for key,value in manifest.items() if key != 'signature'})))

    @unittest.skipUnless(os.geteuid() == 0, 'root-owned nomination fixture')
    def test_root_nominations_keep_fixed_config_and_sign_each_request_once(self):
        first = self.request()
        second = self.request(gross='5.00', net='3.10')
        expired = self.request(cutoff=-1)
        zero_net = self.request(gross='1.90', net='0.00')
        wrong_registration = self.request(gross='6.00', net='4.10')
        fixed = self.root / 'config/forward_prepare.json'
        supply.atomic(fixed, dict(development_sample_sha256=first, paper_engine='2026.11',
                                  generated_return_selection=None))
        original_config = fixed.read_bytes()
        baseline = transport.native_prepare_forward_paper(self.root, signer=self.signer)
        self.assertEqual(baseline['development_sample']['state'], 'DEVELOPMENT_PACKAGE_QUEUED')
        self.assertEqual(len(transport._native_package_rows(self.root)), 1)
        registrations = {}
        for request in (first, second, expired, zero_net):
            request_path = self.originals / (request + '.json')
            registrations[request] = supply.load(request_path)['registration_sha256']
        registrations[wrong_registration] = 'f' * 64
        registrations['not-a-pin'] = 'f' * 64
        path = self.root / 'development_nominations.json'
        supply.atomic(path, dict(schema='qf.native.development-nominations.v1', registrations=registrations))
        path.chmod(0o644)
        self.assertEqual(transport.native_prepare_nominated_development(self.root, signer=None)['state'],
                         'WAIT_DEVELOPMENT_SIGNER')
        path.chmod(0o666)
        self.assertEqual(transport.native_prepare_nominated_development(self.root, signer=self.signer)['state'],
                         'DEVELOPMENT_NOMINATIONS_INSPECT')
        self.assertEqual(len(transport._native_package_rows(self.root)), 1)
        path.chmod(0o644)
        with patch.object(transport, '_NATIVE_PENDING_PACKAGE_LIMIT', 1):
            full = transport.native_prepare_nominated_development(self.root, signer=self.signer)
            self.assertEqual(full['results'][second], 'WAIT_PACKAGE_OUTBOX_CAPACITY')
            self.assertEqual(len(transport._native_package_rows(self.root)), 1)
        result = transport.native_prepare_nominated_development(self.root, signer=self.signer)
        self.assertEqual(result['results'], {
            first: 'DEVELOPMENT_PACKAGE_QUEUED', second: 'DEVELOPMENT_PACKAGE_QUEUED',
            expired: 'DEVELOPMENT_REQUEST_EXPIRED', zero_net: 'development_package_cost_net',
            wrong_registration: 'development_nomination_registration_changed',
            'not-a-pin': 'DEVELOPMENT_NOMINATION_IDENTITY',
        })
        rows = transport._native_package_rows(self.root)
        self.assertEqual(len(rows), 2)
        before = {archive: archive.read_bytes() for _, _, archive, _ in rows}
        self.assertEqual(transport.native_prepare_nominated_development(self.root, signer=self.signer), result)
        self.assertEqual({archive: archive.read_bytes() for _, _, archive, _ in rows}, before)
        self.assertEqual(fixed.read_bytes(), original_config)

    @unittest.skipUnless(os.geteuid() == 0, 'root-owned nomination fixture')
    def test_corrupt_archive_does_not_stop_the_next_nomination(self):
        damaged = self.request()
        healthy = self.request(gross='5.00', net='3.10')
        package.publish_development_sample(self.root, damaged, signer=self.signer)
        queued, _, archive, _ = transport._native_package_rows(self.root)[0]
        queued.unlink()
        archive.write_bytes(b'incomplete zip before the queue receipt was written')
        registrations = {request: supply.load(self.originals / (request + '.json'))['registration_sha256']
                         for request in (damaged, healthy)}
        path = self.root / 'development_nominations.json'
        path.write_text(json.dumps(dict(schema='qf.native.development-nominations.v1', registrations=registrations)))
        result = transport.native_prepare_nominated_development(self.root, signer=self.signer)
        self.assertEqual(result['results'], {damaged: 'BadZipFile', healthy: 'DEVELOPMENT_PACKAGE_QUEUED'})
        self.assertEqual(archive.read_bytes(), b'incomplete zip before the queue receipt was written')
        self.assertEqual(len(transport._native_package_rows(self.root)), 1)

    @unittest.skipUnless(os.geteuid() == 0, 'root-owned nomination fixture')
    def test_outbox_reserves_existing_work_and_counts_unreadable_rows(self):
        damaged = self.request()
        healthy = self.request(gross='5.00', net='3.10')
        package.publish_development_sample(self.root, damaged, signer=self.signer)
        damaged_path = self.originals / (damaged + '.json')
        damaged_registration = supply.load(damaged_path)['registration_sha256']
        (self.originals / (damaged_registration + '.json')).unlink()
        registrations = {healthy: supply.load(self.originals / (healthy + '.json'))['registration_sha256']}
        path = self.root / 'development_nominations.json'
        supply.atomic(path, dict(schema='qf.native.development-nominations.v1', registrations=registrations))
        with patch.object(transport, '_NATIVE_PENDING_PACKAGE_LIMIT', 4):
            result = transport.native_prepare_nominated_development(self.root, signer=self.signer)
            self.assertEqual(result['results'][healthy], 'WAIT_PACKAGE_OUTBOX_CAPACITY')
            candidates = list(transport._queued_package_paths(self.root / 'outbox'))
            self.assertEqual([p.name for p in candidates], ['research-01-dev-' + damaged + '.queued'])
            report = transport.native_reconcile_packages(self.root, signer=self.signer, opener_factory=None)
            self.assertTrue(report['complete'])
            self.assertEqual(len(report['development_inspect']), 1)

    def test_parallel_development_waits_for_its_own_paper_while_registered_path_continues(self):
        from qf.runtime.mini.native_paper_host import selection_view
        pin = self.request()
        path = self.root/'config/forward_prepare.json'
        registered = {'family':'GENERATED_PAST_RETURN_1H','prereg_sha256':'1'*64}
        config = dict(development_sample_sha256=pin,development_paper_shadow=True,
                      paper_engine='2026.11',generated_return_selection=registered)
        supply.atomic(path,config)
        digest = supply.digest(path.read_bytes())
        self.assertIsNone(selection_view(self.root,digest))
        self.assertIsNone(selection_view(self.root,digest,'','development'))
        with patch.object(transport,'_native_shadow_ready',return_value=None):
            report = transport.native_prepare_forward_paper(self.root,signer=self.signer)
        self.assertEqual(report['development_sample']['state'],'DEVELOPMENT_PACKAGE_WAIT_SHADOW')
        self.assertNotEqual(report['missing'],['native_development_paper_selection'])
        self.assertNotEqual(report['state'],report['development_sample']['state'])
        self.assertIsNone(selection_view(self.root,digest))
        view = selection_view(self.root,digest,'','development')
        self.assertTrue(view['development'])
        self.assertEqual(view['selection_id'],pin)
        self.assertFalse((self.root/'outbox').exists())
        self.assertEqual(supply.load(path),config)

    def test_unknown_post_uses_original_signed_receipt_lookup(self):
        pin = self.request()
        package.publish_development_sample(self.root, pin, signer=self.signer)
        queue, row, archive, _ = transport._native_package_rows(self.root)[0]
        sent = []

        class FailedPost:
            def open(self, request, *, timeout):
                sent.append(request.data)
                raise TimeoutError('simulated lost reply')

        own_state = transport.native_upload_h9_package(self.root, opener_factory=FailedPost)
        self.assertEqual(own_state['state'], 'PACKAGE_UNKNOWN_HOLD')
        self.assertEqual(transport.native_upload_h9_package(self.root, opener_factory=FailedPost)['state'],
                         'NO_DUE_H9_PACKAGE')
        self.assertEqual(sent, [archive.read_bytes()])
        prior = supply.load(queue)
        self.assertEqual(prior['attempts'], 1)
        supply.atomic(queue, dict(prior, next_attempt_epoch=0))
        digest = row['manifest_sha256']
        body = json.dumps(dict(receipt_id='package-'+digest, manifest_sha256=digest,
            status='VERIFIED', reason='', checks={}, duplicate=True)).encode()
        with patch.object(transport, 'native_signed_get', return_value=body) as lookup:
            reconciled = transport.native_reconcile_packages(self.root, signer=self.signer, opener_factory=FailedPost)
        self.assertTrue(reconciled['complete'])
        self.assertEqual(lookup.call_args.args[0], '/api/research/package_receipt/research-01/'+digest)
        self.assertEqual(supply.load(queue)['native_confirmation'], 'SIGNED_RECEIPT_GET')
        self.assertEqual(transport._native_package_rows(self.root), [])

    def test_prospective_flag_cannot_be_added_to_a_signed_old_package(self):
        pin = self.request()
        original = package.publish_development_sample(self.root,pin,signer=self.signer)
        queue, row, archive, _ = transport._native_package_rows(self.root)[0]
        previous = archive.read_bytes(), queue.read_bytes()
        with self.assertRaisesRegex(ValueError,'existing_package_has_no_prospective_paper_arm'):
            package.publish_development_sample(self.root,pin,signer=self.signer,prospective=True)
        self.assertEqual((archive.read_bytes(),queue.read_bytes()),previous)
        self.assertEqual(original['state'],'DEVELOPMENT_PACKAGE_QUEUED')
        self.assertNotIn('development_paper_arm_sha256',row)

    def test_unsigned_prospective_request_cannot_be_signed_with_flag_off(self):
        pin = self.request()
        with patch.object(transport,'_native_shadow_ready',return_value=None):
            waited = package.publish_development_sample(self.root,pin,signer=self.signer,prospective=True)
        self.assertEqual(waited['state'],'DEVELOPMENT_PACKAGE_WAIT_SHADOW')
        with self.assertRaisesRegex(ValueError,'frozen_shadow_signing_context'):
            package.publish_development_sample(self.root,pin,signer=self.signer)
        self.assertFalse((self.root/'outbox').exists())

    def test_malformed_paper_witness_clock_is_an_inspectable_value_error(self):
        arm = dict(run_id='paper-1', public_config_sha256='a'*64, public_original='{}',
                   ready_original='{"observed_at":1,"valid_until":1}',
                   control_original='{"observed_at":1,"valid_until":1}')
        with self.assertRaisesRegex(ValueError,'^development_paper_original_shape$'):
            package._development_shadow_original(arm,'a'*64,{},'b'*64,[])

    def test_nonpositive_and_changed_inputs_do_not_sign(self):
        pin = self.request(gross='1.90', net='0.00')
        with self.assertRaisesRegex(ValueError, 'development_package_cost_net'):
            package.publish_development_sample(self.root, pin, signer=self.signer)
        valid = self.request()
        plan = supply.load(self.originals / (valid + '.json'))
        path = self.originals / (plan['files']['strategy.py'] + '.blob')
        path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'development_original_changed'):
            package.publish_development_sample(self.root, valid, signer=self.signer)
        self.assertFalse((self.root/'outbox').exists())

    def test_missing_development_original_keeps_queue_row_for_inspection(self):
        pin = self.request()
        package.publish_development_sample(self.root, pin, signer=self.signer)
        queue, row, archive, _ = transport._native_package_rows(self.root)[0]
        plan = supply.load(self.originals / (pin + '.json'))
        (self.originals / (plan['registration_sha256'] + '.json')).unlink()
        with patch.object(transport, 'native_signed_get') as lookup:
            result = transport.native_reconcile_packages(self.root, signer=self.signer, opener_factory=None)
        self.assertTrue(result['complete'])
        self.assertEqual(result['development_inspect'], [{'package': queue.name, 'error': 'ValueError'}])
        lookup.assert_not_called()
        self.assertEqual(supply.load(queue), row)
        self.assertTrue(archive.is_file())

    def test_expired_request_cannot_create_a_new_signature(self):
        pin = self.request(cutoff=-1)
        self.assertEqual(package.publish_development_sample(self.root, pin, signer=self.signer),
            dict(state='DEVELOPMENT_REQUEST_EXPIRED', package_id='research-01-dev-'+pin))
        self.assertFalse((self.root/'packages').exists())
