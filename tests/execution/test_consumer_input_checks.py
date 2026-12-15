"""Refusals in the candidate consumer's input, config and launch-limit checks.

Temporary directories and an in-memory record only: nothing is launched,
no venue, keys or orders.
"""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
import json, os, sqlite3, stat, tempfile, unittest

from executor import freqtrade_consumer as C
from executor.position_policy import dynamic_policy
from producer.contract_v1 import ContractError

FRAGMENT = {'timeframe': '5m', 'pairs': ['ETH/USDT:USDT'], 'leverage_max': '1'}
LIMITS = C.Limits(image='registry.local/ft@sha256:' + 'a' * 64, memory_bytes=512_000_000, cpu_millis=500, pids=64,
                  state_bytes=100_000_000, local_preflight_sha256='b' * 64,
                  python_entry='/opt/quant-fabric/06_services/freqtrade/venv/bin/python',
                  readonly_runtime_mounts=(('/opt/quant-fabric/06_services/freqtrade/venv', '/opt/quant-fabric/06_services/freqtrade/venv'),))


def refused(case, fn, reason):
    with case.assertRaises(ContractError) as caught:
        fn()
    case.assertEqual(str(caught.exception), reason)


class Files(unittest.TestCase):
    def test_directory_and_exclusive_write(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            made = C._directory(root / 'a/b')
            self.assertEqual((made, stat.S_IMODE(made.stat().st_mode)), (root / 'a/b', 0o700))
            (root / 'link').symlink_to(root / 'a')
            refused(self, lambda: C._directory(root / 'link'), 'consumer_directory_symlink')
            refused(self, lambda: C._directory(root / 'link/new'), 'consumer_directory_symlink')
            refused(self, lambda: C._directory(root / 'link/b'), 'consumer_directory_symlink')
            (root / 'file').write_text('x'); (root / 'file-link').symlink_to(root / 'file')
            refused(self, lambda: C._directory(root / 'file-link'), 'consumer_directory_symlink')
            target = root / 'input.json'
            old = os.umask(0o077)
            try:
                C._write(target, b'{}')
            finally:
                os.umask(old)
            self.assertEqual((target.read_bytes(), stat.S_IMODE(target.stat().st_mode)), (b'{}', 0o444))
            with self.assertRaises(FileExistsError):
                C._write(target, b'[]')
            self.assertEqual(target.read_bytes(), b'{}')
            db_dir = root / 'consumer'; db_dir.mkdir()
            (db_dir / 'consumer.sqlite3').symlink_to(root / 'elsewhere.sqlite3')
            refused(self, lambda: C.Consumer(None, db_dir), 'consumer_database_symlink')
            self.assertFalse((root / 'elsewhere.sqlite3').exists())


class Parameters(unittest.TestCase):
    def mode(self, value):
        return C.parameter_mode(json.dumps(value).encode(), 'Strat')

    def test_official_and_defaults(self):
        self.assertEqual(self.mode({}), 'DEFAULTS')
        good = {'strategy_name': 'Strat', 'params': {'buy': {'x': 1}, 'protection': {}}, 'ft_stratparam_v': 1, 'export_time': 't'}
        self.assertEqual(self.mode(good), 'OFFICIAL_SIDECAR')
        for name, value in (('list', []), ('class', {**good, 'strategy_name': 'Other'}), ('params type', {**good, 'params': []}),
                            ('extra key', {**good, 'note': 1}), ('no params', {'strategy_name': 'Strat'})):
            with self.subTest(name):
                refused(self, lambda: self.mode(value), 'params_official_format_required')
        refused(self, lambda: self.mode({**good, 'params': {'custom': {}}}), 'params_space_not_supported')
        refused(self, lambda: self.mode({**good, 'params': {'buy': 1}}), 'params_space_object_required')
        refused(self, lambda: C.parameter_mode(b'{"a":1,"a":2}', 'Strat'), 'duplicate_data_key')

    def test_any_param_id_goes_to_the_source_frozen_check(self):
        # A partial flat dict that names a param_id is never read as an official sidecar.
        refused(self, lambda: C.parameter_mode(b'{"param_id":"x"}', 'Strat', b''),
                'source_frozen_params_exact_fields_required')
        refused(self, lambda: C.parameter_mode(b'{"param_id":"x","strategy_name":"Strat","params":{}}', 'Strat', b''),
                'source_frozen_params_exact_fields_required')


class Config(unittest.TestCase):
    def test_modes_and_dynamic_policy(self):
        dry = C.config_for(FRAGMENT)
        self.assertEqual((dry['dry_run'], dry['dry_run_wallet'], dry['stake_amount'], dry['margin_mode']), (True, 500, 20, 'isolated'))
        self.assertEqual(dry['exchange']['key'], '')
        refused(self, lambda: C.config_for(FRAGMENT, 'PAPER'), 'consumer_execution_mode')
        live = C.config_for(FRAGMENT, 'LIVE')
        self.assertNotIn('dry_run_wallet', live)
        self.assertEqual((live['dry_run'], live['available_capital']), (False, 500))
        self.assertEqual((live['exchange']['enable_ws'], live['exchange']['ccxt_config']['maxRetriesOnFailure'],
                          live['exchange']['ccxt_config']['options']['maxRetriesOnFailure']), (False, 0, 0))
        exchange = {**FRAGMENT, 'leverage_max': 'EXCHANGE'}
        refused(self, lambda: C.config_for(exchange), 'exchange_leverage_dynamic_profile_required')
        policy = dynamic_policy()
        refused(self, lambda: C.config_for(exchange, account_policy=policy), 'simulation_wallet_source_required')
        got = C.config_for(exchange, account_policy=policy, simulation_wallet='321.5')
        self.assertEqual((got['dry_run_wallet'], got['stake_amount'], got['liquidation_buffer'], got['amount_reserve_percent']),
                         (321.5, 0.0001, 0, 0))
        live = C.config_for(exchange, 'LIVE', account_policy=policy)
        self.assertNotIn('available_capital', live)
        with self.assertRaisesRegex(ValueError, '^dynamic_policy_fields$'):
            C.config_for(exchange, account_policy={**policy, 'drawdown_fraction': '1'}, simulation_wallet='1')


class LaunchLimits(unittest.TestCase):
    def test_limits(self):
        self.assertIsNone(LIMITS.validate())
        for name, change in (('image tag', {'image': 'ft:latest'}), ('preflight', {'local_preflight_sha256': 'B' * 64})):
            with self.subTest(name):
                refused(self, lambda: replace(LIMITS, **change).validate(), 'pinned_runtime_preflight_required')
        for name, change in (('entry root', {'python_entry': '/usr/bin/python3'}),
                             ('entry dots', {'python_entry': '/opt/quant-fabric/06_services/freqtrade/../x'}),
                             ('entry comma', {'python_entry': '/opt/quant-fabric/06_services/freqtrade/a,b'}),
                             ('no mounts', {'readonly_runtime_mounts': ()})):
            with self.subTest(name):
                refused(self, lambda: replace(LIMITS, **change).validate(), 'fixed_local_runtime_required')
        for source, target in (('relative', 'relative'), ('/opt/a', '/opt/b'), ('/opt/', '/opt/'), ('/usr', '/usr'),
                               ('/opt/quant-fabric/09_configs', '/opt/quant-fabric/09_configs'), ('/home/u', '/home/u'),
                               ('/var/run/docker.sock', '/var/run/docker.sock'), ('/opt/x/../y', '/opt/x/../y')):
            with self.subTest(source=source):
                refused(self, lambda: replace(LIMITS, readonly_runtime_mounts=((source, target),)).validate(), 'runtime_mount_boundary')
        for name, change in (('memory low', {'memory_bytes': 255_999_999}), ('memory high', {'memory_bytes': 1_500_000_001}),
                             ('memory bool', {'memory_bytes': True}), ('memory float', {'memory_bytes': 512_000_000.0}), ('cpu low', {'cpu_millis': 99}), ('cpu high', {'cpu_millis': 2001}),
                             ('pids low', {'pids': 15}), ('pids high', {'pids': 129}), ('state low', {'state_bytes': 15_999_999}),
                             ('state high', {'state_bytes': 1_000_000_001}), ('cpu float', {'cpu_millis': 500.0})):
            with self.subTest(name):
                refused(self, lambda: replace(LIMITS, **change).validate(), 'finite_consumer_limits_required')
        for change in ({'memory_bytes': 256_000_000}, {'memory_bytes': 1_500_000_000}, {'cpu_millis': 100}, {'cpu_millis': 2000},
                       {'pids': 16}, {'pids': 128}, {'state_bytes': 16_000_000}, {'state_bytes': 1_000_000_000}):
            with self.subTest(edge=change):
                self.assertIsNone(replace(LIMITS, **change).validate())


class OrderBinding(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:'); self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE runs(digest TEXT PRIMARY KEY, run_id TEXT, status TEXT, prepared_at TEXT, record BLOB);'
                              'CREATE TABLE order_events(event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, body BLOB NOT NULL);')
        self.record = {'package_sha256': 'c' * 64, 'run_id': 'run-1', 'strategy_class': 'Strat',
                       'pairs': ['ETH/USDT:USDT'], 'mode': 'DRYRUN'}
        self.db.execute('INSERT INTO runs VALUES(?,?,?,?,?)', ('c' * 64, 'run-1', 'PREPARED', 't', b'{}'))

        class Conn:
            def __init__(inner): pass
            def __enter__(inner): return self.db
            def __exit__(inner, *a): return False
        self.consumer = NS(_authoritative=lambda record: record, connect=Conn)
        self.fields = dict(pair='ETH/USDT:USDT', order_id='o-1', trade_id=1, status='open', signal_at='UNKNOWN',
                           order_at='2026-12-04T00:00:00Z', snapshot_sha256='d' * 64)

    def bind(self, **change):
        return C.Consumer.bind_order(self.consumer, self.record, **{**self.fields, **change})

    def test_fields_run_and_duplicate(self):
        first = self.bind()
        self.assertEqual((first['duplicate'], first['signal_binding']), (False, 'UNKNOWN'))
        self.assertTrue(self.bind()['duplicate'])
        self.assertEqual(self.bind(signal_at='2026-12-04T00:00:00Z')['signal_binding'], 'RECORDED_NOT_INDEPENDENTLY_VERIFIED')
        for name, change in (('pair', {'pair': 'SOL/USDT:USDT'}), ('order id type', {'order_id': 1}), ('order id empty', {'order_id': ''}),
                             ('order id long', {'order_id': 'x' * 256}), ('trade id', {'trade_id': 0}), ('trade id type', {'trade_id': '1'}),
                             ('status', {'status': 'pending'}), ('snapshot', {'snapshot_sha256': 'D' * 64})):
            with self.subTest(name):
                refused(self, lambda: self.bind(**change), 'order_binding_fields')
        self.assertEqual(self.bind(order_id='x' * 255)['order_id'], 'x' * 255)
        self.assertEqual(self.bind(order_id='x')['order_id'], 'x')
        with self.assertRaises(ContractError):
            self.bind(order_at='yesterday')
        with self.assertRaises(ContractError):
            self.bind(signal_at='later')
        self.db.execute("UPDATE runs SET run_id='run-2'")
        count = self.db.execute('SELECT count(*) FROM order_events').fetchone()
        refused(self, lambda: self.bind(order_id='o-2'), 'order_run_not_prepared')
        self.assertEqual(self.db.execute('SELECT count(*) FROM order_events').fetchone(), count)


if __name__ == '__main__':
    unittest.main()
