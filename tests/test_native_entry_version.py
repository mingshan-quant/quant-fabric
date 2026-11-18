"""Real TEST signing/intake/preparation. No engine, account grant or venue call."""
import ast
import copy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from executor.freqtrade_consumer import Consumer
from executor.intake_v1 import Intake, unpack
from executor.native_entry_version import prepared_entry_data, projection
from executor import native_entry_version as entry
from executor.position_policy import dynamic_policy
from producer.contract_v1 import ContractError, canonical
from producer import contract_v1 as contract
from producer.freqai_frozen_strategy import render
from producer.package_v1 import build
from producer import freqai_research as F
from tests.test_freqai_frozen_strategy import exports
from tests.test_r55_ft10_execution import profile
from tools.build_input_support import build as build_support


NOW = datetime(2026, 11, 18, 14, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]
PRODUCER = 'TEST-entry-version'
stamp = lambda t: t.isoformat().replace('+00:00', 'Z')


def mutate_export(source, change):
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.Assign)
                and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'FROZEN_EXPORTS')
    models = ast.literal_eval(node.value)
    for model in models.values():
        change(model)
        model['export_sha256'] = F.digest({k: v for k, v in model.items() if k != 'export_sha256'})
    lines = source.splitlines(keepends=True)
    return (b''.join(lines[:node.lineno-1]) + ('FROZEN_EXPORTS = '+repr(models)+'\n').encode()
            + b''.join(lines[node.end_lineno:]))


class ContractClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


class EntryVersion(unittest.TestCase):
    def setUp(self):
        clock = patch.object(contract, 'datetime', ContractClock)
        clock.start()
        self.addCleanup(clock.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.key = Ed25519PrivateKey.generate()  # Only an ephemeral TEST signer.
        self.intake = Intake(self.root / 'intake')
        self.consumer = Consumer(self.intake, self.root / 'consumer')
        support = self.root / 'support'
        cfg = dict(schema_version=1, environment='TEST', exchange='binance',
            account_id='SYNTHETIC_ENTRY_VERSION', source_commit='a'*40, signal_ttl_seconds=60,
            daily_diagnostic=False, legacy_run_ids=[], support_directory=str(support),
            support_sha256=build_support(ROOT, support), execution_profile=profile(),
            account_policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60),
            simulation_wallet='2500')
        self.profile = self.root / 'profile.json'
        self.profile.write_bytes(canonical(cfg))
        self.profile.chmod(0o444)
        self.models = exports()
        old_raw = self.package('old', fee_end=600, model_end=getattr(self, 'original_model_end', 7200))
        manifest, _ = unpack(old_raw)
        public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.intake.register(PRODUCER, public, manifest,
            trusted_receipt_sha256=sha256(b'EPHEMERAL_TEST_REGISTRATION').hexdigest(), receiver='Main')
        self.writer = self.prepare(old_raw, NOW + timedelta(seconds=1))
        # Initial synthetic writer state before any order. No existing run is promoted.
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",
                      (self.writer['package_sha256'],))
        self.now = NOW + timedelta(seconds=601)

    def tearDown(self):
        self.tmp.cleanup()

    def package(self, label, *, models=None, pairs=None, fee_end=1200, model_end=7200,
                mutate_source=None, fee_mutation=None):
        models = copy.deepcopy(self.models if models is None else models)
        pairs = list(models) if pairs is None else pairs
        observations = {pair: {'60': dict(complete=True, source_ref='EPHEMERAL_TEST_FEES',
            observed_at=stamp(NOW), valid_until=stamp(NOW + timedelta(seconds=fee_end)),
            **{side: dict(entry_fee_rate=.0005, exit_fee_rate=.0005, funding_cost_rate=None)
               for side in ('long', 'short')})} for pair in models}
        if fee_mutation:
            fee_mutation(observations)
        source = render(models, observations,
            valid_until={p: stamp(NOW + timedelta(seconds=model_end)) for p in models}).encode()
        if mutate_source:
            source = mutate_source(source)
        evidence = dict(data_interval='ISOLATED_TEST', data_sha256='0'*64,
            freqtrade_version='2026.10', fee_basis='TEST_ESTIMATE', funding_basis='TEST_UNKNOWN',
            trade_count='UNKNOWN', profit=0, max_drawdown=0, walk_forward='UNKNOWN',
            double_cost='UNKNOWN', lookahead='UNKNOWN', recursive='UNKNOWN', decision='TEST',
            generated_at=stamp(NOW))
        folder = self.root / ('source-' + label)
        folder.mkdir()
        files = {'strategy.py': source, 'params.json': canonical({}),
            'config_fragment.json': canonical(dict(pairs=pairs, timeframe='1m',
                trading_mode='futures', margin_mode='isolated', leverage_max='EXCHANGE')),
            'evidence.json': canonical(evidence)}
        for name, raw in files.items():
            (folder / name).write_bytes(raw)
        return build(folder, dict(schema_version=1, producer_id=PRODUCER, package_version=label,
            test=True, strategy_class='QFThinNRFrozenRidge', generated_at=stamp(NOW),
            expires_at=stamp(NOW + timedelta(seconds=600 if label == 'old' else 1200))), self.key)

    def prepare(self, raw, at=None):
        receipt = self.intake.package(raw)
        record = self.consumer.prepare(receipt['manifest_sha256'], now=at or self.now,
                                       native_profile=self.profile)
        return self.consumer._authoritative(record)

    def verify(self, candidate, *, now=None):
        return prepared_entry_data(self.consumer, self.writer, candidate['package_sha256'],
                                   now=now or self.now)

    def test_verified_fee_refresh_keeps_original_writer_and_candidate_prepared(self):
        candidate = self.prepare(self.package('new-fees'))
        with self.consumer.connect() as c:
            before = c.execute('SELECT * FROM runs ORDER BY digest').fetchall()
        ready = self.verify(candidate)
        self.assertFalse(ready['model_changed'])
        self.assertEqual(ready['evidence_scope'], 'PREPARED_SIGNATURE_SNAPSHOT_NOT_PERMIT')
        self.assertEqual(ready['identity']['writer_run_id'], self.writer['run_id'])
        self.assertEqual(ready['identity']['candidate_run_id'], candidate['run_id'])
        self.assertLess(self.writer['expires_at'], stamp(self.now))
        self.assertNotEqual(self.writer['run_id'], candidate['run_id'])
        with self.consumer.connect() as c:
            self.assertEqual(before, c.execute('SELECT * FROM runs ORDER BY digest').fetchall())
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',
                (candidate['package_sha256'],)).fetchone()[0], 'PREPARED')

    def test_fee_only_and_legal_subset_are_distinct_valid_data_not_new_writer(self):
        fee_only = self.prepare(self.package('new-fees'))
        self.assertFalse(self.verify(fee_only)['model_changed'])
        pair = next(iter(self.models))
        subset = self.prepare(self.package('subset', models={pair: self.models[pair]}))
        self.assertEqual(self.verify(subset)['identity']['pairs'], [pair])
        self.assertFalse(self.verify(subset)['model_changed'])
        full_maps = self.prepare(self.package('subset-full-maps', pairs=[pair]))
        selected = self.verify(full_maps)
        self.assertEqual(set(selected['data']['FROZEN_EXPORTS']), {pair})
        self.assertFalse(selected['model_changed'])
        self.assertTrue(selected['scope_changed'])
        self.assertEqual(self.writer['pairs'], list(self.models))

    def test_unproven_new_checkpoint_and_metadata_rename_are_not_model_origins(self):
        renamed = self.prepare(self.package('renamed', mutate_source=lambda raw:
            mutate_export(raw, lambda model: model.update(
                model_version='renamed_'+str(model['trained_timestamp']), configuration_sha256='4'*64))))
        with self.assertRaisesRegex(ContractError, 'checkpoint_projection_changed'):
            self.verify(renamed)
        def train(model):
            model['coefficients'][0][0] += .1
            model['native_files']['model']['sha256'] = '3'*64
        candidate = self.prepare(self.package('new-model', mutate_source=lambda raw: mutate_export(raw, train)))
        with self.assertRaisesRegex(ContractError, 'model_origin_required'):
            self.verify(candidate)

    def test_original_absolute_model_lifetime_cannot_be_extended(self):
        candidate = self.prepare(self.package('longer-model', model_end=7201))
        with self.assertRaisesRegex(ContractError, 'model_lifetime_extension'):
            self.verify(candidate)
        # Same checkpoint already expired, despite a fresh fee/manifest. The
        # source of the old deadline remains original signed data.
        case = EntryVersion('runTest')
        case.original_model_end = 600
        case.setUp()
        try:
            candidate = case.prepare(case.package('post-model-expiry', model_end=1200))
            with self.assertRaisesRegex(ContractError, 'model_lifetime_extension'):
                case.verify(candidate)
        finally:
            case.tearDown()
            case.doCleanups()

    def test_signed_schema_or_callback_version_error_is_rejected(self):
        for label, mutation, reason in (
                ('bad-schema', lambda m: m.update(schema='BROKEN'), 'numerical_contract'),
                ('no-version', lambda m: m.pop('model_version'), 'model_version')):
            with self.subTest(label=label):
                candidate = self.prepare(self.package(label,
                    mutate_source=lambda raw: mutate_export(raw, mutation)))
                with self.assertRaisesRegex(ContractError, reason):
                    self.verify(candidate)

    def test_writer_stopped_during_signature_verification_does_not_return_material(self):
        candidate = self.prepare(self.package('concurrent-stop'))
        check = entry._data_clocks
        def stop(*args, **kw):
            check(*args, **kw)
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='STOPPED' WHERE digest=?",
                          (self.writer['package_sha256'],))
        with patch.object(entry, '_data_clocks', side_effect=stop):
            with self.assertRaisesRegex(ContractError, 'original_binding_changed_during_read'):
                self.verify(candidate)

    def test_changed_exit_or_extra_python_is_not_imported(self):
        marker = self.root / 'MUST_NOT_EXECUTE'
        hostile = self.prepare(self.package('changed-exit',
            mutate_source=lambda raw: raw.replace(b'timedelta(minutes=60)', b'timedelta(minutes=5)')))
        with self.assertRaisesRegex(ContractError, 'execution_template_changed'):
            self.verify(hostile)
        other = self.prepare(self.package('extra-python', mutate_source=lambda raw:
            ("from pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('BAD')\n").encode() + raw))
        with self.assertRaisesRegex(ContractError, 'execution_template_changed'):
            self.verify(other)
        self.assertFalse(marker.exists())

    def test_candidate_does_not_gain_ttl_or_reuse_changed_writer(self):
        candidate = self.prepare(self.package('expiry'))
        with self.assertRaisesRegex(ContractError, 'manifest_expired_or_future'):
            self.verify(candidate, now=NOW + timedelta(seconds=1200))
        original = self.writer
        self.writer = dict(original, expires_at=stamp(NOW + timedelta(hours=10)))
        with self.assertRaisesRegex(ContractError, 'original_running_writer_required'):
            self.verify(candidate)
        self.writer = original
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='STOPPED' WHERE digest=?", (original['package_sha256'],))
        with self.assertRaisesRegex(ContractError, 'original_running_writer_required'):
            self.verify(candidate)

    def test_signature_is_reverified_even_if_prepared_files_still_match(self):
        raw = self.package('bad-signature')
        candidate = self.prepare(raw)
        manifest, files = unpack(raw)
        manifest['signature'] = '0' * 128
        changed = io.BytesIO()
        with zipfile.ZipFile(changed, 'w') as z:
            for name, data in files.items():
                z.writestr(name, data)
            z.writestr('manifest.json', canonical(manifest))
        with self.intake.connect() as c:
            c.execute('UPDATE packages SET archive=?,manifest=? WHERE digest=?',
                (changed.getvalue(), canonical(manifest), candidate['package_sha256']))
        with self.assertRaisesRegex(ContractError, 'signature_invalid'):
            self.verify(candidate)

    def test_prepared_file_tamper_does_not_change_verified_data(self):
        candidate = self.prepare(self.package('changed-prepared'))
        path = self.consumer.directory / candidate['package_sha256'] / 'input/strategies/strategy.py'
        path.chmod(0o600)
        path.write_bytes(path.read_bytes() + b'\n# changed\n')
        with self.assertRaisesRegex(ContractError, 'prepared_input_changed'):
            self.verify(candidate)

    def test_fee_and_model_evidence_must_cover_manifest_not_only_current_time(self):
        candidate = self.prepare(self.package('fee-short', fee_end=700))
        with self.assertRaisesRegex(ContractError, 'fee_clock'):
            self.verify(candidate)
        candidate = self.prepare(self.package('model-short', model_end=700))
        with self.assertRaisesRegex(ContractError, 'model_clock'):
            self.verify(candidate)

    def test_oversized_signed_fee_is_candidate_rejection_not_scan_exception(self):
        def huge(costs):
            next(iter(costs.values()))['60']['long']['entry_fee_rate'] = 10**400
        candidate = self.prepare(self.package('oversized-fee', fee_mutation=huge))
        with self.assertRaisesRegex(ContractError, 'fee_rates'):
            self.verify(candidate)

    def test_literals_cannot_hide_code_or_duplicate_assignment(self):
        candidate = self.prepare(self.package('literal-source'))
        source = (self.consumer.directory / candidate['package_sha256'] / 'input/strategies/strategy.py').read_bytes()
        with self.assertRaisesRegex(ContractError, 'literal_declaration'):
            projection(source + b'\nFROZEN_EXPORTS = {}\n')
        with self.assertRaisesRegex(ContractError, 'literal_required'):
            projection(b'FROZEN_EXPORTS = dict()\nCOMMISSION_OBSERVATIONS = {}\nMODEL_VALID_UNTIL = {}\n')


if __name__ == '__main__':
    unittest.main()
