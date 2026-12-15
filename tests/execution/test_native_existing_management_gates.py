"""Native supervisor _existing_live_management gate by gate: which failed live units may resume their remaining duty,
with every check of the current selection, the owner switch, the loaded identity, the open duty and its order
identity, and the order of the quiet and single-slot checks. Collaborators are stand-ins; no engine, venue or order."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from executor import account_native_client as A, account_native_root as AR, native_recovery_v1 as R
from producer.contract_v1 import ContractError

PACKAGE = 'a' * 64
LOADED_KEYS = ('run_id', 'package_sha256', 'strategy_class', 'strategy_sha256', 'params_sha256',
               'account_gate_config_sha256', 'daily_support_sha256', 'account_execution_role', 'execution_profile_sha256')


class Management(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / PACKAGE
        (self.base / 'state').mkdir(parents=True)
        (self.base / 'state/loaded_runtime.json').write_text('{}')
        self.version = A.HUB_LIVE_ENGINE_VERSIONS[-1]
        self.record = dict(mode='LIVE', run_id='live-' + '1' * 32, package_sha256=PACKAGE, strategy_class='Fixture',
                           strategy_sha256='b' * 64, params_sha256='c' * 64, account_gate_config_sha256='d' * 64,
                           daily_support_sha256={'support.py': 'e' * 64}, account_execution_role='ORIGINAL_STRATEGY',
                           execution_profile_sha256='f' * 64, freqtrade_version_required=self.version,
                           account_gate_scope={'source_commit': '2' * 40, 'live_switch_file': '/control/switch.json'})
        self.proof = {'schema': 'native_current_LIVE_runtime_v1', 'value': 1}
        self.row = {'LoadState': 'loaded', 'ActiveState': 'failed'}
        self.limits = SimpleNamespace(uid=65532, cpu_millis=500)
        self.events = []
        self.connection = Mock()
        consumer = SimpleNamespace(directory=self.root, _authoritative=Mock(side_effect=lambda r: dict(r)), connect=self.connect)
        self.s = SimpleNamespace(consumer=consumer, limits=self.limits)
        self.cfg = {'selected_package_sha256': PACKAGE, 'preflight': dict(self.proof), 'limits': {'uid': 65532, 'cpu_millis': 500}}
        self.switch = {'manage_existing': True, 'enabled': False, 'source_commit': '2' * 40,
                       'run_id': self.record['run_id'], 'package_sha256': PACKAGE}
        self.loaded = dict({k: self.record[k] for k in LOADED_KEYS}, account_gate_source_commit='2' * 40,
                           freqtrade_version=self.version, dry_run=False, exchange_credentials_present=True, started_at='x')
        self.snapshot = {'trades': [{'id': 1, 'is_open': True}], 'orders': [{'ft_trade_id': 1, 'ft_is_open': True}],
                         'filled_positions': {'1': {'amount': '0'}},
                         'events': [{'trade_id': 1, 'kind': 'ENTRY', 'signal_at': '2026-12-15T00:00:00Z'}]}
        for target, name, value in (
                (N, '_configuration', lambda: self.note('configuration', self.cfg)),
                (N, 'NativeLimits', lambda **kwargs: SimpleNamespace(**kwargs)),
                (N, '_read', self.fake_read),
                (N, 'collect_native', lambda state, record: self.note(('collect', state, record['run_id']), self.snapshot)),
                (A, 'read_fixed', lambda path, owner: self.note(('switch', path, owner), self.switch)),
                (R, '_quiet', lambda supervisor, record: self.note(('quiet', supervisor is self.s, record['run_id']), None)),
                (AR, 'ordinary_slot', lambda consumer, record, c: self.note(('slot', c is self.connection), None)),
                (AR, 'connect_ro', self.fake_connect_ro)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def note(self, event, value):
        self.events.append(event)
        return value

    @contextmanager
    def connect(self):
        self.events.append('connect')
        yield self.connection

    def fake_read(self, path, maximum=50000, owner=0):
        self.events.append(('read', Path(path), owner))
        return json.dumps(self.loaded).encode()

    def fake_connect_ro(self, path, owner):
        self.events.append(('trades', Path(path), owner))
        return Mock()

    def eligible(self, record=None, row=None, proof=None):
        return N.NativeSupervisor._existing_live_management(self.s, self.record if record is None else record,
                                                            self.row if row is None else row,
                                                            self.proof if proof is None else proof)

    def refused(self, reason, **kwargs):
        with self.assertRaises(ContractError) as caught:
            self.eligible(**kwargs)
        self.assertEqual(str(caught.exception), reason)


class Eligible(Management):
    def test_an_armed_loaded_run_with_an_open_order_resumes_in_order(self):
        self.assertIs(self.eligible(), True)
        state = self.base / 'state'
        self.assertEqual(self.events, ['configuration', ('switch', '/control/switch.json', 0),
                                       ('quiet', True, self.record['run_id']), 'connect', ('slot', True),
                                       ('read', state / 'loaded_runtime.json', 65532),
                                       ('trades', state / 'trades.live.sqlite', 65532),
                                       ('collect', state, self.record['run_id'])])
        self.connection.execute.assert_called_once_with('BEGIN')
        self.s.consumer._authoritative.assert_called_once_with(self.record)

    def test_each_hub_live_engine_version_qualifies(self):
        for version in A.HUB_LIVE_ENGINE_VERSIONS:
            with self.subTest(version=version):
                self.loaded['freqtrade_version'] = version
                self.assertIs(self.eligible(dict(self.record, freqtrade_version_required=version)), True)

    def test_a_filled_position_without_an_open_order_is_still_a_duty(self):
        self.snapshot['orders'] = [{'ft_trade_id': 1, 'ft_is_open': False}, {'ft_trade_id': 2, 'ft_is_open': True}]
        self.snapshot['filled_positions'] = {'1': {'amount': '0.001'}}
        self.assertIs(self.eligible(), True)


class NotManagement(Management):
    def test_anything_but_a_failed_loaded_original_live_unit_is_left_paused(self):
        for record in (dict(self.record, mode='DRYRUN'), dict(self.record, account_execution_role='SHADOW'),
                       dict(self.record, freqtrade_version_required='2026.9'),
                       {k: v for k, v in self.record.items() if k != 'mode'}):
            with self.subTest(record=record):
                self.assertIs(self.eligible(record=record), False)
        for proof in ({'schema': 'native_current_TEST_runtime_v1'}, {}):
            with self.subTest(proof=proof):
                self.assertIs(self.eligible(proof=proof), False)
        for row in ({'LoadState': 'masked', 'ActiveState': 'failed'}, {'LoadState': 'loaded', 'ActiveState': 'inactive'},
                    {'LoadState': 'loaded', 'ActiveState': 'active'}, {}):
            with self.subTest(row=row):
                self.assertIs(self.eligible(row=row), False)
        self.assertIs(N.NativeSupervisor._existing_live_management(self.s, self.record, None, self.proof), False)
        self.assertEqual(self.events, [])

    def test_a_never_loaded_run_keeps_its_separate_path(self):
        (self.base / 'state/loaded_runtime.json').unlink()
        self.assertIs(self.eligible(), False)
        self.assertEqual(self.events, [])
        (self.base / 'state/loaded_runtime.json').symlink_to(self.root / 'missing')
        self.assertIs(self.eligible(), True)

    def test_no_open_duty_is_not_management(self):
        for snapshot in ({'trades': [{'id': 1, 'is_open': False}], 'orders': [{'ft_trade_id': 1, 'ft_is_open': True}],
                          'filled_positions': {'1': {'amount': '1'}}, 'events': []},
                         {'trades': [{'id': 1, 'is_open': True}], 'orders': [{'ft_trade_id': 1, 'ft_is_open': False}],
                          'filled_positions': {'1': {'amount': '0'}}, 'events': []},
                         {'trades': [{'id': 1, 'is_open': True}], 'orders': [{'ft_trade_id': 2, 'ft_is_open': True}],
                          'filled_positions': {'1': {'amount': '0'}, '2': {'amount': '0'}}, 'events': []},
                         {'trades': [], 'orders': [], 'filled_positions': {}, 'events': []}):
            with self.subTest(snapshot=snapshot):
                self.snapshot = snapshot
                self.assertIs(self.eligible(), False)


class Refused(Management):
    def test_the_current_selection_must_still_be_this_run(self):
        reason = 'native_management_current_selection_changed'
        for change in (dict(selected_package_sha256='9' * 64), dict(preflight=dict(self.proof, value=2)),
                       dict(limits={'uid': 65532, 'cpu_millis': 600})):
            with self.subTest(change=change):
                saved, self.cfg = self.cfg, dict(self.cfg, **change)
                self.refused(reason)
                self.cfg = saved
        self.assertNotIn(('quiet', True, self.record['run_id']), self.events)

    def test_the_owner_switch_must_arm_management_for_this_run(self):
        for change in (dict(manage_existing=False), dict(manage_existing=1), dict(source_commit='9' * 40),
                       dict(run_id='live-' + '9' * 32), dict(package_sha256='9' * 64)):
            with self.subTest(change=change):
                saved, self.switch = self.switch, dict(self.switch, **change)
                self.refused('native_management_not_armed')
                self.switch = saved
        for key in ('manage_existing', 'source_commit', 'run_id', 'package_sha256'):
            with self.subTest(missing=key):
                saved, self.switch = self.switch, {k: v for k, v in self.switch.items() if k != key}
                self.refused('native_management_not_armed')
                self.switch = saved
        self.assertNotIn(('quiet', True, self.record['run_id']), self.events)

    def test_the_loaded_runtime_must_be_this_live_identity(self):
        reason = 'native_management_loaded_identity'
        changes = [{key: 'changed'} for key in LOADED_KEYS]
        changes += [dict(account_gate_source_commit='9' * 40), dict(freqtrade_version='2026.9'), dict(dry_run=True),
                    dict(dry_run=0), dict(dry_run=None), dict(exchange_credentials_present=False),
                    dict(exchange_credentials_present=1)]
        for change in changes:
            with self.subTest(change=change):
                saved, self.loaded = self.loaded, dict(self.loaded, **change)
                self.refused(reason)
                self.loaded = saved
        for key in (*LOADED_KEYS, 'account_gate_source_commit', 'freqtrade_version', 'dry_run', 'exchange_credentials_present'):
            with self.subTest(missing=key):
                saved, self.loaded = self.loaded, {k: v for k, v in self.loaded.items() if k != key}
                self.refused(reason)
                self.loaded = saved

    def test_every_event_of_a_duty_needs_its_order_identity(self):
        for event in ({'trade_id': 1, 'kind': 'ADJUST', 'signal_at': '2026-12-15T00:00:00Z'},
                      {'trade_id': 1, 'kind': 'EXIT', 'signal_at': 'UNKNOWN'}):
            with self.subTest(event=event):
                self.snapshot['events'] = [self.snapshot['events'][0], event]
                self.refused('native_management_order_identity')
        self.snapshot['events'] = [{'trade_id': 1, 'kind': 'EXIT', 'signal_at': '2026-12-15T04:00:00Z'},
                                   {'trade_id': 2, 'kind': 'ADJUST', 'signal_at': 'UNKNOWN'}]
        self.assertIs(self.eligible(), True)

    def test_a_refused_quiet_or_slot_check_stops_before_the_loaded_runtime(self):
        for target, name in ((R, '_quiet'), (AR, 'ordinary_slot')):
            with self.subTest(name=name), patch.object(target, name, side_effect=ContractError(name + '_refused')):
                self.events.clear()
                with self.assertRaises(ContractError) as caught:
                    self.eligible()
                self.assertEqual(str(caught.exception), name + '_refused')
                self.assertFalse([e for e in self.events if isinstance(e, tuple) and e[0] in ('read', 'trades', 'collect')])


if __name__ == '__main__':
    unittest.main()
