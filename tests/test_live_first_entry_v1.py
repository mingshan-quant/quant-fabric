from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from executor.freqtrade_consumer import Consumer
from executor.intake_v1 import Intake, unpack
from executor.live_first_entry_v1 import HOLDOUT, PROBE, RENEWAL, is_forward_checkpoint, rolling_checkpoint_identity
from executor.native_test_rotation import _candidate
from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy
from producer.contract_v1 import ContractError, canonical, sha256
from producer.package_v1 import build


def checkpoint(stamp=100, *, configuration='1' * 64, threshold=1, experiment='registered',
               account='account-a', extra='', fit=None, lifetime=60, signed_files=False):
    pair = 'ETH/USDT:USDT'
    deadline = datetime.fromtimestamp(stamp+lifetime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    scaler = dict(scale=[1], min=[0], clip=False, inverse_clips=False, feature_range=[-1, 1])
    model = dict(pair=pair, trained_timestamp=stamp, algorithm='sklearn.Ridge',
                 schema='QF_RIDGE_AFFINE_V1', identifier='same-model', scope='offline',
                 source_binding_scope='original', model_version=f'checkpoint_{stamp}',
                 native_files={}, export_sha256='e' * 64, parity_tolerance={}, input_scope='matrix',
                 configuration_sha256=configuration, sources={'model.py': 'a' * 64},
                 features=['closed-candle'], targets=['forward-return'],
                 input_dtype='float64', output_dtype='float64', support=[True],
                 coefficients=[stamp / 100 if fit is None else fit], intercept=[0],
                 feature_scaler=scaler, label_scaler=scaler)
    fee = dict(mode='ROOT_CURRENT_V1', account_scope=['LIVE', 'binance', account],
               reader_source_commit='a' * 40, model_valid_until={pair: deadline})
    source = (f'FROZEN_EXPORTS = { {pair: model}!r}\n'
              f'COMMISSION_OBSERVATIONS = { {pair: {"observed": stamp}}!r}\n'
              f'MODEL_VALID_UNTIL = { {pair: deadline}!r}\n'
              f'EXECUTION_COMMISSION_READ = {fee!r}\n'
              f'class Frozen:\n    threshold = {threshold!r}\n{extra}')
    evidence = dict(qualification='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION',
                    origin_trial_record_id='b' * 64, experiment_id=experiment, freqtrade_version='2026.10')
    manifest = dict(producer_id='research-01', strategy_class='Frozen')
    record = dict(manifest, pairs=[pair], mode='LIVE', execution_profile_sha256='c' * 64,
                  execution_commission_read=fee, account_gate_scope=dict(
                      environment='LIVE', exchange='binance', account_id=account,
                      account_policy={'schema_version': 2}, entry_sizing='VENUE_MINIMUM'))
    files = {'strategy.py': source.encode(), 'evidence.json': json.dumps(evidence).encode(),
             'params.json': b'{}', 'config_fragment.json': json.dumps({'pairs': [pair], 'timeframe': '1m'}).encode()}
    if signed_files:
        return files
    return rolling_checkpoint_identity(manifest, files, record)


class RollingCheckpointIdentity(unittest.TestCase):
    def test_updated_weights_and_observation_keep_recipe_when_training_advances(self):
        previous = checkpoint()
        self.assertTrue(is_forward_checkpoint(checkpoint(110), previous, observed_at=120))
        self.assertFalse(is_forward_checkpoint(checkpoint(100), previous, observed_at=120))
        self.assertFalse(is_forward_checkpoint(checkpoint(90), previous, observed_at=120))

    def test_same_label_cannot_hide_changed_model_recipe_strategy_or_account(self):
        previous = checkpoint()
        for change in ({'configuration': '0' * 64}, {'threshold': 2}, {'account': 'account-b'},
                       {'experiment': 'other'}, {'extra': 'FROZEN_EXPORTS = {}\n'},
                       {'extra': 'FROZEN_EXPORTS.update({})\n'}):
            with self.subTest(change=change):
                self.assertFalse(is_forward_checkpoint(checkpoint(110, **change), previous, observed_at=120))

    def test_unchanged_peer_must_keep_its_exact_model_and_deadline(self):
        live, candidate = checkpoint(), checkpoint(110)
        peer = {'trained_at': 105, 'sha256': '0' * 64, 'valid_until': 165, 'fit_sha256': '3' * 64}
        live['checkpoints']['SOL'] = peer
        candidate['checkpoints']['SOL'] = dict(peer)
        self.assertTrue(is_forward_checkpoint(candidate, live, observed_at=120))
        for change in ({'sha256': '1' * 64}, {'valid_until': 200}, {'trained_at': 104}):
            candidate['checkpoints']['SOL'] = dict(peer, **change)
            self.assertFalse(is_forward_checkpoint(candidate, live, observed_at=120))

    def test_relabel_does_not_renew_and_lifetime_cannot_change(self):
        previous = checkpoint()
        for candidate in (checkpoint(121), checkpoint(110, fit=1), checkpoint(110, lifetime=90)):
            self.assertFalse(is_forward_checkpoint(candidate, previous, observed_at=120))


def install_holdout_receipt(consumer, digest, profile, files, now, valid_until):
    """Fixture-only custody of a synthetic positive frozen report."""
    stamp = lambda ts: ts.isoformat().replace('+00:00', 'Z')
    directory = consumer.directory / 'live_entry_receipts'
    directory.mkdir(mode=0o700, exist_ok=True)
    receipt = directory / (digest + '.json')
    decision = dict(preregistered_at=stamp(now - timedelta(days=4)), start=stamp(now - timedelta(days=3)),
                    end=stamp(now - timedelta(days=1)), net_usdt='0.25', costs=[
                        'DOUBLE_TRADING_FEES', 'FUNDING', 'SLIPPAGE', 'UNFILLED_OPPORTUNITIES'])
    body = dict(schema_version=1, kind=HOLDOUT, package_sha256=digest, profile_sha256=sha256(profile.read_bytes()),
                evidence_sha256=sha256(files['evidence.json']), original_sha256='a' * 64,
                valid_until=valid_until, decision=decision)
    receipt.write_bytes(canonical(body))
    receipt.chmod(0o600)
    return receipt, body


class LiveFirstPreparation(unittest.TestCase):
    def setUp(self):
        from test_live_execution import LivePreparation

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.expiry = (self.now + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.key = Ed25519PrivateKey.generate()
        self.store = Intake(self.root / 'intake')
        self.consumer = Consumer(self.store, self.root / 'consumer')
        self.profile = LivePreparation.make_profile(self)
        settings = json.loads(self.profile.read_bytes())
        settings.update(account_policy=dynamic_policy(), entry_sizing=MINIMUM_ENTRY_SIZING)
        self.profile.write_bytes(canonical(settings))

    def package(self, *, diagnostic=False, qualified=True, trained=None, threshold=1, fit=None):
        from test_freqtrade_consumer import IntakeFixture

        package = Path(tempfile.mkdtemp(dir=self.root))
        fixture = IntakeFixture(package / 'fixture.sqlite3')
        _, manifest, files = fixture.add()
        source = package / 'signed'
        source.mkdir()
        evidence = json.loads(files['evidence.json'])
        evidence['freqtrade_version'] = '2026.10'
        if qualified:
            evidence.update(lookahead='PASS', recursive='PASS')
        if diagnostic:
            evidence.update(qualification=PROBE, formal_qualification='NOT_GRANTED', experiment_id='probe-original')
        if trained is not None:
            model = checkpoint(trained, threshold=threshold, fit=(trained % 1_000) / 100 if fit is None else fit,
                               signed_files=True)
            evidence.update(json.loads(model['evidence.json']))
            files['strategy.py'] = b'\n'.join(line for line in model['strategy.py'].splitlines()
                                              if not line.startswith(b'EXECUTION_COMMISSION_READ = '))
            fragment = dict(json.loads(files['config_fragment.json']), pairs=['ETH/USDT:USDT'])
            files['config_fragment.json'] = canonical(fragment)
        files['evidence.json'] = json.dumps(evidence).encode()
        files['config_fragment.json'] = canonical(dict(json.loads(files['config_fragment.json']), leverage_max='EXCHANGE'))
        for name, data in files.items():
            (source / name).write_bytes(data)
        meta = {k: v for k, v in manifest.items() if k not in ('signature', 'files')}
        meta.update(generated_at=self.now.strftime('%Y-%m-%dT%H:%M:%SZ'), expires_at=self.expiry)
        if trained is not None:
            meta.update(strategy_class='Frozen', package_version=f'checkpoint-{trained}-{threshold}')
        raw = build(source, meta, self.key)
        signed, _ = unpack(raw)
        self.store.register(signed['producer_id'], self.key.public_key().public_bytes_raw().hex(), signed,
                            trusted_receipt_sha256='b' * 64, receiver='Main')
        result = self.store.package(raw)
        self.assertEqual(result['status'], 'VERIFIED')
        return result['receipt_id'].removeprefix('package-'), files

    def prepare(self, digest):
        return self.consumer.prepare(digest, now=self.now, native_profile=self.profile, execution_mode='LIVE')

    def test_signed_unknown_is_rejected_in_shared_preparation_and_rotation(self):
        digest, files = self.package(qualified=False)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.prepare(digest)
        with patch('executor.native_test_rotation._market_possible'):
            rejected = {}
            self.assertIsNone(_candidate(self.consumer, self.profile, self.now, rejected, execution_mode='LIVE'))
            self.assertIn(digest, rejected)
        self.assertFalse((self.consumer.directory / digest).exists())
        install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_holdout_unqualified'):
            self.prepare(digest)

    def test_protected_receipt_controls_prepared_adoption_and_revocation_spares_the_old_writer(self):
        digest, files = self.package()
        path, _ = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        record = self.prepare(digest)
        self.assertEqual(record['live_entry_admission']['kind'], HOLDOUT)
        committed = self.consumer.check_live_selection(digest, now=self.now)
        path.rename(path.with_name('redirected.json'))
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.consumer.check_live_selection(digest, now=self.now)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.prepare(digest)
        expired = self.now + timedelta(hours=2)
        with self.assertRaisesRegex(ContractError, 'live_committed_admission_changed'):
            self.consumer.check_live_selection(digest, now=expired, committed_proof_sha256='0' * 64)
        self.consumer.check_live_selection(digest, now=expired, committed_proof_sha256=committed)
        resumed = self.consumer.prepare(digest, now=expired, execution_mode='LIVE')
        self.assertFalse(resumed['new_entries_allowed'])
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (digest,))
        recovered = self.consumer.prepare(digest, now=expired, execution_mode='LIVE')
        self.assertTrue(recovered['resumed'])
        self.assertFalse(recovered['new_entries_allowed'])

    def test_preexisting_prepared_without_admission_cannot_be_selected(self):
        digest, files = self.package()
        install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        self.prepare(digest)
        with self.consumer.connect() as c:
            doc = json.loads(c.execute('SELECT record FROM runs WHERE digest=?', (digest,)).fetchone()[0])
            doc.pop('live_entry_admission')
            c.execute('UPDATE runs SET record=? WHERE digest=?', (canonical(doc), digest))
        with self.assertRaisesRegex(ContractError, 'live_prepared_admission_missing'):
            self.consumer.check_live_selection(digest, now=self.now)

    def test_signed_probe_label_cannot_substitute_for_its_independent_receipt(self):
        digest, files = self.package(diagnostic=True, qualified=False)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.prepare(digest)
        path, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        body.update(kind=PROBE, decision={'experiment_id': 'probe-original'})
        path.write_bytes(canonical(body))
        record = self.prepare(digest)
        self.assertEqual(record['live_entry_admission']['kind'], PROBE)
        self.consumer.check_live_selection(digest, now=self.now)

    def test_signed_rollover_uses_local_running_predecessor_and_preserves_its_identity(self):
        from executor import native_prepare_profile

        stamp = int(self.now.timestamp())
        old, files = self.package(trained=stamp - 20)
        install_holdout_receipt(self.consumer, old, self.profile, files, self.now, self.expiry)
        incumbent = self.prepare(old)
        new, files = self.package(trained=stamp - 10)
        different_recipe, _ = self.package(trained=stamp - 5, threshold=2)
        changed_fit, changed_files = self.package(trained=stamp - 1, fit=-10)
        fixed = Path(incumbent['account_gate_scope']['live_switch_file'])
        originals = {
            fixed: {'phase': 'ON', 'enabled': True, 'manage_existing': True,
                    'run_id': incumbent['run_id'], 'package_sha256': old},
            fixed.with_name('native_live_runtime.json'): {'selected_package_sha256': old},
        }
        original_reader = native_prepare_profile.protected

        def read_fixture(path, **kwargs):
            if Path(path) not in originals:
                return original_reader(path, **kwargs)
            target = self.root / Path(path).name
            target.write_bytes(canonical(originals[Path(path)]))
            target.chmod(0o600)
            return original_reader(target, **kwargs)

        with patch.object(native_prepare_profile, 'protected', side_effect=read_fixture):
            with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                self.prepare(new)  # A locally selected PREPARED row has not actually run.
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (old,))
            with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                self.prepare(different_recipe)
            for digest in (new, changed_fit):
                with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                    self.prepare(digest)
            with self.consumer.connect() as c:
                signed, payloads = self.consumer._verified_package(new, self.now)
                decision = self.consumer._rollover_proof(c, signed, payloads,
                                                         dict(incumbent, package_sha256=new), self.now)
            self.assertIsNotNone(decision)
            path, body = install_holdout_receipt(self.consumer, new, self.profile, files, self.now, self.expiry)
            path.write_bytes(canonical(dict(body, kind=RENEWAL, decision=decision)))
            wrong, bad_body = install_holdout_receipt(self.consumer, changed_fit, self.profile, changed_files,
                                                      self.now, self.expiry)
            wrong.write_bytes(canonical(dict(bad_body, kind=RENEWAL, decision=decision)))
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_binding'):
                self.prepare(changed_fit)
            following = self.prepare(new)
            self.assertEqual(following['live_entry_admission']['kind'], RENEWAL)
            with self.assertRaisesRegex(ContractError, 'live_renewal_selection_predecessor_changed'):
                self.consumer.check_live_selection(new, now=self.now, predecessor='a' * 64)
            self.consumer.check_live_selection(new, now=self.now, predecessor=old)
