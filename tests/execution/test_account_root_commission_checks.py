"""Native account Root commission handling with stand-ins for the fixed-file reader and the commission module: where
the current commission original is read, how its quotes are published to the entry control, how an entry's quote is
checked against the original before and after retention, and the record scope key.  No account, venue, order,
credential or real file is touched; every collaborator records its call."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import unittest

from executor import account_native_root as A
from producer.contract_v1 import ContractError

JST = timezone(timedelta(hours=9))
CLOCK = datetime(2026, 12, 1, 21, 0, 5, tzinfo=JST)
CLOCK_Z = '2026-12-01T12:00:05Z'
NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)
QUOTE = {'pair': 'BTC/USDT', 'rate': '0.001', 'source_sha256': 's' * 64}
ACTUAL = {'rate': '0.001', 'source_sha256': 's' * 64}


class Log:
    def __init__(self):
        self.events = []

    def reader(self, raw=b'ORIGINAL', error=None):
        def read(path, owner, limit):
            self.events.append(('read', Path(path), owner, limit))
            if error is not None:
                raise error
            return raw
        return read

    def quotes(self, value=None, error=None):
        def quotes(raw, policy, *, at):
            self.events.append(('quotes', raw, policy, at))
            if error is not None:
                raise error
            return dict(value if value is not None else {'BTC/USDT': ACTUAL})
        return quotes

    def check(self, binding, quote, pair, signal_at, *, now, fee_rate=None):
        self.events.append(('check', binding, quote, pair, signal_at, now, fee_rate))

    def names(self):
        return [event[0] for event in self.events]


def root(log, record=None, **attributes):
    r = A.NativeAccountRoot.__new__(A.NativeAccountRoot)
    r.consumer = SimpleNamespace(directory='/srv/consumer')
    r.owner = 4321
    r.record = record if record is not None else {'run_id': 'run-1', 'mode': 'TEST',
                                                  'execution_commission_read': {'policy': 'p'}}
    r.incident = None
    r.cfg = {}
    r.clock = lambda: CLOCK
    r._current_entry_control = {'commission_quotes': {'BTC/USDT': dict(ACTUAL)}}
    r._check_registered_daily = lambda record, body, now: log.events.append(('daily', record, body, now))
    r._retain_commission_original = lambda c, source, raw: log.events.append(('retain', c, source, raw))
    for key, value in attributes.items():
        setattr(r, key, value)
    return r


class CommissionOriginal(unittest.TestCase):
    def test_fixed_current_file_under_the_consumer_is_read_with_owner_and_limit(self):
        log = Log()
        with mock.patch('executor.account_native_client.read_fixed_bytes', log.reader(b'RAW')):
            self.assertEqual(root(log)._commission_original(), b'RAW')
        self.assertEqual(log.events, [('read', Path('/srv/consumer/live_sources/COMMISSION_CURRENT.json'), 4321, 50000)])

    def test_reader_errors_pass_through(self):
        log = Log()
        with mock.patch('executor.account_native_client.read_fixed_bytes', log.reader(error=FileNotFoundError())):
            with self.assertRaises(FileNotFoundError):
                root(log)._commission_original()


class PublishQuotes(unittest.TestCase):
    def publish(self, log, control, record=None, value=None, error=None, read_error=None):
        with mock.patch('executor.account_native_client.read_fixed_bytes', log.reader(error=read_error)), \
                mock.patch('executor.current_commission.quotes', log.quotes(value, error)):
            return root(log, record)._publish_commission_quotes(control)

    def test_no_commission_read_leaves_the_control_alone(self):
        for record in ({'run_id': 'r'}, {'run_id': 'r', 'execution_commission_read': None}):
            with self.subTest(record=record):
                log, control = Log(), {'other': 1}
                self.assertIsNone(self.publish(log, control, record))
                self.assertEqual(control, {'other': 1})
                self.assertEqual(log.events, [])

    def test_current_quotes_are_published_with_the_utc_clock(self):
        log, control = Log(), {'other': 1}
        self.assertIsNone(self.publish(log, control))
        self.assertEqual(control, {'other': 1, 'commission_quotes': {'BTC/USDT': ACTUAL},
                                   'commission_quote_status': 'CURRENT'})
        self.assertEqual(log.events[1], ('quotes', b'ORIGINAL', {'policy': 'p'}, CLOCK_Z))

    def test_empty_quotes_mean_unknown_pairs(self):
        log, control = Log(), {}
        self.publish(log, control, value={})
        self.assertEqual(control, {'commission_quotes': {}, 'commission_quote_status': 'UNKNOWN_PAIRS'})

    def test_empty_quotes_replace_older_published_quotes(self):
        log, control = Log(), {'commission_quotes': {'BTC/USDT': ACTUAL}}
        self.publish(log, control, value={})
        self.assertEqual(control, {'commission_quotes': {}, 'commission_quote_status': 'UNKNOWN_PAIRS'})

    def test_unreadable_or_invalid_source_is_published_as_unknown(self):
        errors = [dict(read_error=FileNotFoundError()), dict(read_error=PermissionError()),
                  dict(error=ValueError()), dict(error=ContractError('x')), dict(error=KeyError('k')),
                  dict(error=TypeError()), dict(error=ZeroDivisionError()), dict(error=InvalidOperation())]
        for kwargs in errors:
            with self.subTest(kwargs=kwargs):
                log, control = Log(), {'commission_quotes': {'old': 1}, 'other': 1}
                self.assertIsNone(self.publish(log, control, **kwargs))
                self.assertEqual(control, {'commission_quotes': {}, 'other': 1,
                                           'commission_quote_status': 'UNKNOWN_CURRENT_SOURCE'})

    def test_unexpected_errors_are_not_hidden(self):
        log, control = Log(), {'commission_quotes': {'old': 1}}
        with self.assertRaises(RuntimeError):
            self.publish(log, control, error=RuntimeError())
        self.assertEqual(control, {'commission_quotes': {'old': 1}})


def body(**changes):
    value = {'fee_rate': '0.001', 'commission_quote': dict(QUOTE), 'pair': 'BTC/USDT',
             'signal_at': '2026-12-01T11:00:00Z', 'client_order_id': 'qf-e-1', 'position_plan': {}}
    value.update(changes)
    return value


class QuoteCheck(unittest.TestCase):
    def run_check(self, log, r=None, request=None, record=None, value=None, base=None):
        r = r or root(log)
        with mock.patch('executor.account_native_client.read_fixed_bytes', log.reader()), \
                mock.patch('executor.current_commission.quotes', log.quotes(value)), \
                mock.patch('executor.current_commission.check_quote', log.check), \
                mock.patch('executor.current_commission.base_quote',
                           base or (lambda q: {'rate': q['rate'], 'source_sha256': q['source_sha256']})):
            return r._commission_quote_check('CONN', r.record if record is None else record,
                                             request or body(), NOW)

    def test_quote_is_checked_against_the_original_retained_and_checked_again_at_the_clock(self):
        log = Log()
        r = root(log)
        self.assertIsNone(self.run_check(log, r))
        self.assertEqual(log.events, [
            ('check', r.record, QUOTE, 'BTC/USDT', '2026-12-01T11:00:00Z', NOW, '0.001'),
            ('read', Path('/srv/consumer/live_sources/COMMISSION_CURRENT.json'), 4321, 50000),
            ('quotes', b'ORIGINAL', {'policy': 'p'}, CLOCK_Z),
            ('retain', 'CONN', 's' * 64, b'ORIGINAL'),
            ('check', r.record, QUOTE, 'BTC/USDT', '2026-12-01T11:00:00Z', CLOCK, '0.001')])

    def test_each_clock_use_takes_a_fresh_reading(self):
        log = Log()
        readings = iter([CLOCK, CLOCK + timedelta(seconds=3)])
        r = root(log, clock=lambda: next(readings))
        self.assertIsNone(self.run_check(log, r))
        self.assertEqual([event for event in log.events if event[0] in ('quotes', 'check')], [
            ('check', r.record, QUOTE, 'BTC/USDT', '2026-12-01T11:00:00Z', NOW, '0.001'),
            ('quotes', b'ORIGINAL', {'policy': 'p'}, CLOCK_Z),
            ('check', r.record, QUOTE, 'BTC/USDT', '2026-12-01T11:00:00Z', CLOCK + timedelta(seconds=3), '0.001')])
        self.assertRaises(StopIteration, next, readings)

    def test_only_the_own_record_writer_may_check(self):
        log = Log()
        r = root(log)
        other = dict(r.record, run_id='run-2')
        with self.assertRaisesRegex(ContractError, '^commission_original_writer_only$'):
            self.run_check(log, r, record=other)
        self.assertEqual(log.events, [])
        self.assertIsNone(self.run_check(Log(), r, record=dict(r.record)))
        log = Log()
        with self.assertRaisesRegex(ContractError, '^commission_original_writer_only$'):
            self.run_check(log, root(log, incident=object()))
        self.assertEqual(log.events, [])

    def test_fee_rate_must_be_text(self):
        for request in (body(fee_rate=Decimal('0.001')), body(fee_rate=None),
                        {k: v for k, v in body().items() if k != 'fee_rate'}, body(fee_rate=0.001)):
            with self.subTest(request=request.get('fee_rate', 'missing')):
                log = Log()
                with self.assertRaisesRegex(ContractError, '^commission_request_fee_rate_required$'):
                    self.run_check(log, request=request)
                self.assertEqual(log.events, [])

    def test_original_quote_must_exist_equal_the_base_quote_and_the_published_control(self):
        cases = {
            'pair missing': dict(value={'ETH/USDT': ACTUAL}),
            'rate differs': dict(value={'BTC/USDT': dict(ACTUAL, rate='0.002')}),
            'base differs': dict(base=lambda q: dict(ACTUAL, rate='0.0010')),
            'control stale': dict(r=lambda log: root(log, _current_entry_control={
                'commission_quotes': {'BTC/USDT': dict(ACTUAL, source_sha256='t' * 64)}})),
            'control missing': dict(r=lambda log: root(log, _current_entry_control={})),
        }
        for name, kwargs in cases.items():
            with self.subTest(name):
                log = Log()
                if 'r' in kwargs:
                    kwargs = dict(kwargs, r=kwargs['r'](log))
                with self.assertRaisesRegex(ContractError, '^commission_original_quote_mismatch$'):
                    self.run_check(log, **kwargs)
                self.assertEqual(log.names(), ['check', 'read', 'quotes'])

    def test_original_quote_is_looked_up_by_the_request_pair_not_the_quote_pair(self):
        log = Log()
        request = body(commission_quote=dict(QUOTE, pair='ETH/USDT'))
        value = {'BTC/USDT': ACTUAL, 'ETH/USDT': dict(ACTUAL, rate='0.009')}
        self.assertIsNone(self.run_check(log, request=request, value=value))
        self.assertEqual(log.names(), ['check', 'read', 'quotes', 'retain', 'check'])

    def test_registered_daily_check_runs_only_for_live_rule_probe_daily_entries(self):
        live = {'run_id': 'run-1', 'mode': 'LIVE', 'execution_commission_read': {'policy': 'p'}}
        probe = {'account_policy': {'algorithm': A.RULE_PROBE}}
        cases = [
            (live, probe, body(client_order_id='qf-dp-1'), True),
            (live, probe, body(position_plan={'daily_diagnostic': {}}), True),
            (live, probe, body(client_order_id='qf-e-1'), False),
            (live, probe, body(client_order_id='x-qf-dp-1'), False),
            (live, {'account_policy': {'algorithm': 'OTHER'}}, body(client_order_id='qf-dp-1'), False),
            (live, {}, body(client_order_id='qf-dp-1'), False),
            (dict(live, mode='TEST'), probe, body(client_order_id='qf-dp-1'), False),
        ]
        for record, cfg, request, expected in cases:
            with self.subTest(mode=record['mode'], cfg=cfg, id=request['client_order_id'],
                              plan=request['position_plan']):
                log = Log()
                r = root(log, record, cfg=cfg)
                self.run_check(log, r, request=request)
                self.assertEqual(log.names()[0] == 'daily', expected)
                if expected:
                    self.assertEqual(log.events[0], ('daily', r.record, request, NOW))
                    self.assertEqual(log.names()[1:], ['check', 'read', 'quotes', 'retain', 'check'])

    def test_missing_position_plan_is_not_a_daily_entry(self):
        live = {'run_id': 'run-1', 'mode': 'LIVE', 'execution_commission_read': {'policy': 'p'}}
        request = {k: v for k, v in body().items() if k != 'position_plan'}
        log = Log()
        self.run_check(log, root(log, live, cfg={'account_policy': {'algorithm': A.RULE_PROBE}}), request=request)
        self.assertNotIn('daily', log.names())


class RecordScope(unittest.TestCase):
    def test_scope_is_the_encoded_environment_exchange_and_account(self):
        scope = {'environment': 'TEST', 'exchange': 'binance', 'account_id': 'a-1', 'extra': 'ignored'}
        self.assertEqual(root(Log())._record_scope({'account_gate_scope': scope}), '["TEST","binance","a-1"]')

    def test_missing_scope_is_none(self):
        self.assertIsNone(root(Log())._record_scope({}))
        self.assertIsNone(root(Log())._record_scope({'account_gate_scope': None}))

    def test_empty_scope_is_an_error_not_none(self):
        with self.assertRaises(KeyError):
            root(Log())._record_scope({'account_gate_scope': {}})

    def test_incomplete_scope_is_an_error(self):
        with self.assertRaises(KeyError):
            root(Log())._record_scope({'account_gate_scope': {'environment': 'TEST', 'exchange': 'binance'}})


if __name__ == '__main__':
    unittest.main()
