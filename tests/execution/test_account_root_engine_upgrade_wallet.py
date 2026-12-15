"""Native account Root engine upgrade: the initial wallet binding of the upgraded record to the stopped F70 run, the
unchanged account and signal TTL, and the dry wallet carried into the package configuration without precision loss.
The isolated source, the F70 original check and the configuration builder are stand-ins; no account, venue, order,
credential or real control file is touched."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import unittest

from executor import account_native_root as A
from executor import freqtrade_consumer
from executor.account_gate_v1 import GateError
from producer.contract_v1 import ContractError

SCOPE = {'environment': 'TEST', 'exchange': 'binance', 'account_id': 'qfthin-isolated-20261027-r2'}
PAIRS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
REASON = {
    'binding': '^engine_upgrade_initial_wallet_binding$',
    'scope': '^engine_upgrade_same_account_and_TTL_required$',
    'precision': '^engine_upgrade_wallet_precision_loss$',
    'config': '^engine_upgrade_dry_wallet_reset_or_config$',
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def post_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode() + b'\n'


class Wallet(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.stop = {'initial_equity': '500.25', 'row': {'record': 'F70-ROW'}, 'databases': {}}
        self.old = {'account_gate_scope': dict(SCOPE, signal_ttl_seconds=120, legacy_run_ids=['earlier'])}
        self.conf = {'timeframe': '1h', 'pairs': PAIRS, 'dry_run_wallet': 500.25, 'fixed': 'kept'}
        self.raw = json.dumps(self.conf).encode()
        self.record = {'account_gate_scope': dict(SCOPE, signal_ttl_seconds=120, legacy_run_ids=[]),
                       'package_sha256': 'pkg', 'pairs': list(PAIRS), 'config_sha256': digest(self.raw)}
        self.bind()
        self.consumer = SimpleNamespace(directory=Path('/srv/consumer'))
        source = SimpleNamespace(sha=self.sha, post_bytes=self.post, _json_sql=self.json_sql,
                                 protected=self.protected, parse=lambda raw: json.loads(raw))
        for target, value in ((A, ('_isolated_source', lambda: source)),
                              (A, ('_engine_upgrade_old', self.upgrade_old)),
                              (freqtrade_consumer, ('config_for', self.config_for))):
            patcher = mock.patch.object(target, *value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def bind(self, **changes):
        binding = {'stop_sha256': digest(post_bytes(self.stop)), 'previous_run_id': A._F70_RUN,
                   'initial_equity': self.stop['initial_equity'], 'scope': A._F70_SCOPE}
        binding.update(changes)
        self.record['engine_upgrade_f70_v1'] = binding

    def sha(self, raw):
        self.log.append(('sha', raw))
        return digest(raw)

    def post(self, value):
        self.log.append(('post_bytes', value))
        return post_bytes(value)

    def json_sql(self, value):
        self.log.append(('json_sql', value))
        return {'sql': value}

    def upgrade_old(self, value):
        self.log.append(('old', value))
        return self.old

    def protected(self, path, cap):
        self.log.append(('protected', path, cap))
        return self.raw

    def config_for(self, *args, **kwargs):
        self.log.append(('config_for', args, kwargs))
        fragment = args[0]
        return {'timeframe': fragment['timeframe'], 'pairs': fragment['pairs'], 'dry_run_wallet': 500,
                'fixed': 'kept'}

    def check(self):
        return A._engine_upgrade_wallet(self.consumer, self.record, self.stop)

    def refused(self, reason, error=ContractError):
        with self.assertRaisesRegex(error, REASON.get(reason, reason)):
            self.check()

    def set_conf(self, **changes):
        self.conf.update(changes)
        self.raw = json.dumps(self.conf).encode()
        self.record['config_sha256'] = digest(self.raw)

    def test_a_bound_upgrade_reads_the_package_config_once_and_returns_nothing(self):
        self.assertIsNone(self.check())
        self.assertEqual([event[0] for event in self.log],
                         ['post_bytes', 'sha', 'json_sql', 'old', 'protected', 'config_for', 'sha'])
        self.assertEqual(self.log[0], ('post_bytes', self.stop))
        self.assertEqual(self.log[2], ('json_sql', 'F70-ROW'))
        self.assertEqual(self.log[3], ('old', {'sql': 'F70-ROW'}))
        self.assertEqual(self.log[4], ('protected', Path('/srv/consumer/pkg/input/config.json'), 50000))
        self.assertEqual(self.log[5], ('config_for', ({'timeframe': '1h', 'pairs': PAIRS},), {}))
        self.assertEqual(self.log[6], ('sha', self.raw))

    def test_the_binding_must_exist_with_exactly_its_four_fields(self):
        del self.record['engine_upgrade_f70_v1']
        self.refused('binding')
        for value in (None, [], 'binding'):
            with self.subTest(value=value):
                self.record['engine_upgrade_f70_v1'] = value
                self.refused('binding')
        self.bind(extra=1)
        self.refused('binding')
        for key in ('stop_sha256', 'previous_run_id', 'initial_equity', 'scope'):
            with self.subTest(key=key):
                self.bind()
                del self.record['engine_upgrade_f70_v1'][key]
                self.refused('binding')
        self.assertNotIn('old', [event[0] for event in self.log])

    def test_each_binding_value_is_checked(self):
        changes = {'stop_sha256': digest(b'other'), 'previous_run_id': 'dry-other',
                   'initial_equity': '500.250', 'scope': json.dumps(['TEST', 'binance', 'other'])}
        for key, value in changes.items():
            with self.subTest(key=key):
                self.bind(**{key: value})
                self.refused('binding')

    def test_the_stop_digest_covers_the_canonical_stop_bytes(self):
        self.stop['databases'] = {'f70/trades.sqlite': 'x'}
        self.refused('binding')
        self.bind()
        self.check()

    def test_the_account_scope_must_be_the_f70_account(self):
        for key, value in (('environment', 'LIVE'), ('exchange', 'okx'), ('account_id', 'other')):
            with self.subTest(key=key):
                self.setUp()
                self.record['account_gate_scope'][key] = value
                self.refused('scope')

    def test_both_records_keep_the_120_second_signal_ttl(self):
        for current, old in ((60, 120), (120, 60), (121, 121), (120, '120'), ('120', 120), (120.5, 120)):
            with self.subTest(current=current, old=old):
                self.setUp()
                self.record['account_gate_scope']['signal_ttl_seconds'] = current
                self.old['account_gate_scope']['signal_ttl_seconds'] = old
                self.refused('scope')

    def test_the_ttl_of_the_checked_old_record_is_used(self):
        self.old['account_gate_scope']['signal_ttl_seconds'] = 60
        self.refused('scope')

    def test_the_account_is_the_fixed_f70_account_not_the_old_record_account(self):
        for record in (self.record, self.old):
            record['account_gate_scope']['account_id'] = 'other'
        self.refused('scope')
        self.setUp()
        self.old['account_gate_scope']['account_id'] = 'other'
        self.check()

    def test_the_upgraded_record_has_no_legacy_runs(self):
        self.record['account_gate_scope']['legacy_run_ids'] = ['dry-old']
        self.refused('scope')
        self.setUp()
        self.record['account_gate_scope']['legacy_run_ids'] = ()
        self.refused('scope')

    def test_the_wallet_must_survive_a_float_round_trip(self):
        self.stop['initial_equity'] = '0.1000000000000000055511151231257827'
        self.bind()
        self.set_conf(dry_run_wallet=0.1)
        self.refused('precision')
        self.assertNotIn('config_for', [event[0] for event in self.log])

    def test_the_wallet_is_compared_by_its_shortest_decimal_form(self):
        self.stop['initial_equity'] = '0.1'
        self.bind()
        self.set_conf(dry_run_wallet=0.1)
        self.check()
        self.setUp()
        self.stop['initial_equity'] = '0.1000000000000000055511151231257827021181583404541015625'
        self.bind()
        self.set_conf(dry_run_wallet=0.1)
        self.refused('precision')

    def test_equal_decimals_with_trailing_zeros_are_accepted(self):
        self.stop['initial_equity'] = '500.2500'
        self.bind()
        self.check()

    def test_an_integer_wallet_is_written_as_a_float(self):
        self.stop['initial_equity'] = '750'
        self.bind()
        self.set_conf(dry_run_wallet=750.0)
        self.check()
        self.set_conf(dry_run_wallet=750)
        self.check()

    def test_the_equity_must_be_a_decimal_string(self):
        for value, reason in ((500, 'decimal_string_required'), ('', 'decimal_string_required'),
                              ('NaN', 'finite_decimal_required'), ('lots', 'invalid_decimal')):
            with self.subTest(value=value):
                self.stop['initial_equity'] = value
                self.bind()
                self.refused('^' + reason + '$', GateError)

    def test_the_config_must_be_the_rebuilt_config_with_the_stop_wallet(self):
        self.set_conf(dry_run_wallet=500)
        self.refused('config')
        self.setUp()
        self.set_conf(dry_run_wallet=500.26)
        self.refused('config')
        self.setUp()
        self.set_conf(extra=True)
        self.refused('config')
        self.setUp()
        self.set_conf(fixed='changed')
        self.refused('config')

    def test_the_pairs_come_from_the_record_and_the_timeframe_from_the_config(self):
        self.record['pairs'] = PAIRS[:1]
        self.refused('config')
        self.setUp()
        self.set_conf(timeframe='4h')
        self.check()
        self.assertEqual(self.log[5][1][0], {'timeframe': '4h', 'pairs': PAIRS})

    def test_the_config_bytes_must_match_the_record_digest(self):
        self.record['config_sha256'] = digest(self.raw + b' ')
        self.refused('config')

    def test_the_config_path_is_inside_the_package_input(self):
        self.record['package_sha256'] = 'other-pkg'
        self.check()
        self.assertEqual(self.log[4][1], Path('/srv/consumer/other-pkg/input/config.json'))


if __name__ == '__main__':
    unittest.main()
