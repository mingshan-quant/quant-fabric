from datetime import datetime, timezone
import json
import unittest

from executor.live_first_entry_v1 import is_forward_checkpoint, rolling_checkpoint_identity


def checkpoint(stamp=100, *, configuration='1' * 64, threshold=1, experiment='registered',
               account='account-a', extra='', fit=None, lifetime=60):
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
