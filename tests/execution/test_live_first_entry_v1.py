from datetime import datetime, timedelta, timezone
from base64 import b64encode
from contextlib import nullcontext
import ast
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from executor.freqtrade_consumer import Consumer
from executor.intake_v1 import Intake, unpack
from executor.live_first_entry_v1 import (DEVELOPMENT, DEVELOPMENT_FREEZE, HISTORICAL_FREEZE, HOLDOUT, PROBE, RENEWAL,
                                         R1314_TRAINER_OBSERVATION,
                                         holdout_candidate_sha256, is_forward_checkpoint,
                                         rolling_checkpoint_identity)
from executor.native_test_rotation import PENDING_LIVE_RECEIPT, _candidate, atomic
from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy
from producer.contract_v1 import ContractError, canonical, sha256
from producer.freqai_fit_observation import FIT_METADATA, fitted_weights_sha256
from producer.freqai_research import AFFINE_FEATURES, AFFINE_LABELS, digest as export_digest
from producer.package_v1 import build


def checkpoint(stamp=100, *, configuration='1' * 64, threshold=1, experiment='registered',
               account='account-a', extra='', fit=None, lifetime=60, signed_files=False, native_originals=None,
               origin='b'*64, trainer='a'*64, observer='b'*64, recipe_sources=None, costs=None):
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
    if native_originals is not None:
        _native_fit_fixture(model, native_originals, trainer, observer, recipe_sources)
    fee = dict(mode='ROOT_CURRENT_V1', account_scope=['LIVE', 'binance', account],
               reader_source_commit='a' * 40, model_valid_until={pair: deadline})
    if costs is None:
        costs = {'60': {'complete': True, 'long': {'entry_fee_rate': 0.0003},
                       'short': {'entry_fee_rate': 0.0003}}}
    source = (f'FROZEN_EXPORTS = { {pair: model}!r}\n'
              f'COMMISSION_OBSERVATIONS = { {pair: costs}!r}\n'
              f'MODEL_VALID_UNTIL = { {pair: deadline}!r}\n'
              f'EXECUTION_COMMISSION_READ = {fee!r}\n'
              f'class Frozen:\n    threshold = {threshold!r}\n{extra}')
    evidence = dict(qualification='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION',
                    origin_trial_record_id=origin, experiment_id=experiment, freqtrade_version='2026.10')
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


def _native_fit_fixture(model, originals, trainer, observer, recipe_sources):
    """Build one fixture's original bytes before serializing its signed export."""
    stamp = model['trained_timestamp']
    clock = lambda seconds: datetime.fromtimestamp(stamp - seconds, timezone.utc).isoformat()
    weights = [[(float(model['coefficients'][0]) + i + j)/100.0 for j in range(7)] for i in range(4)]
    model.update(features=list(AFFINE_FEATURES), targets=list(AFFINE_LABELS),
                 coefficients=weights, intercept=[0.0]*4,
                 sources={'freqai_research.py': '1'*64, 'freqai_multi_target_strategy.py': '2'*64,
                          **(recipe_sources or {}), 'freqai/QFMultiTargetRegressor.py': trainer})
    proof = dict(schema_version=1, pair=model['pair'], trained_cutoff=stamp,
                 training_source_sha256=trainer, observer_source_sha256=observer,
                 first_candle_open=clock(15_000), last_candle_open=clock(14_700),
                 dates_sha256='c'*64, date_alignment='SHARED_INDEX',
                 features=dict(shape=[6, 7], columns=list(AFFINE_FEATURES), sha256='d'*64),
                 labels=dict(shape=[6, 4], columns=list(AFFINE_LABELS), sha256='e'*64),
                 weights=dict(shape=[6], columns=[], sha256='f'*64),
                 fitted_weights_sha256=fitted_weights_sha256(weights, model['intercept']))
    metadata = canonical(dict(model_filename=model['model_version'], training_features_list=model['features'],
                              label_list=model['targets'], **{FIT_METADATA: proof}))
    metadata_pin = sha256(metadata)
    model['native_files'] = {'metadata': dict(bytes=len(metadata), sha256=metadata_pin,
                                               filename=model['model_version']+'_metadata.json')}
    model['export_sha256'] = export_digest({k: v for k, v in model.items() if k != 'export_sha256'})
    originals.update({
        'source_pins.json': canonical(dict(schema_version=1, trainer_source_sha256=trainer,
                                           observer_source_sha256=observer)),
        model['export_sha256']+'.export.json': json.dumps(model, sort_keys=True).encode(),
        metadata_pin+'.metadata.json': metadata,
    })


class RollingCheckpointIdentity(unittest.TestCase):
    def test_cost_shape_and_unverified_fee_consumer_remain_bound(self):
        complete = {'complete': True, 'long': {'entry_fee_rate': 0.0003}, 'short': {'entry_fee_rate': 0.0003}}
        for invalid in (dict(complete, complete=False), dict(complete, short=None)):
            with self.subTest(invalid=invalid):
                self.assertIsNone(checkpoint(costs={'60': invalid}))
        candidate = checkpoint(110, costs={'60': dict(complete, short={'entry_fee_rate': 0.02})})
        self.assertFalse(is_forward_checkpoint(candidate, checkpoint(), observed_at=120))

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


def install_holdout_receipt(consumer, digest, profile, files, now, valid_until, *, historical=False, engine=None):
    """Fixture-only custody of a synthetic positive frozen report."""
    stamp = lambda ts: ts.isoformat().replace('+00:00', 'Z')
    directory = consumer.directory / 'live_entry_receipts'
    directory.mkdir(mode=0o700, exist_ok=True)
    originals = directory / 'originals'
    originals.mkdir(mode=0o700, exist_ok=True)
    receipt = directory / (digest + '.json')
    preregistered, start, end = (now - timedelta(days=days) for days in (4, 3, 1))
    training = None
    for statement in ast.parse(files['strategy.py']).body:
        if isinstance(statement, ast.Assign) and any(isinstance(target, ast.Name) and target.id == 'FROZEN_EXPORTS'
                                                   for target in statement.targets):
            models = ast.literal_eval(statement.value)
            training = datetime.fromtimestamp(max(model['trained_timestamp'] for model in models.values()), timezone.utc)
            preregistered, start, end = (training + timedelta(seconds=i) for i in (0, 1, 2))
    if historical:
        preregistered = end + (now - end) / 2
    costs = dict(gross_usdt='1.00', commission_usdt='0.25', funding_usdt='-0.10', slippage_usdt='0.10', unfilled_usdt='0.05')
    model = canonical(dict(schema='qf.live.holdout-cost-model.v1', evaluator_sha256='a' * 64,
        commission_multiplier=2, coverage=dict(commission='QUOTE_COMMISSION_PER_FILL', funding='SIGNED_SETTLEMENT',
            slippage='DEBIT_OUTSIDE_REFERENCE_GROSS', unfilled='COST_ON_ALL_ELIGIBLE_UNFILLED')))
    history = {'history_sha256': 'c' * 64} if historical else {}
    if engine is None:
        engine = json.loads(files['evidence.json'])['freqtrade_version']
    engine_scope = {'engine': engine} if engine != '2026.10' else {}
    freeze = canonical(dict(schema=HISTORICAL_FREEZE if historical else 'qf.live.holdout-freeze.v1',
        candidate_sha256=holdout_candidate_sha256(files),
        cost_model_sha256=sha256(model), preregistered_at=stamp(preregistered), start=stamp(start), end=stamp(end),
        training_cutoff=stamp(training) if training is not None else 'NOT_APPLICABLE', **history, **engine_scope))
    native = canonical(dict(schema='qf.live.holdout-cost-result.v2' if historical else 'qf.live.holdout-cost-result.v1',
        freeze_sha256=sha256(freeze), cost_model_sha256=sha256(model), evaluator_sha256='a' * 64,
        **costs, **history, **engine_scope))
    manifest, _ = consumer._verified_package(digest, now)
    strategy = manifest['strategy_class']
    csv = ('filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'
           f'strategy.py,{strategy},False,14,0,0,\n')
    diagnostics = canonical(dict(schema='qf.live.holdout-diagnostics.v1', freeze_sha256=sha256(freeze),
        strategy=strategy, engine=engine, lookahead=dict(exit_code=0, csv=csv),
        recursive=dict(exit_code=0, stdout='', stderr='No variance on indicator(s) found due to recursive formula.\n'
                                                      'No lookahead bias on indicators found.\n')))
    def save(raw):
        original = originals / (sha256(raw) + '.json')
        original.write_bytes(raw)
        original.chmod(0o600)
    for raw in (native, freeze, model, diagnostics):
        save(raw)
    registration = consumer.register_live_holdout(sha256(freeze), clock=lambda: preregistered, source='d' * 40)
    exposure_pin = {}
    if historical:
        exposure = canonical(dict(schema='qf.live.holdout-first-exposure.v1', freeze_sha256=sha256(freeze),
            registration_sha256=registration, first_exposure_at=stamp(now - timedelta(seconds=1)), **history))
        save(exposure)
        exposure_pin['exposure_sha256'] = sha256(exposure)
    evaluation = canonical(dict(schema='qf.live.holdout-evaluation.v2', freeze_sha256=sha256(freeze),
        evaluated_at=stamp(now), raw_evaluation_sha256=sha256(native), diagnostics_sha256=sha256(diagnostics),
        lookahead='PASS', recursive='PASS', **exposure_pin))
    save(evaluation)
    decision = dict(preregistered_at=stamp(preregistered), start=stamp(start),
                    end=stamp(end), registration_sha256=registration, net_usdt='0.25', costs=[
                        'DOUBLE_TRADING_FEES', 'FUNDING', 'SLIPPAGE', 'UNFILLED_OPPORTUNITIES'], **exposure_pin)
    body = dict(schema_version=1, kind=HOLDOUT, package_sha256=digest, profile_sha256=sha256(profile.read_bytes()),
                evidence_sha256=sha256(files['evidence.json']), original_sha256=sha256(evaluation),
                valid_until=valid_until, decision=decision)
    receipt.write_bytes(canonical(body))
    receipt.chmod(0o600)
    return receipt, body


def install_development_originals(consumer, files, now, *, gross='1.00', recursive_pair='BNB/USDT:USDT',
                                  recursive_pairs=None, recursive_stdout=''):
    directory = consumer.directory / 'live_entry_receipts/originals'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def save(document):
        raw = canonical(document)
        pin = sha256(raw)
        path = directory / (pin + '.json')
        path.write_bytes(raw)
        path.chmod(0o600)
        return pin

    def stamp(days):
        return (now - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')

    evaluator = 'a' * 64
    history = 'c' * 64
    model = save(dict(schema='qf.live.development-cost-model.v1', evaluator_sha256=evaluator,
                      commission_multiplier=2, coverage=dict(commission='QUOTE_COMMISSION_PER_FILL',
                          funding='SIGNED_SETTLEMENT', slippage='TO_MEASURE_LIVE', unfilled='TO_MEASURE_LIVE')))
    frozen = save(dict(schema=DEVELOPMENT_FREEZE, engine='2026.11',
        candidate_sha256=holdout_candidate_sha256(files), cost_model_sha256=model,
        preregistered_at=stamp(1), start=stamp(14), end=stamp(2), training_cutoff='NOT_APPLICABLE',
        history_sha256=history))
    native = save(dict(schema='qf.live.development-cost-result.v1', freeze_sha256=frozen,
        cost_model_sha256=model, evaluator_sha256=evaluator, engine='2026.11', history_sha256=history,
        gross_usdt=gross, commission_usdt='0.25', funding_usdt='-0.10'))
    csv = ('filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'
           'strategy.py,DiagnosticStrategy,False,14,0,0,\n')
    def diagnostics_pair(pair):
        return dict(exit_code=0, stdout=recursive_stdout, stderr=
            f'logger - INFO - Using pair {pair} only for recursive analysis. Replacing whitelist.\n'
            'No variance on indicator(s) found due to recursive formula.\n'
            'No lookahead bias on indicators found.\n')

    recursive = ({pair: diagnostics_pair(pair) for pair in recursive_pairs} if recursive_pairs is not None
                 else {recursive_pair: diagnostics_pair('BNB/USDT:USDT')})
    diagnostics = save(dict(schema='qf.live.development-diagnostics.v1', freeze_sha256=frozen,
        strategy='DiagnosticStrategy', engine='2026.11', lookahead=dict(exit_code=0, csv=csv),
        recursive=recursive))
    evaluation = save(dict(schema='qf.live.development-evaluation.v1', freeze_sha256=frozen,
        evaluated_at=stamp(0), raw_evaluation_sha256=native, diagnostics_sha256=diagnostics,
        lookahead='PASS', recursive='PASS'))
    return frozen, evaluation


def install_probe_originals(consumer, files, now, *, changes=None, registered_sampling=True):
    """Custody a synthetic cost-only experiment before its candidate is signed."""
    root = consumer.directory / 'live_entry_receipts' / 'originals'
    root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def save(name, raw):
        path = root / name
        path.write_bytes(raw)
        path.chmod(0o600)
        return path

    def stamp(seconds):
        return (now + timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')

    experiment = 'probe-original'
    locator = 'SYNTHETIC_OWNER_COST_PROBE#1'
    pairs = json.loads(files['config_fragment.json'])['pairs']
    trial = dict(classification='FREQAI_EXPERIMENT', experiment_id=experiment,
                 result=dict(classification='FORWARD_PREREGISTRATION', experiment_id=experiment,
                             at=stamp(-120), pairs=pairs))
    if registered_sampling:
        trial['result']['execution_cost_sampling'] = dict(
            purpose=PROBE, authorization_source=locator, entry_sizing=MINIMUM_ENTRY_SIZING,
            start=stamp(-15), end=stamp(60))
    trial['record_id'] = sha256(canonical(trial))
    raw = canonical(trial)
    prereg_pin = sha256(raw)
    prereg = save(prereg_pin + '.json', raw)
    text = b'Synthetic permission for venue-minimum execution-cost collection only.\n'
    source_pin = sha256(text)
    source = save(source_pin + '.owner.txt', text)
    authority = save(sha256(locator.encode()) + '.probe-authority.json', canonical(dict(
        schema='qf.live.probe-authority.v1', source=locator, source_sha256=source_pin,
        purpose=PROBE, entry_sizing=MINIMUM_ENTRY_SIZING)))
    plan = dict(schema='qf.live.cost-probe-plan.v1', experiment_id=experiment,
                origin_trial_record_id=trial['record_id'], prereg_sha256=prereg_pin,
                authorization_source=locator, candidate_sha256=holdout_candidate_sha256(files),
                pairs=pairs, entry_sizing=MINIMUM_ENTRY_SIZING, purpose=PROBE, start=stamp(-5), end=stamp(45))
    plan.update(changes or {})
    pin = sha256(canonical(plan))
    plan_path = save(pin + '.json', canonical(plan))
    consumer.register_live_probe(pin, clock=lambda: now - timedelta(seconds=60), source='d' * 40)
    registration = root / (pin + '.probe-registration.json')
    scope = dict(purpose=PROBE, experiment_id=experiment, origin_trial_record_id=trial['record_id'], source=locator)
    evidence = dict(qualification=PROBE, formal_qualification='NOT_GRANTED', experiment_id=experiment,
                    origin_trial_record_id=trial['record_id'], execution_probe=scope,
                    forward_refs=dict(prereg_ref=dict(sha256=prereg_pin, record_digest_algorithm='CORE_CANONICAL_V1')))
    return SimpleNamespace(evidence=evidence, pin=pin, plan=plan_path, end=plan['end'], prereg=prereg,
                           registration=registration, authority=authority, source=source)


class LiveFirstPreparation(unittest.TestCase):
    def setUp(self):
        from test_live_execution import LivePreparation

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.expiry = (self.now + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.key = Ed25519PrivateKey.generate()
        ledgers = self.root / '14_ledgers'
        self.store = Intake(ledgers / 'research_intake_v1')
        self.consumer = Consumer(self.store, ledgers / 'research_live_consumer_v1')
        self.profile = LivePreparation.make_profile(self)
        settings = json.loads(self.profile.read_bytes())
        settings.update(account_policy=dynamic_policy(), entry_sizing=MINIMUM_ENTRY_SIZING)
        self.profile.write_bytes(canonical(settings))
        self.native_originals = {}

    def package(self, *, diagnostic=False, plan_changes=None, registered_sampling=True, qualified=True,
                trained=None, threshold=1, fit=None, origin='b'*64, trainer='a'*64, observer='b'*64, recipe_sources=None,
                development=False, nominate=None):
        from test_freqtrade_consumer import IntakeFixture

        package = Path(tempfile.mkdtemp(dir=self.root))
        fixture = IntakeFixture(package / 'fixture.sqlite3')
        _, manifest, files = fixture.add()
        source = package / 'signed'
        source.mkdir()
        evidence = json.loads(files['evidence.json'])
        evidence['freqtrade_version'] = '2026.11' if development else '2026.10'
        if development:
            evidence.update(qualification=DEVELOPMENT, formal_qualification='NOT_GRANTED')
        if qualified:
            evidence.update(lookahead='PASS', recursive='PASS')
        if trained is not None:
            originals = {}
            model = checkpoint(trained, threshold=threshold, fit=(trained % 1_000) / 100 if fit is None else fit,
                               signed_files=True, native_originals=originals, origin=origin, trainer=trainer,
                               observer=observer, recipe_sources=recipe_sources)
            evidence.update(json.loads(model['evidence.json']))
            files['strategy.py'] = b'\n'.join(line for line in model['strategy.py'].splitlines()
                                              if not line.startswith(b'EXECUTION_COMMISSION_READ = '))
            fragment = dict(json.loads(files['config_fragment.json']), pairs=['ETH/USDT:USDT'])
            files['config_fragment.json'] = canonical(fragment)
        files['config_fragment.json'] = canonical(dict(json.loads(files['config_fragment.json']), leverage_max='EXCHANGE'))
        if diagnostic:
            self.probe = install_probe_originals(self.consumer, files, self.now, changes=plan_changes,
                                                 registered_sampling=registered_sampling)
            evidence.update(self.probe.evidence)
        files['evidence.json'] = json.dumps(evidence).encode()
        for name, data in files.items():
            (source / name).write_bytes(data)
        meta = {k: v for k, v in manifest.items() if k not in ('signature', 'files')}
        meta.update(generated_at=self.now.strftime('%Y-%m-%dT%H:%M:%SZ'), expires_at=self.expiry)
        if trained is not None:
            meta.update(strategy_class='Frozen', package_version=f'checkpoint-{trained}-{threshold}')
        if nominate:
            meta.update(package_version=nominate(meta, files))
        raw = build(source, meta, self.key)
        signed, _ = unpack(raw)
        self.store.register(signed['producer_id'], self.key.public_key().public_bytes_raw().hex(), signed,
                            trusted_receipt_sha256='b' * 64, receiver='Main')
        result = self.store.package(raw)
        if trained is not None:
            self.native_originals[result['receipt_id'].removeprefix('package-')] = originals
        self.assertEqual(result['status'], 'VERIFIED')
        return result['receipt_id'].removeprefix('package-'), files

    def prepare(self, digest):
        return self.consumer.prepare(digest, now=self.now, native_profile=self.profile, execution_mode='LIVE')

    def development_package(self, *, nominate=None):
        from executor.account_native_client import OFFICIAL_FT11_ENGINE
        from test_r55_ft10_execution import profile as execution_profile

        settings = json.loads(self.profile.read_bytes())
        settings['execution_profile'] = execution_profile(OFFICIAL_FT11_ENGINE)
        self.profile.write_bytes(canonical(settings))
        return self.package(development=True, nominate=nominate)

    def nominated_development(self, *, extra_days=0, change=None, version=None):
        """Two independently positive assessments of the same frozen inputs."""
        def nominate(meta, files):
            frozen, self.chosen = install_development_originals(self.consumer, files, self.now)
            other, self.alternative = install_development_originals(self.consumer, files, self.now, gross='1.01')
            self.assertEqual(frozen, other)
            self.assertNotEqual(self.chosen, self.alternative)
            registration = self.consumer.register_live_holdout(
                frozen, source='d' * 40, clock=lambda: self.now, kind=DEVELOPMENT)
            cutoff = self.now + timedelta(hours=1, days=extra_days)
            request = dict(schema='qf.native.development-package.v1',
                           strategy_class=meta['strategy_class'], not_after=cutoff.strftime('%Y-%m-%dT%H:%M:%SZ'),
                           files={name: sha256(raw) for name, raw in files.items()},
                           freeze_sha256=frozen, registration_sha256=registration, evaluation_sha256=self.chosen)
            if change:
                request.update(change)
            self.original = canonical(request)
            return version if version is not None else 'development-' + sha256(self.original)

        digest, _ = self.development_package(nominate=nominate)
        self.target = self.consumer.live_entry_receipt_path(digest)
        self.request = self.target.parent / 'originals' / (sha256(self.original) + '.json')
        self.publish = lambda pin: self.consumer.publish_live_holdout(
            digest, self.profile, now=self.now, evaluation_sha256=pin, kind=DEVELOPMENT)

    def test_development_malformed_nomination_is_not_a_legacy_package(self):
        self.nominated_development(version='development-exact')
        with self.assertRaisesRegex(ContractError, 'live_development_request_binding'):
            self.publish(self.chosen)
        self.assertFalse(self.target.exists())

    def test_development_rejects_a_different_positive_evaluation_before_writing(self):
        self.nominated_development()
        with self.assertRaisesRegex(ContractError, 'live_development_request_binding'):
            self.publish(self.alternative)
        self.assertFalse(self.target.exists())
        pin = self.publish(self.chosen)
        identity = self.target.stat()
        self.assertEqual(pin, self.publish(self.chosen))
        self.assertEqual(identity.st_ino, self.target.stat().st_ino)
        self.assertEqual(sha256(self.target.read_bytes()), pin)
        self.assertEqual(json.loads(self.target.read_bytes())['original_sha256'], self.chosen)

    def test_development_shortened_expiry_needs_the_original_nomination(self):
        self.nominated_development(extra_days=31)
        with self.assertRaisesRegex(ContractError, 'live_development_request_binding'):
            self.publish(self.chosen)
        self.assertFalse(self.target.exists())
        self.request.write_bytes(self.original)
        self.request.chmod(0o600)
        with self.assertRaisesRegex(ContractError, 'live_development_request_binding'):
            self.publish(self.alternative)
        self.assertFalse(self.target.exists())
        self.publish(self.chosen)
        self.assertEqual(json.loads(self.target.read_bytes())['valid_until'], self.expiry)

    def test_development_protected_nomination_cannot_substitute_registration(self):
        self.nominated_development(change={'registration_sha256': '0' * 64})
        self.request.write_bytes(self.original)
        self.request.chmod(0o600)
        with self.assertRaisesRegex(ContractError, 'live_development_request_binding'):
            self.publish(self.chosen)
        self.assertFalse(self.target.exists())

    def test_development_protected_nomination_cannot_extend_authority(self):
        self.nominated_development(extra_days=-1)
        self.request.write_bytes(self.original)
        self.request.chmod(0o600)
        with self.assertRaisesRegex(ContractError, 'live_development_request_binding'):
            self.publish(self.chosen)
        self.assertFalse(self.target.exists())

    def test_development_minimum_requires_custody_and_reopens_exact_prepared_binding(self):
        from contextlib import nullcontext
        from executor.live_ctl import Controller

        digest, files = self.development_package()
        frozen, evaluation = install_development_originals(self.consumer, files, self.now)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.prepare(digest)
        controller = Controller(root=self.root, clock=lambda: self.now)
        source = 'd' * 40
        with (patch.object(controller, '_admission_publisher',
                           side_effect=lambda *_: nullcontext((self.consumer, self.profile))),
              patch.object(controller, 'holdout_custody_ready') as custody):
            with self.assertRaisesRegex(ContractError, 'live_minimum_evidence_scope'):
                controller.register_holdout(source, frozen)
            result = controller.register_holdout(source, frozen, kind=DEVELOPMENT)
            self.assertEqual(result['state'], 'CUSTODIED_DEVELOPMENT_REGISTERED')
            with self.assertRaisesRegex(ContractError, 'live_minimum_evidence_scope'):
                controller.holdout_receipt(source, digest, evaluation)
            result = controller.holdout_receipt(source, digest, evaluation, kind=DEVELOPMENT)
            self.assertEqual(result['state'], 'CUSTODIED_DEVELOPMENT_RECEIPT_PUBLISHED')
            self.assertEqual(custody.call_count, 4)

        run = self.prepare(digest)
        admission = run['live_entry_admission']
        self.assertEqual(admission['kind'], DEVELOPMENT)
        self.assertEqual(admission['receipt_sha256'], result['receipt_sha256'])
        self.assertEqual(run['account_gate_scope']['entry_sizing'], MINIMUM_ENTRY_SIZING)
        self.assertEqual(self.consumer.check_live_selection(digest, now=self.now), sha256(canonical(admission)))
        self.assertTrue(self.prepare(digest)['resumed'])
        saved = json.loads(self.consumer.live_entry_receipt_path(digest).read_bytes())
        self.assertEqual(saved['decision']['net_usdt'], '0.40')
        self.assertEqual(saved['decision']['economic_qualification'], 'NOT_GRANTED')
        self.assertEqual(saved['decision']['costs_to_measure'], ['SLIPPAGE', 'UNFILLED_OPPORTUNITIES'])

    def test_net_preparation_fallback_only_handles_support_release_mismatch(self):
        from unittest.mock import Mock
        from executor import native_test_rotation as rotation

        candidate, _ = self.development_package()
        schedule = Mock()
        for reason in ('native_hub_engine_support_release_mismatch', 'stored_manifest_binding'):
            with self.subTest(reason=reason):
                rejected = {}
                schedule.reset_mock()
                with (patch.object(rotation, 'ranked_packages', return_value=[candidate]),
                      patch.object(rotation, '_market_possible'),
                      patch.object(self.consumer, 'prepare', side_effect=ContractError(reason))):
                    result = list(rotation._candidates(self.consumer, self.profile, self.now, rejected,
                        execution_mode='LIVE', prepare_custodied=schedule))
                self.assertEqual(result, [])
                self.assertEqual(rejected[candidate], 'ContractError:' + reason)
                if reason == 'native_hub_engine_support_release_mismatch':
                    schedule.assert_called_once_with(candidate, self.profile)
                else:
                    schedule.assert_not_called()

    def test_development_custody_accepts_measured_raw_log_size_and_keeps_a_bound(self):
        digest, files = self.development_package()
        frozen, oversized = install_development_originals(
            self.consumer, files, self.now, recursive_stdout='x' * 6_000_001)
        original, within_bound = install_development_originals(
            self.consumer, files, self.now, recursive_stdout='x' * 4_761_492)
        self.assertEqual(original, frozen)
        self.consumer.register_live_holdout(frozen, source='d' * 40,
                                            clock=lambda: self.now, kind=DEVELOPMENT)
        with self.assertRaisesRegex(ContractError, 'native_profile_protected_source'):
            self.consumer.publish_live_holdout(digest, self.profile, now=self.now,
                                               evaluation_sha256=oversized, kind=DEVELOPMENT)
        self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())
        self.consumer.publish_live_holdout(digest, self.profile, now=self.now,
                                           evaluation_sha256=within_bound, kind=DEVELOPMENT)
        self.assertEqual(self.prepare(digest)['live_entry_admission']['kind'], DEVELOPMENT)

    def test_development_minimum_rejects_nonpositive_and_missing_recursive_pair(self):
        digest, files = self.development_package()
        for arguments, error in (({'gross': '0.50'}, 'live_holdout_net_not_positive'),
                                 ({'recursive_pair': 'ETH/USDT:USDT'}, 'live_development_recursive_pairs')):
            with self.subTest(arguments=arguments):
                freeze, evaluation = install_development_originals(self.consumer, files, self.now, **arguments)
                self.consumer.register_live_holdout(freeze, clock=lambda: self.now, source='d' * 40, kind=DEVELOPMENT)
                with self.assertRaisesRegex(ContractError, error):
                    self.consumer.publish_live_holdout(digest, self.profile, now=self.now,
                                                       evaluation_sha256=evaluation, kind=DEVELOPMENT)
                self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())
                with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                    self.prepare(digest)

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
        rejected = {}
        with patch('executor.native_test_rotation._market_possible') as market:
            def candidate():
                return _candidate(self.consumer, self.profile, self.now, rejected, execution_mode='LIVE')

            self.assertIsNone(candidate())
            self.assertEqual(rejected, {digest: PENDING_LIVE_RECEIPT})
            self.assertIsNone(candidate())
            market.assert_called_once()
            path, _ = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
            record = candidate()
            self.assertEqual(market.call_count, 2)
            self.assertFalse(rejected)
        self.assertEqual(record['live_entry_admission']['kind'], HOLDOUT)
        committed = self.consumer.check_live_selection(digest, now=self.now)
        path.rename(path.with_name('redirected.json'))
        self.assertFalse(self.consumer.live_entry_authorized(record, self.now))
        revoked = self.consumer.prepare(digest, now=self.now, execution_mode='LIVE')
        self.assertTrue(revoked['resumed'])
        self.assertFalse(revoked['new_entries_allowed'])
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

    def test_selected_receipt_ends_first_entry_before_package_expiry(self):
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.freqtrade_supervisor import risk_control
        from executor.live_orders_v1 import WireJournal

        digest, files = self.package()
        expiry = self.now + timedelta(seconds=20)
        deadline = expiry.strftime('%Y-%m-%dT%H:%M:%SZ')
        install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, deadline)
        record = self.prepare(digest)
        self.assertEqual(record['live_entry_admission']['valid_until'], deadline)
        risk = risk_control({'snapshot_sha256': 'a' * 64}, {}, record, now=expiry - timedelta(seconds=5))
        self.assertTrue(risk['live_candidate_entry_eligible'])
        self.assertEqual(risk['valid_until'], deadline)
        base = self.consumer.directory / digest
        gate = base / 'control.json'
        stamp = lambda t: t.strftime('%Y-%m-%dT%H:%M:%SZ')
        gate.write_bytes(canonical(dict(risk, reconciliation='PASS', new_entries_allowed=True,
            equity='500', day_start_equity='500', peak_equity='500', valid_until=stamp(expiry + timedelta(seconds=5)))))
        guard = EntryGuard(record, gate, base / 'state')
        self.assertTrue(guard.allow(now=expiry - timedelta(seconds=1))[0])
        self.assertEqual(guard.allow(now=expiry), (False, 'entry_control_closed'))
        self.assertFalse(self.consumer.live_entry_authorized(record, expiry))
        recovered = self.consumer.prepare(digest, now=expiry, execution_mode='LIVE')
        self.assertTrue(recovered['resumed'])
        self.assertFalse(recovered['new_entries_allowed'])
        late = risk_control({'snapshot_sha256': 'a' * 64}, {}, record, now=expiry)
        self.assertFalse(late['live_candidate_entry_eligible'])
        wire = WireJournal(guard.db, record, SimpleNamespace(create_order=lambda: self.fail('vendor')))
        with patch('executor.live_orders_v1.datetime') as wire_clock:
            wire_clock.now.return_value = expiry
            self.assertFalse(wire.entry_allowed())

    def test_rotation_memoizes_an_invalid_receipt_that_arrives_after_signed_intake(self):
        digest, files = self.package()
        rejected = {}
        with patch('executor.native_test_rotation._market_possible') as market:
            self.assertIsNone(_candidate(self.consumer, self.profile, self.now, rejected, execution_mode='LIVE'))
            receipt, raw = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
            receipt.write_bytes(canonical(dict(raw, package_sha256='f' * 64)))
            self.assertIsNone(_candidate(self.consumer, self.profile, self.now, rejected, execution_mode='LIVE'))
            self.assertEqual(rejected, {digest: 'ContractError:live_first_entry_receipt_binding'})
            self.assertIsNone(_candidate(self.consumer, self.profile, self.now, rejected, execution_mode='LIVE'))
            self.assertEqual(market.call_count, 2)
        self.assertFalse((self.consumer.directory / digest).exists())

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
        digest, files = self.package(diagnostic=True)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.prepare(digest)
        path, holdout = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_holdout_unqualified'):
            self.prepare(digest)
        with self.assertRaisesRegex(ContractError, 'live_probe_plan_binding'):
            self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=holdout['original_sha256'])
        self.assertEqual(path.read_bytes(), canonical(holdout))
        path.unlink()
        self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
        receipt = path.read_bytes()
        registration = json.loads(self.probe.registration.read_bytes())
        self.assertEqual(registration['authority_sha256'], sha256(self.probe.authority.read_bytes()))
        self.assertEqual(registration['publisher_source_commit'], 'd' * 40)
        record = self.prepare(digest)
        proof = record['live_entry_admission']
        self.assertEqual((proof['kind'], proof['original_sha256'], proof['valid_until']),
                         (PROBE, self.probe.pin, self.probe.end))
        self.assertEqual(proof['receipt_sha256'], sha256(receipt))
        self.assertEqual(json.loads(receipt)['decision'], {'experiment_id': 'probe-original'})
        self.assertEqual(self.consumer.check_live_selection(digest, now=self.now), sha256(canonical(proof)))
        self.assertTrue(self.consumer.live_entry_authorized(record, self.now))
        self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
        self.assertEqual(path.read_bytes(), receipt)
        end = datetime.fromisoformat(self.probe.end)
        self.assertTrue(self.consumer.live_entry_authorized(record, end - timedelta(seconds=1)))
        self.assertFalse(self.consumer.live_entry_authorized(record, end))
        with self.assertRaises(ContractError):
            self.consumer.check_live_selection(digest, now=end)

    def test_probe_original_withdrawal_closes_new_entry_and_preserves_the_run(self):
        digest, _ = self.package(diagnostic=True)
        self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
        record = self.prepare(digest)
        path = self.consumer.live_entry_receipt_path(digest)
        receipt = path.read_bytes()
        for original in (self.probe.source, self.probe.registration, self.probe.authority,
                         self.probe.prereg, self.probe.plan):
            with self.subTest(name=original.name):
                saved = original.read_bytes()
                original.unlink()
                self.assertFalse(self.consumer.live_entry_authorized(record, self.now))
                with self.assertRaises(ContractError):
                    self.consumer.check_live_selection(digest, now=self.now)
                recovered = self.consumer.prepare(digest, now=self.now, execution_mode='LIVE')
                self.assertTrue(recovered['resumed'])
                self.assertEqual(recovered['run_id'], record['run_id'])
                self.assertFalse(recovered['new_entries_allowed'])
                self.assertEqual(path.read_bytes(), receipt)
                original.write_bytes(saved)
                original.chmod(0o600)
                self.assertTrue(self.consumer.live_entry_authorized(record, self.now))
        replacement = b'Synthetic revised authorization at the same source.\n'
        replacement_pin = sha256(replacement)
        (self.probe.source.parent / (replacement_pin + '.owner.txt')).write_bytes(replacement)
        authority = json.loads(self.probe.authority.read_bytes())
        self.probe.authority.write_bytes(canonical(dict(authority, source_sha256=replacement_pin)))
        self.assertFalse(self.consumer.live_entry_authorized(record, self.now))
        with self.assertRaises(ContractError):
            self.consumer.check_live_selection(digest, now=self.now)
        self.assertEqual(path.read_bytes(), receipt)

    def test_probe_requires_protected_receipt_directory_for_registration_and_new_entries(self):
        digest, _ = self.package(diagnostic=True)
        self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
        record = self.prepare(digest)
        path = self.consumer.live_entry_receipt_path(digest)
        original_receipt = path.read_bytes()
        directory = path.parent
        mode = directory.stat().st_mode & 0o777
        directory.chmod(0o770)
        try:
            with self.assertRaisesRegex(ContractError, 'live_entry_receipt_directory'):
                self.consumer.register_live_probe(self.probe.pin, clock=lambda: self.now, source='d' * 40)
            self.assertFalse(self.consumer.live_entry_authorized(record, self.now))
            recovery = self.consumer.prepare(digest, now=self.now, execution_mode='LIVE')
            self.assertEqual(recovery['run_id'], record['run_id'])
            self.assertFalse(recovery['new_entries_allowed'])
        finally:
            directory.chmod(mode)
        self.assertEqual(path.read_bytes(), original_receipt)
        self.assertTrue(self.consumer.live_entry_authorized(record, self.now))

    def test_probe_publisher_leaves_ordinary_holdout_receipt_and_prepared_identity_intact(self):
        self.package(diagnostic=True)
        ordinary, files = self.package()
        path, _ = install_holdout_receipt(self.consumer, ordinary, self.profile, files, self.now, self.expiry)
        receipt = path.read_bytes()
        record = self.prepare(ordinary)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_probe_scope'):
            self.consumer.publish_live_probe(ordinary, self.profile, now=self.now, plan_sha256=self.probe.pin)
        self.assertEqual(path.read_bytes(), receipt)
        self.assertEqual(self.consumer.check_live_selection(ordinary, now=self.now),
                         sha256(canonical(record['live_entry_admission'])))
        self.assertTrue(self.consumer.live_entry_authorized(record, self.now))

    def test_probe_rejects_out_of_scope_and_content_mismatched_originals_before_publication(self):
        for change in ({'pairs': ['ETH/USDT:USDT']}, {'purpose': HOLDOUT},
                       {'candidate_sha256': '0' * 64}, {'entry_sizing': 'FIXED_STAKE'},
                       {'start': (self.now - timedelta(seconds=16)).strftime('%Y-%m-%dT%H:%M:%SZ')},
                       {'end': (self.now + timedelta(seconds=61)).strftime('%Y-%m-%dT%H:%M:%SZ')}):
            with self.subTest(change=change):
                with self.assertRaises(ContractError):
                    digest, _ = self.package(diagnostic=True, plan_changes=change)
                    self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
                self.assertEqual(list((self.consumer.directory / 'live_entry_receipts').glob('*.json')), [])
        digest, _ = self.package(diagnostic=True)
        for original in (self.probe.plan, self.probe.prereg, self.probe.source):
            with self.subTest(name=original.name):
                saved = original.read_bytes()
                original.write_bytes(saved + b' ')
                with self.assertRaises(ContractError):
                    self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
                self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())
                original.write_bytes(saved)
        self.probe.registration.unlink()
        with self.assertRaises(ContractError):
            self.consumer.register_live_probe(self.probe.pin, clock=lambda: self.now, source='d' * 40)
        self.assertFalse(self.probe.registration.exists())
        self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())

    def test_paper_trial_without_prospective_sampling_cannot_authorize_probe(self):
        with self.assertRaises(ContractError):
            digest, _ = self.package(diagnostic=True, registered_sampling=False)
            self.consumer.publish_live_probe(digest, self.profile, now=self.now, plan_sha256=self.probe.pin)
        directory = self.consumer.directory / 'live_entry_receipts'
        rows = [json.loads(path.read_bytes()) for path in (directory / 'originals').glob('*.json')]
        trial, = [row for row in rows if row.get('classification') == 'FREQAI_EXPERIMENT']
        self.assertNotIn('execution_cost_sampling', trial['result'])
        self.assertEqual(trial['record_id'], sha256(canonical({k:v for k,v in trial.items() if k != 'record_id'})))
        self.assertEqual(list(directory.glob('*.json')), [])

    def test_ft11_registered_rule_receipt_reaches_actual_prepare_and_is_reused(self):
        from tests import test_registered_return_paper_custody as paper_fixture
        from tools.build_input_support import build as build_support
        from executor.account_native_client import OFFICIAL_FT11_ENGINE
        from tests.test_r55_ft10_execution import profile as execution_profile
        if paper_fixture.ft_version != '2026.11':
            self.skipTest('requires official 2026.11 paper renderer')

        paper = paper_fixture.RegisteredPaper()
        self.addCleanup(paper.doCleanups)
        paper.setUp()
        directory = paper.prepared.parent
        plan_raw = (directory / 'probe-plan.json').read_bytes()
        pin, plan = sha256(plan_raw), json.loads(plan_raw)
        originals = self.consumer.directory / 'live_entry_receipts/originals'
        originals.mkdir(mode=0o700, parents=True)

        def save(raw, suffix='.json'):
            name = sha256(raw)
            (originals / (name + suffix)).write_bytes(raw)
            return name

        self.assertEqual(save(plan_raw), pin)
        self.assertEqual(save((directory / 'prereg.json').read_bytes()), plan['prereg_sha256'])
        replay = json.loads(paper.replay.read_bytes())['originals']
        for name in ('strategies/FORWARD.json', 'config.json'):
            save(replay[name].encode())
        locator = plan['authorization_source']
        original = save(b'Synthetic cost observation only', '.owner.txt')
        authority = dict(schema='qf.live.probe-authority.v1', source=locator, source_sha256=original,
                         purpose=PROBE, entry_sizing=MINIMUM_ENTRY_SIZING)
        (originals / (sha256(locator.encode()) + '.probe-authority.json')).write_bytes(canonical(authority))
        started = datetime.fromisoformat(plan['start'])
        self.consumer.register_live_probe(pin, clock=lambda: started - timedelta(minutes=1), source='d'*40)

        config = json.loads(self.profile.read_bytes())
        prior = config['account_policy']
        scope = [config[k] for k in ('environment','exchange','account_id')]
        risk_pin = save(canonical(dict(
            source='14_ledgers/research_live_consumer_v1/consumer.sqlite3::runs.record.account_gate_scope.account_policy',
            account_scope_sha256=sha256(canonical(scope)), account_policy_sha256=sha256(canonical(prior)),account_policy=prior)))
        support = self.root / 'registered-fee-support'
        config.update(account_policy=paper.account, execution_profile=execution_profile(OFFICIAL_FT11_ENGINE),
                      support_directory=str(support), support_sha256=build_support(
                          Path(__file__).resolve().parents[1], support, live=True, dynamic=True, current_commission=True))
        self.profile.write_bytes(canonical(config))

        payload = self.root / 'signed-inputs'
        payload.mkdir()
        for name in ('strategy.py', 'params.json', 'config_fragment.json'):
            (payload / name).write_bytes((directory / name).read_bytes())
        evidence = json.loads((directory / 'evidence.json').read_bytes())
        evidence.update(dict.fromkeys(('trade_count','profit','max_drawdown','walk_forward','double_cost','lookahead',
                                       'recursive','fee_basis','funding_basis'), 'UNKNOWN'))
        evidence.update(data_interval='fixture',data_sha256=plan['prereg_sha256'],decision='TEST',
                        generated_at=self.now.isoformat(),paper_drawdown_policy_sha256=risk_pin,
                        comparison_checks={'drawdown_within_original_limit':True},
                        execution_probe={k:plan[k] for k in ('purpose','experiment_id','origin_trial_record_id')})
        evidence['execution_probe']['source'] = locator
        evidence['forward_refs']['prereg_ref'] = dict(sha256=plan['prereg_sha256'],record_digest_algorithm='FREQAI_DEFAULT_JSON_V1')
        (payload/'evidence.json').write_bytes(canonical(evidence))
        metadata = json.loads(paper.unsigned)
        del metadata['files']
        archive = build(payload, metadata, self.key)
        manifest, _ = unpack(archive)
        self.store.register(manifest['producer_id'], self.key.public_key().public_bytes_raw().hex(), manifest,
                            trusted_receipt_sha256='b'*64, receiver='Main')
        digest = self.store.package(archive)['receipt_id'].removeprefix('package-')
        writer_scope = dict(environment='LIVE', exchange='binance', account_id=config['account_id'],
                            entry_sizing=MINIMUM_ENTRY_SIZING, freqtrade_version_required='2026.11',
                            signal_ttl_seconds=60, account_policy=prior)
        writer = dict(mode='LIVE', package_sha256='1'*64, run_id='live-'+'2'*32,
                      account_gate_scope=writer_scope, freqtrade_version_required='2026.11',
                      pairs=plan['pairs'])
        revision = '3'*64

        def verify_net(*, current=writer, plan_pin=pin, revision_pin=revision, now=self.now):
            return self.consumer.verify_net_probe_data(digest, plan_pin, current, revision_pin,
                                                       timeframe='1h', now=now)

        proof = verify_net()
        self.assertEqual(proof, verify_net())
        self.assertEqual((proof['schema'], proof['package_sha256'], proof['writer_run_id'],
                          proof['writer_package_sha256'], proof['revision_sha256'],
                          proof['paper_drawdown_policy_sha256']),
                         ('qf.live.net-probe-inputs.v1', digest, writer['run_id'], writer['package_sha256'],
                          revision, risk_pin))
        self.assertEqual(proof['registered_rule']['pairs'], plan['pairs'])
        self.assertEqual(proof['probe_binding']['plan_sha256'], pin)
        self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())
        with self.consumer.connect() as connection:
            with self.assertRaisesRegex(ContractError, 'live_first_entry_not_prepared'):
                self.consumer._verified_live_selection(connection, digest, now=self.now,
                                                        predecessor=writer['package_sha256'])
        for change, reason in (
            (dict(current=dict(writer, account_gate_scope=dict(writer_scope, account_id='OTHER'))),
             'live_net_probe_commission_scope'),
            (dict(current=dict(writer, account_gate_scope=dict(writer_scope, entry_sizing='OTHER'))),
             'live_net_probe_writer_policy'),
            (dict(current=dict(writer, account_gate_scope=dict(writer_scope, account_policy=paper.account))),
             'live_net_probe_writer_policy'),
            (dict(current=dict(writer, account_gate_scope=dict(writer_scope,
                  account_policy=dict(prior, drawdown_fraction='0.99')))), 'live_rule_probe_drawdown_limit'),
            (dict(current=dict(writer, freqtrade_version_required='2026.10')), 'live_net_probe_engine'),
            (dict(current=dict(writer, pairs=plan['pairs'][:1])), 'live_net_probe_market_scope'),
            (dict(plan_pin='4'*64), 'live_probe_original_missing'),
            (dict(revision_pin='bad'), 'live_net_probe_identity'),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ContractError, reason):
                verify_net(**change)
        with self.assertRaises(ContractError):
            verify_net(now=datetime.fromisoformat(plan['end']))
        with self.assertRaisesRegex(ContractError,'live_first_entry_admission_required'):
            self.consumer.prepare(digest, native_profile=self.profile, execution_mode='LIVE', now=self.now)
        receipt = self.consumer.publish_live_probe(digest,self.profile,now=self.now,plan_sha256=pin)
        record = self.consumer.prepare(digest,native_profile=self.profile,execution_mode='LIVE',now=self.now)
        self.assertEqual((record['freqtrade_version_required'],record['account_gate_scope']['freqtrade_version_required']),
                         ('2026.11','2026.11'))
        self.assertEqual((record['live_entry_admission']['kind'],record['live_entry_admission']['receipt_sha256'],
                          record['live_entry_admission']['original_sha256']), (PROBE,receipt,pin))
        again = self.consumer.prepare(digest,native_profile=self.profile,execution_mode='LIVE',now=self.now)
        self.assertTrue(again['resumed'])
        self.assertEqual(again['live_entry_admission'],record['live_entry_admission'])

    def test_probe_data_checks_the_active_writer_and_signed_revision_on_both_sides(self):
        from executor.account_gate_v1 import encoded, stamp
        from executor import live_ctl

        controller = live_ctl.Controller(root=self.root, clock=lambda: self.now)
        run, writer_package, candidate, plan, source = 'live-'+'2'*32, '1'*64, '3'*64, '4'*64, '5'*40
        config = encoded({'timeframe': '1h', 'tradable_balance_ratio': 0.99}).encode()
        writer = dict(run_id=run, package_sha256=writer_package, config_sha256=sha256(config),
                      account_gate_scope=dict(source_commit=source, environment='LIVE', exchange='binance',
                                              account_id='net-fixture'))
        selected = dict(enabled=True, manage_existing=True, phase='ON', run_id=run,
                        package_sha256=writer_package, source_commit=source)
        revision = dict(writer_run_id=run, writer_package_sha256=writer_package, revision=3, rules=[])
        pin = sha256(canonical(revision))
        gate = dict(run_id=run, package_sha256=writer_package, observed_at=stamp(self.now),
                    valid_until=stamp(self.now+timedelta(seconds=20)), reconciliation='PASS',
                    live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=pin)
        base = self.consumer.directory / writer_package
        control = base / 'control/entry_gate.json'
        documents = {control: gate,
                     controller.cfg / 'native_live_runtime.json': dict(selected_package_sha256=writer_package,
                         preflight=dict(schema='native_current_LIVE_runtime_v1', package_sha256=writer_package,
                                        run_id=run))}
        blobs = {base / 'control/rule-revisions' / (pin + '.json'): encoded(revision).encode(),
                 base / 'input/config.json': config}
        with self.consumer.connect() as connection:
            connection.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                               (writer_package, run, 'RUNNING', self.now.isoformat(), canonical(writer)))
            connection.executescript('''
                CREATE TABLE live_rule_publications (scope, run_id, revision, revision_sha256);
                CREATE TABLE live_rule_revisions (scope, revision, revision_sha256, body);
            ''')
            scope = encoded(['LIVE', 'binance', 'net-fixture'])
            connection.execute('INSERT INTO live_rule_publications VALUES(?,?,?,?)', (scope, run, 3, pin))
            connection.execute('INSERT INTO live_rule_revisions VALUES(?,?,?,?)', (scope, 3, pin, encoded(revision)))
        data = dict(kind='fixture', candidate=candidate, package_valid_until=stamp(self.now + timedelta(days=1)))
        with (patch.object(controller, 'lock', side_effect=AssertionError('read must not hold the transition lock')),
              patch.object(controller, '_admission_publisher', return_value=nullcontext((self.consumer, None))),
              patch.object(controller, 'holdout_custody_ready'),
              patch.object(controller, 'state', return_value=selected),
              patch.object(self.consumer, '_authoritative', return_value=writer),
              patch.object(self.consumer, 'verify_net_probe_data', return_value=data) as verify,
              patch.object(live_ctl, 'read_fixed', side_effect=lambda path, *_: documents[path]),
              patch('executor.account_native_client.read_fixed_bytes', side_effect=lambda path, *_: blobs[path]),
              patch('executor.account_native_client.net_activation_enabled', return_value=True)):
            observation = dict(schema='qf.live.net-probe-observation.v2', state='NET_PROBE_DATA_VERIFIED',
                               data_sha256=sha256(canonical(data)), data=data, checked_at=stamp(self.now),
                               observation_valid_until=stamp(self.now+timedelta(seconds=20)),
                               gate_sha256=sha256(encoded(gate).encode()))
            self.assertEqual(controller.net_probe_data(source, candidate, plan, run, pin),
                             dict(observation, observation_sha256=sha256(canonical(observation))))
            verify.assert_called_once_with(candidate, plan, writer, pin, timeframe='1h', now=self.now)
            with self.assertRaisesRegex(ValueError, 'net_probe_original_rule_revision_required'):
                controller.net_probe_data(source, candidate, plan, run, '6'*64)
            with self.assertRaisesRegex(ValueError, 'rule_original_live_writer_required'):
                controller.net_probe_data(source, candidate, plan, 'live-'+'6'*32, pin)
            documents[control] = dict(gate, live_maintenance_sha256='9'*64)
            with self.assertRaisesRegex(ValueError, 'net_probe_original_rule_revision_required'):
                controller.net_probe_data(source, candidate, plan, run, pin)
            documents[control] = gate
            runtime = documents[controller.cfg / 'native_live_runtime.json']
            runtime['preflight']['schema'] = 'native_live_maintenance_ft11_v1'
            with self.assertRaisesRegex(ValueError, 'rule_original_ordinary_runtime_required'):
                controller.net_probe_data(source, candidate, plan, run, pin)
            runtime['preflight']['schema'] = 'native_current_LIVE_runtime_v1'
            verify.assert_called_once()
            verify.return_value = dict(data, package_valid_until=stamp(self.now))
            with self.assertRaisesRegex(ValueError, 'net_probe_observation_expired'):
                controller.net_probe_data(source, candidate, plan, run, pin)
            verify.return_value = data

            def change_gate(*args, **kwargs):
                next_revision = dict(revision, revision=4)
                next_pin = sha256(encoded(next_revision).encode())
                with self.consumer.connect() as connection:
                    connection.execute('INSERT INTO live_rule_publications VALUES(?,?,?,?)', (scope, run, 4, next_pin))
                    connection.execute('INSERT INTO live_rule_revisions VALUES(?,?,?,?)',
                                       (scope, 4, next_pin, encoded(next_revision)))
                return data

            verify.side_effect = change_gate
            with self.assertRaisesRegex(ValueError, 'net_probe_original_rule_revision_required'):
                controller.net_probe_data(source, candidate, plan, run, pin)

    def test_ft11_rule_registration_requires_its_own_custodied_paper(self):
        from executor.account_native_client import MINI_PAPER_ENGINES

        pairs = sorted(symbol + '/USDT:USDT' for symbol in ('BTC', 'ETH', 'BNB', 'SOL'))
        files = {name: b'{}' for name in ('strategy.py', 'params.json', 'config_fragment.json')}
        files['config_fragment.json'] = canonical({'pairs': pairs})
        original = install_probe_originals(self.consumer, files, self.now)
        root = original.plan.parent
        legacy = json.loads(original.plan.read_bytes())
        original_row = json.loads(original.prereg.read_bytes())

        def save(document):
            raw = json.dumps(document, sort_keys=True, allow_nan=False).encode()
            pin = sha256(raw)
            path = root / (pin + '.json')
            path.write_bytes(raw)
            path.chmod(0o600)
            return pin

        def register(engine='2026.11', image=None, trial_engine='2026.11', config_dry=True,
                     plan_parent=None, frozen_at=None, registered_at=None):
            trial = dict(original_row['result'], family='GENERATED_PAST_RETURN_1H',
                         purpose=PROBE, economic_qualification='NOT_GRANTED')
            freeze = dict(schema='generated_return_forward/v2', strategy_sha256='7'*64,
                          economic_qualification='NOT_GRANTED',
                          frozen_at=frozen_at or trial['at'], forward_start=trial['at'],
                          observation_end=self.expiry, execution={'dry_run': True, 'stoploss': -.99})
            if engine is not None:
                freeze['engine_transition'] = dict(engine=engine, image=image or MINI_PAPER_ENGINES[engine]['image'],
                    scope='NEW_INDEPENDENT_NATIVE_BOOK', predecessor_freeze='8'*64)
            paper_pin = save(freeze)
            config_pin = save(dict(dry_run=config_dry, qf_return_paper={'freeze_sha256': plan_parent or paper_pin},
                                   exchange={'pair_whitelist': pairs}))
            trial['parent_paper'] = dict(engine=trial_engine, schema=freeze['schema'], strategy_sha256='7'*64,
                                         freeze_sha256=paper_pin, config_sha256=config_pin)
            if registered_at:
                trial['at'] = registered_at
            row = dict(classification='FREQAI_EXPERIMENT', experiment_id=legacy['experiment_id'], result=trial)
            row['record_id'] = sha256(json.dumps(row, sort_keys=True).encode())
            plan = dict(legacy, schema='qf.live.cost-probe-plan.v2', engine='2026.11',
                        prereg_sha256=save(row), origin_trial_record_id=row['record_id'])
            return save(plan)

        clock = lambda: self.now - timedelta(seconds=60)
        good = register()
        receipt = self.consumer.register_live_probe(good, clock=clock, source='d'*40)
        self.assertEqual(self.consumer.register_live_probe(good, clock=clock, source='d'*40), receipt)
        self.assertEqual(self.consumer._probe_originals(good, self.now)[2]['registration_sha256'], receipt)
        for wrong in [dict(engine=None), dict(engine='2026.10'), dict(trial_engine='2026.10'),
                      dict(image=MINI_PAPER_ENGINES['2026.10']['image']), dict(config_dry=False),
                      dict(plan_parent='9'*64), dict(frozen_at=self.expiry), dict(registered_at=self.expiry)]:
            with self.subTest(wrong=wrong):
                pin = register(**wrong)
                with self.assertRaisesRegex(ContractError, 'live_probe_paper_engine_original'):
                    self.consumer.register_live_probe(pin, clock=clock, source='d'*40)
                self.assertFalse((root / (pin + '.probe-registration.json')).exists())

    def test_probe_registration_before_start_cannot_cover_an_already_signed_candidate(self):
        start = self.now + timedelta(seconds=10)
        digest, _ = self.package(diagnostic=True, plan_changes={'start': start.strftime('%Y-%m-%dT%H:%M:%SZ')})
        self.probe.registration.unlink()
        registered = self.now + timedelta(seconds=1)
        self.consumer.register_live_probe(self.probe.pin, clock=lambda: registered, source='d' * 40)
        with self.assertRaisesRegex(ContractError, 'live_probe_candidate_binding'):
            self.consumer.publish_live_probe(digest, self.profile, now=start, plan_sha256=self.probe.pin)
        self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())

    @unittest.skipUnless(os.geteuid() == 0, 'protected CLI requires root inside the isolated container')
    def test_probe_cli_registers_and_publishes_through_the_fixed_release(self):
        from contextlib import redirect_stdout
        from executor import live_ctl

        digest, _ = self.package(diagnostic=True)
        self.probe.registration.unlink()
        source = 'd' * 40
        controller = live_ctl.Controller(root=self.root, clock=lambda: self.now - timedelta(seconds=60))
        Consumer(self.store, self.root / '14_ledgers/research_consumer_v1')
        release = self.root / '06_services/research-executor-v1/releases' / source
        (release / 'executor').mkdir(parents=True)
        (release / 'producer').mkdir()
        repo = Path(live_ctl.__file__).resolve().parents[1]
        pins = {}
        dependencies = ('producer/contract_v1.py', 'producer/cost_quote_window_v2.py', 'executor/intake_v1.py', 'executor/native_prepare_profile.py')
        for name in ('executor/live_ctl.py', 'executor/freqtrade_consumer.py', 'executor/live_first_entry_v1.py',
                     'executor/engineering_source_v1.py', 'live-profile.json', *dependencies):
            raw = self.profile.read_bytes() if name == 'live-profile.json' else (repo / name).read_bytes()
            (release / name).write_bytes(raw)
            pins[name] = sha256(raw)
        manifest = release / 'SOURCE_MANIFEST.json'
        manifest.write_bytes(canonical(dict(source_commit=source, files=pins)))
        controller.cfg.mkdir(parents=True)
        (controller.cfg / 'live_deployment.json').write_bytes(canonical(dict(schema_version=1, source_commit=source,
            release_root=str(release), credentials_file='FIXTURE_UNUSED', credentials_identity={}, limits={})))

        def command(*args, blocked=None):
            stdout = io.StringIO()
            with patch('sys.argv', ['qf-live', *args]), redirect_stdout(stdout):
                if blocked:
                    with self.assertRaises(SystemExit) as exit_status:
                        live_ctl.main()
                    self.assertEqual(exit_status.exception.code, 1)
                else:
                    live_ctl.main()
            result = json.loads(stdout.getvalue())
            if blocked:
                self.assertEqual(result, {'state': 'UNKNOWN_OR_BLOCKED', 'error': blocked})
            return result

        with (patch.object(live_ctl, 'Controller', return_value=controller),
              patch.object(live_ctl, '__file__', str(release / 'executor/live_ctl.py')),
              patch.object(controller, 'holdout_custody_ready') as isolation):
            command('probe-register', '0' * 40, self.probe.pin, blocked='qf_live_probe_publisher_release_changed')
            for missing in dependencies:
                with self.subTest(missing=missing):
                    manifest.write_bytes(canonical(dict(source_commit=source,
                        files={name: pin for name, pin in pins.items() if name != missing})))
                    command('probe-register', source, self.probe.pin, blocked='qf_live_probe_publisher_release_scope')
            manifest.write_bytes(canonical(dict(source_commit=source, files=pins)))
            isolation.assert_not_called()
            self.assertFalse(self.probe.registration.exists())
            result = command('probe-register', source, self.probe.pin)
            self.assertEqual(result, dict(state='CUSTODIED_PROBE_REGISTERED', plan_sha256=self.probe.pin,
                                         registration_sha256=sha256(self.probe.registration.read_bytes())))
            controller.clock = lambda: self.now
            isolation.side_effect = ValueError('qf_live_holdout_intake_custody_visible')
            command('probe-receipt', source, digest, self.probe.pin, blocked='qf_live_holdout_intake_custody_visible')
            receipt = self.consumer.live_entry_receipt_path(digest)
            self.assertFalse(receipt.exists())
            isolation.side_effect = None
            result = command('probe-receipt', source, digest, self.probe.pin)
            isolation.assert_called_with(receipt.parent)
            self.assertEqual(result, dict(state='CUSTODIED_PROBE_RECEIPT_PUBLISHED', package_sha256=digest,
                                          receipt_sha256=sha256(receipt.read_bytes())))
            self.assertEqual(self.prepare(digest)['live_entry_admission']['receipt_sha256'], result['receipt_sha256'])
            deployment = controller.deployment()
            financial_source = json.loads(self.profile.read_bytes())['source_commit']
            deployment['source_commit'] = financial_source
            (controller.cfg / 'live_deployment.json').write_bytes(canonical(deployment))
            components = {name: source for name in pins if name != 'live-profile.json'}
            composite = dict(source_commit=financial_source, files=pins, runtime_financial_profile_separate=True,
                             component_sources=components)
            manifest.write_bytes(canonical(composite))
            with controller._admission_publisher(source, 'probe', set()) as (_, profile):
                self.assertEqual(profile.read_bytes(), self.profile.read_bytes())
            with self.assertRaisesRegex(ValueError, 'probe_publisher_release_changed'):
                with controller._admission_publisher(financial_source, 'probe', set()):
                    self.fail('financial source accepted as publisher provenance')
            for wrong in ({'executor/live_ctl.py': source},
                          dict(components, **{'executor/live_first_entry_v1.py': 'f' * 40})):
                manifest.write_bytes(canonical(dict(composite, component_sources=wrong)))
                with self.assertRaisesRegex(ValueError, 'probe_publisher_component_sources'):
                    with controller._admission_publisher(source, 'probe', set()):
                        self.fail('incomplete or mixed publisher provenance accepted')
            cases = [{key: value for key, value in composite.items() if key != 'runtime_financial_profile_separate'}]
            cases.extend(dict(composite, runtime_financial_profile_separate=marker) for marker in (False, 1, 'true'))
            for unmarked in cases:
                manifest.write_bytes(canonical(unmarked))
                with self.assertRaisesRegex(ValueError, 'probe_publisher_component_sources'):
                    with controller._admission_publisher(financial_source, 'probe', set()):
                        self.fail('composite publisher fell back to aggregate provenance')

            profile_path = release / 'live-profile.json'
            foreign = dict(json.loads(profile_path.read_bytes()), source_commit='f' * 40)
            profile_path.write_bytes(canonical(foreign))
            manifest.write_bytes(canonical(dict(composite,
                files=dict(pins, **{'live-profile.json': sha256(profile_path.read_bytes())}))))
            with self.assertRaisesRegex(ValueError, 'probe_publisher_financial_profile'):
                with controller._admission_publisher(source, 'probe', set()):
                    self.fail('composite publisher accepted a foreign financial profile')

    def test_first_holdout_recomputes_costs_and_requires_the_exact_independent_originals(self):
        digest, files = self.package()
        receipt, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        originals = receipt.parent / 'originals'
        evaluation = originals / (body['original_sha256'] + '.json')
        raw = evaluation.read_bytes()
        doc = json.loads(raw)
        native = originals / (doc['raw_evaluation_sha256'] + '.json')
        evidence = native.read_bytes()
        native.unlink()
        with self.assertRaisesRegex(ContractError, 'live_holdout_original_missing'):
            self.prepare(digest)
        native.write_bytes(evidence + b' ')
        with self.assertRaisesRegex(ContractError, 'live_holdout_original_changed'):
            self.prepare(digest)
        native.write_bytes(evidence)
        loss_costs = canonical(dict(json.loads(evidence), unfilled_usdt='0.40'))
        (originals / (sha256(loss_costs) + '.json')).write_bytes(loss_costs)
        loss = canonical(dict(doc, raw_evaluation_sha256=sha256(loss_costs)))
        (originals / (sha256(loss) + '.json')).write_bytes(loss)
        receipt.write_bytes(canonical(dict(body, original_sha256=sha256(loss))))
        with self.assertRaisesRegex(ContractError, 'live_holdout_net_not_positive'):
            self.prepare(digest)
        receipt.write_bytes(canonical(dict(body, decision=dict(body['decision'], net_usdt='50'))))
        with self.assertRaisesRegex(ContractError, 'live_holdout_decision_changed'):
            self.prepare(digest)
        # #1206: a receipt may not stand True in for a recomputed 1 (Python equality allows it).
        import executor.live_first_entry_v1 as first_entry
        recomputed = first_entry.verified_holdout_decision
        counted = lambda *args, **kwargs: dict(recomputed(*args, **kwargs), rule_exits={'count': 1, 'floor': 1})
        with patch.object(first_entry, 'verified_holdout_decision', counted):
            receipt.write_bytes(canonical(dict(body, decision=dict(body['decision'],
                                                                   rule_exits={'count': 1, 'floor': True}))))
            with self.assertRaisesRegex(ContractError, 'live_holdout_decision_changed'):
                self.prepare(digest)
        self.assertFalse((self.consumer.directory / digest).exists())
        receipt.write_bytes(canonical(body))
        record = self.prepare(digest)
        self.assertEqual(record['live_entry_admission']['original_sha256'], body['original_sha256'])

    def test_holdout_cannot_be_used_after_its_exact_frozen_candidate_has_changed(self):
        from executor.live_first_entry_v1 import holdout_registration, verified_holdout_decision

        digest, files = self.package(trained=int(self.now.timestamp()) - 20)
        receipt, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        originals = receipt.parent / 'originals'
        evaluation = (originals / (body['original_sha256'] + '.json')).read_bytes()
        refs = json.loads(evaluation)
        freeze = (originals / (refs['freeze_sha256'] + '.json')).read_bytes()
        native = (originals / (refs['raw_evaluation_sha256'] + '.json')).read_bytes()
        registration = (originals / (refs['freeze_sha256'] + '.registered.json')).read_bytes()
        model = (originals / (json.loads(freeze)['cost_model_sha256'] + '.json')).read_bytes()
        diagnostics = (originals / (refs['diagnostics_sha256'] + '.json')).read_bytes()
        altered = dict(files)
        altered['config_fragment.json'] += b' '
        with self.assertRaisesRegex(ContractError, 'live_holdout_freeze_binding'):
            verified_holdout_decision(freeze, evaluation, native, registration, model, diagnostics, altered, self.now,
                                      strategy='Frozen')
        frozen = json.loads(freeze)
        frozen['training_cutoff'] = 'NOT_APPLICABLE'
        freeze = canonical(frozen)
        native = canonical(dict(json.loads(native), freeze_sha256=sha256(freeze)))
        evaluation = canonical(dict(refs, freeze_sha256=sha256(freeze), raw_evaluation_sha256=sha256(native)))
        observed = datetime.fromisoformat(json.loads(registration)['observed_at'].replace('Z', '+00:00'))
        registration = holdout_registration(freeze, 'd' * 40, observed, model_raw=model)
        with self.assertRaisesRegex(ContractError, 'live_holdout_model_freeze'):
            verified_holdout_decision(freeze, evaluation, native, registration, model, diagnostics, files, self.now,
                                      strategy='Frozen')

    def test_historical_first_exposure_declaration_cannot_publish_or_prepare_live(self):
        digest, files = self.package()
        receipt, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now,
                                                self.expiry, historical=True)
        original = receipt.parent / 'originals' / (body['decision']['exposure_sha256'] + '.json')
        exposure = original.read_bytes()
        receipt.unlink()
        original.unlink()
        with self.assertRaisesRegex(ContractError, 'live_holdout_exposure_missing'):
            self.consumer.publish_live_holdout(digest, self.profile, now=self.now,
                                               evaluation_sha256=body['original_sha256'])
        self.assertFalse(receipt.exists())
        original.write_bytes(exposure)
        with self.assertRaisesRegex(ContractError, 'live_holdout_first_exposure_needs_independent_evidence'):
            self.consumer.publish_live_holdout(digest, self.profile, now=self.now,
                                              evaluation_sha256=body['original_sha256'])
        self.assertFalse(receipt.exists())
        receipt.write_bytes(canonical(body))  # A retained receipt from the preceding version.
        with self.assertRaisesRegex(ContractError, 'live_holdout_first_exposure_needs_independent_evidence'):
            self.prepare(digest)
        self.assertEqual(original.read_bytes(), exposure)
        self.assertEqual(receipt.read_bytes(), canonical(body))
        self.assertFalse((self.consumer.directory / digest).exists())
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM runs').fetchone(), (0,))

    def test_historical_holdout_refuses_exposure_before_registration_and_other_data(self):
        from executor.live_first_entry_v1 import holdout_registration

        digest, files = self.package()
        receipt, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now,
                                                self.expiry, historical=True)
        originals = receipt.parent / 'originals'
        doc = json.loads((originals / (body['original_sha256'] + '.json')).read_bytes())
        freeze = json.loads((originals / (doc['freeze_sha256'] + '.json')).read_bytes())
        original = json.loads((originals / (doc['exposure_sha256'] + '.json')).read_bytes())
        receipt.unlink()
        for changes, reason in (({'first_exposure_at': freeze['preregistered_at']}, 'live_holdout_exposure_order'),
                                ({'first_exposure_at': (self.now + timedelta(seconds=1)).isoformat().replace(
                                    '+00:00', 'Z')}, 'live_holdout_exposure_order'),
                                ({'registration_sha256': 'e' * 64}, 'live_holdout_exposure_binding'),
                                ({'history_sha256': 'f' * 64}, 'live_holdout_exposure_binding')):
            with self.subTest(changes=changes):
                changed = canonical(dict(original, **changes))
                (originals / (sha256(changed) + '.json')).write_bytes(changed)
                evaluation = canonical(dict(doc, exposure_sha256=sha256(changed)))
                (originals / (sha256(evaluation) + '.json')).write_bytes(evaluation)
                with self.assertRaisesRegex(ContractError, reason):
                    self.consumer.publish_live_holdout(digest, self.profile, now=self.now,
                                                       evaluation_sha256=sha256(evaluation))
                self.assertFalse(receipt.exists())
        model = (originals / (freeze['cost_model_sha256'] + '.json')).read_bytes()
        trained_in_window = canonical(dict(freeze, training_cutoff=freeze['end']))
        with self.assertRaisesRegex(ContractError, 'live_holdout_model_freeze'):
            holdout_registration(trained_in_window, 'd' * 40, self.now, model_raw=model)

    def test_holdout_summary_cannot_substitute_for_valid_diagnostic_originals(self):
        digest, files = self.package()
        receipt, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        originals = receipt.parent / 'originals'
        summary = json.loads((originals / (body['original_sha256'] + '.json')).read_bytes())
        diagnostic_file = originals / (summary['diagnostics_sha256'] + '.json')
        raw = diagnostic_file.read_bytes()
        valid = json.loads(raw)
        diagnostic_file.unlink()
        with self.assertRaisesRegex(ContractError, 'live_holdout_diagnostic_original_missing'):
            self.prepare(digest)
        diagnostic_file.write_bytes(raw + b' ')
        with self.assertRaisesRegex(ContractError, 'live_holdout_original_changed'):
            self.prepare(digest)
        diagnostic_file.write_bytes(raw)
        header = valid['lookahead']['csv'].splitlines()[0] + '\n'
        for invalid, reason in (
                (dict(valid, freeze_sha256='9' * 64), 'live_holdout_diagnostic_binding'),
                (dict(valid, strategy='Different'), 'live_holdout_diagnostic_binding'),
                (dict(valid, lookahead=dict(exit_code=0, csv=header)), 'live_holdout_lookahead_not_passed'),
                (dict(valid, lookahead=dict(exit_code=0, csv=valid['lookahead']['csv'].replace(',14,', ',10,'))),
                 'live_holdout_lookahead_not_passed'),
                (dict(valid, recursive=dict(valid['recursive'], stdout='Recursive Analysis\nclosed_return: nan%')),
                 'live_holdout_recursive_not_passed')):
            with self.subTest(reason=reason):
                changed = canonical(invalid)
                (originals / (sha256(changed) + '.json')).write_bytes(changed)
                evaluation = canonical(dict(summary, diagnostics_sha256=sha256(changed)))
                (originals / (sha256(evaluation) + '.json')).write_bytes(evaluation)
                receipt.write_bytes(canonical(dict(body, original_sha256=sha256(evaluation))))
                with self.assertRaisesRegex(ContractError, reason):
                    self.prepare(digest)
        self.assertFalse((self.consumer.directory / digest).exists())
        receipt.write_bytes(canonical(body))
        self.assertEqual(self.prepare(digest)['live_entry_admission']['kind'], HOLDOUT)

    def test_model_digest_without_its_original_cannot_register_or_prepare(self):
        digest, files = self.package()
        receipt, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        originals = receipt.parent / 'originals'
        evaluation = json.loads((originals / (body['original_sha256'] + '.json')).read_bytes())
        pin = evaluation['freeze_sha256']
        freeze = json.loads((originals / (pin + '.json')).read_bytes())
        model = originals / (freeze['cost_model_sha256'] + '.json')
        original = model.read_bytes()
        model.unlink()
        with self.assertRaisesRegex(ContractError, 'live_holdout_cost_model_missing'):
            self.prepare(digest)
        registration = originals / (pin + '.registered.json')
        registration.unlink()
        before_start = datetime.fromisoformat(freeze['preregistered_at'].replace('Z', '+00:00'))
        with self.assertRaisesRegex(ContractError, 'live_holdout_cost_model_missing'):
            self.consumer.register_live_holdout(pin, clock=lambda: before_start, source='d' * 40)
        self.assertFalse(registration.exists())
        model.write_bytes(original + b' ')
        with self.assertRaisesRegex(ContractError, 'live_holdout_original_changed'):
            self.consumer.register_live_holdout(pin, clock=lambda: before_start, source='d' * 40)
        self.assertFalse((self.consumer.directory / digest).exists())
        model.write_bytes(original)
        self.consumer.register_live_holdout(pin, clock=lambda: before_start, source='d' * 40)
        self.assertEqual(self.prepare(digest)['live_entry_admission']['original_sha256'], body['original_sha256'])

    def test_late_registration_cannot_turn_matching_summaries_into_admission(self):
        from contextlib import nullcontext
        from executor.live_ctl import Controller

        digest, files = self.package()
        path, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        originals = path.parent / 'originals'
        evaluation = json.loads((originals / (body['original_sha256'] + '.json')).read_bytes())
        pin = evaluation['freeze_sha256']
        registration = originals / (pin + '.registered.json')
        raw = registration.read_bytes()
        registered_at = datetime.fromisoformat(json.loads(raw)['observed_at'].replace('Z', '+00:00'))
        registration.unlink()
        with self.assertRaisesRegex(ContractError, 'live_holdout_registration_missing'):
            self.prepare(digest)
        self.assertFalse((self.consumer.directory / digest).exists())
        controller = Controller(root=self.root, clock=lambda: self.now)
        source = 'd' * 40
        with (patch.object(controller, '_admission_publisher', side_effect=lambda *_: nullcontext((self.consumer, self.profile))),
              patch.object(controller, 'holdout_custody_ready') as isolated):
            with self.assertRaisesRegex(ContractError, 'live_holdout_registration_window'):
                controller.register_holdout(source, pin)
            self.assertFalse(registration.exists())
            controller.clock = lambda: registered_at
            isolated.side_effect = ValueError('fixture_unisolated_intake')
            with self.assertRaisesRegex(ValueError, 'fixture_unisolated_intake'):
                controller.register_holdout(source, pin)
            self.assertFalse(registration.exists())
            isolated.side_effect = None
            first = controller.register_holdout(source, pin)
            self.assertEqual(registration.read_bytes(), raw)
            controller.clock = lambda: self.now
            self.assertEqual(controller.register_holdout(source, pin), first)
        self.assertEqual(self.prepare(digest)['live_entry_admission']['original_sha256'], body['original_sha256'])

    def test_holdout_publisher_uses_custody_and_preserves_the_original_on_retry(self):
        from contextlib import nullcontext
        from executor.live_ctl import Controller

        digest, files = self.package()
        path, body = install_holdout_receipt(self.consumer, digest, self.profile, files, self.now, self.expiry)
        path.unlink()
        approved = body['original_sha256']
        evaluation = path.parent / 'originals' / (approved + '.json')
        original = evaluation.read_bytes()
        controller = Controller(root=self.root, clock=lambda: self.now)
        source = 'd' * 40
        with (patch.object(controller, '_admission_publisher', side_effect=lambda *_: nullcontext((self.consumer, self.profile))),
              patch.object(controller, 'holdout_custody_ready') as isolated):
            isolated.side_effect = ValueError('fixture_unisolated_intake')
            with self.assertRaisesRegex(ValueError, 'fixture_unisolated_intake'):
                controller.holdout_receipt(source, digest, approved)
            isolated.side_effect = None
            evaluation.write_bytes(original + b' ')
            with self.assertRaisesRegex(ContractError, 'live_holdout_original_changed'):
                controller.holdout_receipt(source, digest, approved)
            evaluation.write_bytes(original)
            self.assertFalse(path.exists())
            conflict = canonical(dict(body, valid_until=self.now.isoformat()))
            path.write_bytes(conflict)
            with self.assertRaisesRegex(ContractError, 'live_holdout_protected_receipt_conflict'):
                controller.holdout_receipt(source, digest, approved)
            self.assertEqual(path.read_bytes(), conflict)
            path.unlink()
            receipt = controller.holdout_receipt(source, digest, approved)
            self.assertEqual(path.read_bytes(), canonical(body))
            self.assertEqual(receipt['receipt_sha256'], sha256(path.read_bytes()))
            with self.consumer.connect() as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM runs').fetchone(), (0,))
            record = self.prepare(digest)
            self.assertEqual(record['live_entry_admission']['receipt_sha256'], receipt['receipt_sha256'])
            self.assertEqual(controller.holdout_receipt(source, digest, approved), receipt)
            path.unlink()
            with self.assertRaisesRegex(ContractError, 'live_holdout_receipt_existing_run'):
                controller.holdout_receipt(source, digest, approved)
            self.assertFalse(path.exists())

    def _live_predecessor(self, digest, record):
        from executor import native_prepare_profile

        fixed = Path(record['account_gate_scope']['live_switch_file'])
        originals = {
            fixed: {'phase': 'ON', 'enabled': True, 'manage_existing': True,
                    'run_id': record['run_id'], 'package_sha256': digest},
            fixed.with_name('native_live_runtime.json'): {'selected_package_sha256': digest},
        }
        original_reader = native_prepare_profile.protected

        def read_fixture(path, **kwargs):
            if Path(path) not in originals:
                return original_reader(path, **kwargs)
            target = self.root / Path(path).name
            target.write_bytes(canonical(originals[Path(path)]))
            target.chmod(0o600)
            return original_reader(target, **kwargs)

        return patch.object(native_prepare_profile, 'protected', side_effect=read_fixture)

    def test_r1314_observation_only_migration_needs_exact_new_source_and_originals(self):
        from executor.native_renewal_custody import retain_trainer_originals

        transition = R1314_TRAINER_OBSERVATION
        origin, observer = transition['origin'], transition['observer']
        stamp = int(self.now.timestamp())
        old, old_files = self.package(trained=stamp-20, origin=origin, trainer=transition['before'])
        install_holdout_receipt(self.consumer, old, self.profile, old_files, self.now, self.expiry)
        incumbent = self.prepare(old)
        new, new_files = self.package(trained=stamp-10, origin=origin, trainer=transition['after'], observer=observer)
        wrong_source, _ = self.package(trained=stamp-9, origin=origin, trainer='d'*64, observer=observer)
        wrong_recipe, _ = self.package(trained=stamp-8, origin=origin, trainer=transition['after'], observer=observer,
                                       threshold=2)
        wrong_origin, _ = self.package(trained=stamp-7, trainer=transition['after'], observer=observer)
        with self._live_predecessor(old, incumbent):
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (old,))
            for name in ('freqai_research.py', 'freqai_multi_target_strategy.py'):
                changed, _ = self.package(trained=stamp-6, origin=origin, trainer=transition['after'],
                                          observer=observer, recipe_sources={name: '9'*64})
                with self.subTest(changed_source=name), self.assertRaisesRegex(ContractError, 'live_renewal_training_binding'):
                    self.consumer.plan_live_renewal(changed, self.profile, now=self.now)
            for wrong in (wrong_source, wrong_recipe, wrong_origin):
                with self.subTest(wrong=wrong), self.assertRaisesRegex(ContractError, 'live_renewal_training_binding'):
                    self.consumer.plan_live_renewal(wrong, self.profile, now=self.now)
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_original_missing'):
                self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            custody = self.consumer.directory / 'native_fit_originals'
            custody.mkdir(mode=0o700)
            pins = custody/'source_pins.json'
            originals = self.native_originals[new]
            good_pins = originals['source_pins.json']
            pins.write_bytes(canonical(dict(json.loads(good_pins), observer_source_sha256='f'*64)))
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_source_pins'):
                self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            pins.write_bytes(good_pins)
            raw_export = next(raw for name, raw in originals.items() if name.endswith('.export.json'))
            raw_metadata = next(raw for name, raw in originals.items() if name.endswith('.metadata.json'))
            retain_trainer_originals(self.consumer.directory, os.geteuid(), {'ETH/USDT:USDT': (raw_export, raw_metadata)})
            receipt = self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            path, _ = install_holdout_receipt(self.consumer, new, self.profile, new_files, self.now, self.expiry)
            path.write_bytes(receipt)
            admission = self.prepare(new)['live_entry_admission']
            self.assertEqual(admission['trainer_observation_transition'], transition)
            self.assertEqual(admission['previous_digest'], old)
            self.consumer.check_live_selection(new, now=self.now, predecessor=old)

    def test_fixed_controller_imports_originals_and_releases_waiting_successor(self):
        from executor import live_ctl

        stamp = int(self.now.timestamp())
        old, files = self.package(trained=stamp - 20)
        install_holdout_receipt(self.consumer, old, self.profile, files, self.now, self.expiry)
        incumbent = self.prepare(old)
        successor, _ = self.package(trained=stamp - 10)
        custodied = self.consumer.directory / 'native_fit_originals'
        custodied.mkdir(mode=0o700)
        originals = self.native_originals[successor]
        pins = json.loads(originals['source_pins.json'])
        (custodied / 'source_pins.json').write_bytes(canonical(pins))
        export = next(raw for name, raw in originals.items() if name.endswith('.export.json'))
        metadata = originals[json.loads(export)['native_files']['metadata']['sha256'] + '.metadata.json']
        pair = json.loads(export)['pair']
        capture = dict(schema_version=1, source_pins=pins,
            captures={pair: [b64encode(raw).decode() for raw in (export, metadata)]})
        original = sha256(canonical({'source_pins': pins, 'originals': {pair:
            {'export_sha256': sha256(export), 'metadata_sha256': sha256(metadata)}}}))
        release = self.root / 'approved-release'
        release.mkdir()
        (release / 'live-profile.json').write_bytes(self.profile.read_bytes())
        source = 'd' * 40
        manifest = dict(files=dict.fromkeys(('executor/live_ctl.py', 'executor/native_renewal_custody.py',
            'executor/freqtrade_consumer.py', 'executor/live_first_entry_v1.py', 'producer/freqai_fit_observation.py',
            'executor/engineering_source_v1.py', 'live-profile.json')))
        controller = live_ctl.Controller(root=self.root, clock=lambda: self.now)
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (old,))
            old_record = c.execute('SELECT record FROM runs WHERE digest=?', (old,)).fetchone()[0]
        original_lstat = Path.lstat

        def lstat(path):
            value = original_lstat(path)
            if path in (self.store.db, self.consumer.db):
                return SimpleNamespace(st_uid=0, st_mode=value.st_mode, st_nlink=value.st_nlink)
            return value

        def submit(pin, previous_record=sha256(old_record)):
            args = (source, successor, pin, old, incumbent['run_id'], previous_record)
            return live_ctl.renewal_command(controller, args, io.BytesIO(canonical(dict(capture, original_sha256=pin))))

        with (self._live_predecessor(old, incumbent),
              patch.object(live_ctl, '__file__', str(release/'executor/live_ctl.py')),
              patch.object(live_ctl, 'read_fixed', return_value=manifest),
              patch.object(live_ctl, 'selection_lock') as lock,
              patch.object(controller, 'deployment', return_value={'source_commit': source, 'release_root': str(release)}),
              patch.object(Path, 'lstat', lstat), patch('executor.native_test_rotation._market_possible')):
            rejected = {}
            self.assertIsNone(_candidate(self.consumer, self.profile, self.now, rejected,
                                         execution_mode='LIVE', predecessor=old))
            self.assertEqual(rejected[successor], PENDING_LIVE_RECEIPT)
            with self.assertRaisesRegex(ContractError, 'live_renewal_publisher_predecessor_changed'):
                submit(original, 'f' * 64)
            with self.assertRaisesRegex(ContractError, 'live_renewal_expected_original'):
                submit('f' * 64)
            self.assertEqual(list(custodied.iterdir()), [custodied / 'source_pins.json'])
            self.assertFalse(self.consumer.live_entry_receipt_path(successor).exists())
            shown = submit(original)
            self.assertEqual(shown, submit(original))
            self.assertEqual(lock.return_value.__enter__.call_count, 4)
            self.assertFalse((self.consumer.directory / successor).exists())
            prepared = _candidate(self.consumer, self.profile, self.now, rejected,
                                  execution_mode='LIVE', predecessor=old)
            self.assertEqual(prepared['live_entry_admission']['receipt_sha256'], shown['receipt_sha256'])

    def test_renewal_cannot_grant_first_entry_to_legacy_or_probe_predecessor(self):
        from executor.native_renewal_custody import retain_trainer_originals

        trained = int(self.now.timestamp())
        old, files = self.package(trained=trained-20)
        install_holdout_receipt(self.consumer, old, self.profile, files, self.now, self.expiry)
        incumbent = self.prepare(old)
        successor, _ = self.package(trained=trained-10)
        originals = self.native_originals[successor]
        custody = self.consumer.directory / 'native_fit_originals'
        custody.mkdir(mode=0o700)
        (custody / 'source_pins.json').write_bytes(originals['source_pins.json'])
        export = next(raw for name, raw in originals.items() if name.endswith('.export.json'))
        metadata = next(raw for name, raw in originals.items() if name.endswith('.metadata.json'))
        training_pin = retain_trainer_originals(self.consumer.directory, os.geteuid(), {'ETH/USDT:USDT': (export, metadata)})
        with self._live_predecessor(old, incumbent), self.consumer.connect() as c:
            original = json.loads(c.execute('SELECT record FROM runs WHERE digest=?', (old,)).fetchone()[0])
            binding = self.consumer.directory / old / 'input/binding.json'
            for kind in (None, PROBE):
                with self.subTest(predecessor_kind=kind):
                    record = dict(original)
                    if kind is None:
                        record.pop('live_entry_admission')
                    else:
                        record['live_entry_admission'] = dict(original['live_entry_admission'], kind=kind)
                    atomic(binding, canonical(record), before=binding.read_bytes(), mode=0o444)
                    c.execute("UPDATE runs SET record=?,status='RUNNING' WHERE digest=?", (canonical(record), old))
                    c.commit()
                    with self.assertRaisesRegex(ContractError, 'live_renewal_predecessor_admission'):
                        self.consumer.plan_live_renewal(successor, self.profile, now=self.now)
                    self.assertFalse(self.consumer.live_entry_receipt_path(successor).exists())

            # Recreate receipts already issued by the previous release. Their exact bindings
            # must still recover the incumbent but must not sponsor a new paper qualification.
            ancestor, ancestor_files = self.package(trained=trained-35)
            root_path, _ = install_holdout_receipt(self.consumer, ancestor, self.profile, ancestor_files,
                                                   self.now, self.expiry, historical=True)
            anchor = dict(package_sha256=ancestor, receipt_sha256=sha256(root_path.read_bytes()))
            path, history = install_holdout_receipt(self.consumer, old, self.profile, files, self.now,
                                                    self.expiry, historical=True)
            for previous, extra in ((history, {}), (dict(history, kind=RENEWAL,
                    decision=dict(root_holdout=anchor)), {'root_holdout': anchor})):
                with self.subTest(historical_predecessor=previous['kind']):
                    path.write_bytes(canonical(previous))
                    admission = dict(original['live_entry_admission'], kind=previous['kind'],
                                     receipt_sha256=sha256(path.read_bytes()),
                                     original_sha256=previous['original_sha256'], **extra)
                    record = dict(original, live_entry_admission=admission)
                    atomic(binding, canonical(record), before=binding.read_bytes(), mode=0o444)
                    c.execute("UPDATE runs SET record=?,status='RUNNING' WHERE digest=?", (canonical(record), old))
                    c.commit()
                    with self.assertRaisesRegex(ContractError, 'live_holdout_first_exposure_needs_independent_evidence'):
                        self.consumer.plan_live_renewal(successor, self.profile, now=self.now)
                    predecessor = (old, record['run_id'], sha256(canonical(record)))
                    with self.assertRaisesRegex(ContractError, 'live_holdout_first_exposure_needs_independent_evidence'):
                        self.consumer.publish_live_renewal(successor, self.profile, now=self.now,
                            expected_original_sha256=training_pin, expected_predecessor=predecessor)
                    recovered = self.consumer.prepare(old, now=self.now + timedelta(hours=2), execution_mode='LIVE')
                    self.assertTrue(recovered['resumed'])
                    self.assertFalse(recovered['new_entries_allowed'])
                    self.assertEqual(recovered['run_id'], incumbent['run_id'])
                    self.assertEqual(path.read_bytes(), canonical(previous))
                    self.assertFalse(self.consumer.live_entry_receipt_path(successor).exists())

    def test_signed_rollover_uses_local_running_predecessor_and_preserves_its_identity(self):
        from executor import engineering_source_v1
        from executor.native_renewal_custody import capture_trainer_originals, retain_trainer_originals

        stamp = int(self.now.timestamp())
        old, files = self.package(trained=stamp - 20)
        install_holdout_receipt(self.consumer, old, self.profile, files, self.now, self.expiry)
        incumbent = self.prepare(old)
        new, _ = self.package(trained=stamp - 10)
        different_recipe, _ = self.package(trained=stamp - 5, threshold=2)
        changed_fit, changed_files = self.package(trained=stamp - 1, fit=-10)
        with self._live_predecessor(old, incumbent):
            with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                self.prepare(new)  # A locally selected PREPARED row has not actually run.
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_binding'):
                self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (old,))
            with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                self.prepare(different_recipe)
            for digest in (new, changed_fit):
                with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
                    self.prepare(digest)
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_original_missing'):
                self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            custody = self.consumer.directory / 'native_fit_originals'
            custody.mkdir()
            custody.chmod(0o770)
            with self.assertRaisesRegex(ContractError, 'live_renewal_original_custody'):
                self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            custody.chmod(0o700)
            training_originals = self.native_originals[new]
            (custody / 'source_pins.json').write_bytes(training_originals['source_pins.json'])
            _, raw_export = next((name, raw) for name, raw in training_originals.items() if name.endswith('.export.json'))
            export = json.loads(raw_export)
            version = export['model_version']
            pair = export['pair']
            trainer = self.root / 'native-models' / ('sub-train-' + version)
            trainer.mkdir(parents=True)
            registry = trainer.parent / 'pair_dictionary.json'
            entry = dict(data_path=str(trainer), model_filename=version, trained_timestamp=export['trained_timestamp'])
            registry.write_bytes(canonical({pair: entry}))
            marker = trainer / (version + '_qf_affine_export.json')
            marker.write_bytes(raw_export)
            metadata = export['native_files']['metadata']
            original_metadata = training_originals[metadata['sha256'] + '.metadata.json']
            (trainer / metadata['filename']).write_bytes(original_metadata)
            def capture():
                return capture_trainer_originals(registry, [pair], owner=os.getuid(),
                    trainer_source_sha256='a'*64, observer_source_sha256='b'*64)

            registry.write_bytes(canonical({pair: dict(entry, data_path=str(custody))}))
            with self.assertRaisesRegex(ContractError, 'live_renewal_trainer_registry_path'):
                capture()
            registry.write_bytes(canonical({pair: entry}))
            originals = capture()
            self.assertEqual(originals[pair], (raw_export, original_metadata))
            owner = os.geteuid()
            original_write = engineering_source_v1.write_once

            def interrupted(path, raw):
                if path.name == 'metadata.json':
                    raise OSError('interrupted custody write')
                original_write(path, raw)

            with patch.object(engineering_source_v1, 'write_once', side_effect=interrupted):
                with self.assertRaisesRegex(OSError, 'interrupted custody write'):
                    retain_trainer_originals(self.consumer.directory, owner, originals)
            self.assertFalse((custody / export['export_sha256']).exists())
            self.assertFalse(list(custody.glob('.fit-stage-*')))
            published = retain_trainer_originals(self.consumer.directory, owner, originals)
            self.assertEqual(retain_trainer_originals(self.consumer.directory, owner, originals), published)
            receipt = self.consumer.plan_live_renewal(new, self.profile, now=self.now)
            with self.consumer.connect() as c:
                self.assertIsNone(c.execute('SELECT 1 FROM runs WHERE digest=?', (new,)).fetchone())
                old_record = c.execute('SELECT record FROM runs WHERE digest=?', (old,)).fetchone()[0]
            self.assertFalse((self.consumer.directory / new).exists())
            path = self.consumer.directory / 'live_entry_receipts' / (new + '.json')
            self.assertFalse(path.exists())
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_original_missing'):
                self.consumer.plan_live_renewal(changed_fit, self.profile, now=self.now)
            successor_rejections = {}

            def select_successor():
                with (patch('executor.native_test_rotation.ranked_packages', return_value=[new]),
                      patch('executor.native_test_rotation._market_possible')):
                    return _candidate(self.consumer, self.profile, self.now, successor_rejections,
                                      execution_mode='LIVE', predecessor=old)

            self.assertIsNone(select_successor())
            self.assertEqual(successor_rejections, {new: PENDING_LIVE_RECEIPT})
            predecessor = (old, incumbent['run_id'], sha256(old_record))
            publish = self.consumer.publish_live_renewal
            with self.assertRaisesRegex(ContractError, 'live_renewal_expected_original'):
                publish(new, self.profile, now=self.now, expected_original_sha256='f' * 64,
                        expected_predecessor=predecessor)
            with self.assertRaisesRegex(ContractError, 'live_renewal_publisher_predecessor_changed'):
                publish(new, self.profile, now=self.now, expected_original_sha256=published,
                        expected_predecessor=(*predecessor[:2], 'f' * 64))
            self.assertFalse(path.exists())
            path.write_bytes(b'{"unrelated":"existing"}')
            with self.assertRaisesRegex(ContractError, 'live_renewal_protected_receipt_conflict'):
                publish(new, self.profile, now=self.now, expected_original_sha256=published,
                        expected_predecessor=predecessor)
            self.assertEqual(path.read_bytes(), b'{"unrelated":"existing"}')
            path.unlink()
            for _ in range(2):
                self.assertEqual(publish(new, self.profile, now=self.now, expected_original_sha256=published,
                                         expected_predecessor=predecessor), sha256(receipt))
            self.assertEqual(path.read_bytes(), receipt)
            wrong, bad_body = install_holdout_receipt(self.consumer, changed_fit, self.profile, changed_files,
                                                      self.now, self.expiry)
            wrong.write_bytes(canonical(dict(bad_body, kind=RENEWAL, decision=json.loads(receipt)['decision'])))
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_binding'):
                self.prepare(changed_fit)
            following = select_successor()
            self.assertEqual(following['live_entry_admission']['kind'], RENEWAL)
            self.assertEqual(following['live_entry_admission']['root_holdout'], {
                'package_sha256': old, 'receipt_sha256': incumbent['live_entry_admission']['receipt_sha256']})
            self.assertFalse(successor_rejections)
            original_path = custody / export['export_sha256'] / 'metadata.json'
            correct = original_path.read_bytes()
            original_path.write_bytes(correct + b" ")
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_original_changed'):
                self.consumer.check_live_selection(new, now=self.now, predecessor=old)
            with self.assertRaisesRegex(ContractError, 'live_renewal_original_conflict'):
                retain_trainer_originals(self.consumer.directory, owner, originals)
            self.assertEqual(original_path.read_bytes(), correct + b' ')
            original_path.write_bytes(correct)
            with self.assertRaisesRegex(ContractError, 'live_renewal_selection_predecessor_changed'):
                self.consumer.check_live_selection(new, now=self.now, predecessor='a' * 64)
            self.consumer.check_live_selection(new, now=self.now, predecessor=old)

            third, _ = self.package(trained=stamp)
            third_files = self.native_originals[third]
            next_export = next(raw for name, raw in third_files.items() if name.endswith('.export.json'))
            next_metadata = next(raw for name, raw in third_files.items() if name.endswith('.metadata.json'))
            retain_trainer_originals(self.consumer.directory, owner, {pair: (next_export, next_metadata)})
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='STOPPED' WHERE digest=?", (old,))
                c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (new,))
            with self._live_predecessor(new, following):
                third_receipt = json.loads(self.consumer.plan_live_renewal(third, self.profile, now=self.now))
                self.assertEqual(third_receipt['decision']['root_holdout'],
                                 following['live_entry_admission']['root_holdout'])
                original_receipt = self.consumer.live_entry_receipt_path(old)
                original_receipt.write_bytes(original_receipt.read_bytes() + b' ')
                with self.assertRaisesRegex(ContractError, 'live_renewal_predecessor_receipt_changed'):
                    self.consumer.plan_live_renewal(third, self.profile, now=self.now)
