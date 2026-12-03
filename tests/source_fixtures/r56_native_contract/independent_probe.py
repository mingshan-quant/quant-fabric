"""Offline probes of exact upstream/main method bodies; no runtime/network/order I/O.

Run with --main-root, --freqtrade-root and optional --output paths
These are differential counterexamples, not a full Freqtrade or production test.
Dependencies and trade/exchange boundaries are explicit synthetic fixtures.
"""
from __future__ import annotations

import ast
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from enum import Enum
import hashlib
import json
import logging
from math import isnan, isinf
from pathlib import Path
from types import SimpleNamespace, ModuleType
import sys

import pandas as pd

if not __debug__:
    raise RuntimeError('independent_test_runner_requires_python_without_optimization')

PARSER = argparse.ArgumentParser(description=__doc__)
PARSER.add_argument('--main-root', type=Path, required=True, help='quant-fabric frozen source root')
PARSER.add_argument('--freqtrade-root', type=Path, required=True, help='upstream Freqtrade source root')
PARSER.add_argument('--output', type=Path, default=Path('external_native_contract_probe_result.json'))
ARGS = PARSER.parse_args()
MAIN_ROOT = ARGS.main_root.resolve()
FREQTRADE_ROOT = ARGS.freqtrade_root.resolve()
PINS = {
    FREQTRADE_ROOT / 'freqtrade/freqtradebot.py': '1087e90854d4b3233e05f23c9b80098538626b57',
    FREQTRADE_ROOT / 'freqtrade/strategy/interface.py': '2df5679398681559754b74559aae5154630f1149',
    FREQTRADE_ROOT / 'freqtrade/data/dataprovider.py': '1d587db79665f37390b56741effc481afb8bdf83',
    MAIN_ROOT / 'executor/freqtrade_bootstrap.py': '80010c7b8bc36fc6a8615127daef5727a8f3322e',
}
for path, expected in PINS.items():
    raw = path.read_bytes()
    actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    assert actual == expected, (path, actual)


class ExitType(Enum):
    NONE = 'none'
    ROI = 'roi'
    STOP_LOSS = 'stop_loss'
    TRAILING_STOP_LOSS = 'trailing_stop_loss'
    LIQUIDATION = 'liquidation'
    EXIT_SIGNAL = 'exit_signal'
    CUSTOM_EXIT = 'custom_exit'
    EMERGENCY_EXIT = 'emergency_exit'


class ExitCheckTuple:
    def __init__(self, exit_type, exit_reason=''):
        self.exit_type = exit_type
        self.exit_reason = exit_reason or exit_type.value
        self.exit_flag = exit_type is not ExitType.NONE


class CandleType(Enum):
    SPOT = 'spot'
    FUTURES = 'futures'


class RunMode(Enum):
    DRY_RUN = 'dry_run'
    LIVE = 'live'
    OTHER = 'other'


class ProbeReachedOrder(Exception):
    pass


class InsufficientFundsError(Exception):
    pass


class StrategyResultValidator:
    """Analysis data-shape verification lies outside this route/caching probe."""
    def __init__(self, frame, **kw):
        pass

    def assert_df(self, frame):
        pass


def strategy_safe_wrapper(fn, **kw):
    # Fixtures do not raise in callbacks; safety wrapper itself is not under test.
    return fn


def remove_entry_exit_signals(frame):
    frame = frame.copy()
    for key in ('enter_long', 'exit_long', 'enter_short', 'exit_short'):
        frame[key] = 0
    return frame


GLOBALS = dict(datetime=datetime, timedelta=timedelta, UTC=timezone.utc,
               ExitType=ExitType, ExitCheckTuple=ExitCheckTuple, isnan=isnan, isinf=isinf,
               strategy_safe_wrapper=strategy_safe_wrapper, CUSTOM_TAG_MAX_LENGTH=64,
               logger=logging.getLogger('r56_contract_probe'), CandleType=CandleType,
               RunMode=RunMode, DataFrame=pd.DataFrame, MAX_DATAFRAME_CANDLES=1000,
               InsufficientFundsError=InsufficientFundsError,
               TradingMode=SimpleNamespace(FUTURES='futures'),
               MarginMode=SimpleNamespace(CROSS='cross'),
               constants=SimpleNamespace(NON_OPEN_EXCHANGE_STATES=['closed', 'canceled']),
               update_liquidation_prices=lambda *args, **kwargs: None,
               StrategyResultValidator=StrategyResultValidator,
               remove_entry_exit_signals=remove_entry_exit_signals)


def native_class(path, name, methods):
    tree = ast.parse(path.read_text())
    original = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    selected = [n for n in original.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    assert {n.name for n in selected} == set(methods)
    cls = ast.ClassDef(name=name, bases=[], keywords=[], body=selected, decorator_list=[])
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), cls], type_ignores=[])
    namespace = dict(GLOBALS)
    exec(compile(ast.fix_missing_locations(module), str(path), 'exec'), namespace)
    return namespace[name]


IStrategy = native_class(FREQTRADE_ROOT / 'freqtrade/strategy/interface.py', 'IStrategy',
                        ['should_exit', 'min_roi_reached_entry', 'min_roi_reached',
                         'ft_check_timed_out', '_analyze_ticker_internal'])
FreqtradeBot = native_class(FREQTRADE_ROOT / 'freqtrade/freqtradebot.py', 'FreqtradeBot',
                           ['execute_trade_exit', '_update_trade_after_fill'])
DataProvider = native_class(FREQTRADE_ROOT / 'freqtrade/data/dataprovider.py', 'DataProvider',
                           ['_set_cached_df', 'get_analyzed_dataframe', 'runmode', 'current_whitelist'])


def strategy(roi):
    instance = IStrategy()
    instance.minimal_roi = {0: roi}
    instance.use_custom_roi = False
    instance.ignore_roi_if_entry_signal = False
    instance.use_exit_signal = True
    instance.exit_profit_only = False
    instance.exit_profit_offset = 0
    instance.custom_exit = lambda **kw: None
    instance.ft_stoploss_reached = lambda **kw: ExitCheckTuple(ExitType.NONE)
    return instance


NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
trade = SimpleNamespace(pair='BTC/USDT:USDT', open_date_utc=NOW - timedelta(hours=1),
                        enter_tag='birth-tag-unchanged', trade_direction='long', is_short=False,
                        calc_profit_ratio=lambda rate: 0.02,
                        adjust_min_max_rates=lambda *args: None)
checks = []


def check(name, assertion, observed):
    assert assertion, (name, observed)
    checks.append(dict(name=name, result='PASS', observed=observed))


# 1. Forwarding only custom_exit cannot preserve the owner's native ROI branch.
old, new = strategy(0.01), strategy(0.50)
new.custom_exit = old.custom_exit
old_reasons = [x.exit_reason for x in old.should_exit(trade, 102, NOW, enter=False, exit_=False)]
new_reasons = [x.exit_reason for x in new.should_exit(trade, 102, NOW, enter=False, exit_=False)]
check('custom_exit_only_loses_original_roi', old_reasons == ['roi'] and new_reasons == [],
      dict(owner=old_reasons, current_with_old_custom_exit=new_reasons))

# 2. A custom_roi callback cannot raise the fixed minimal_roi; native uses min.
new.minimal_roi = {0: 0.01}
new.use_custom_roi = True
new.custom_roi = lambda **kw: 0.50
custom_reasons = [x.exit_reason for x in new.should_exit(trade, 102, NOW, enter=False, exit_=False)]
check('custom_roi_does_not_override_lower_static_roi', custom_reasons == ['roi'],
      dict(static_roi=0.01, custom_roi=0.50, reasons=custom_reasons))


def order_boundary(owner):
    bot = FreqtradeBot()
    calls = []

    def create(**kwargs):
        calls.append(dict(kind='CREATE_BOUNDARY', **kwargs))
        raise ProbeReachedOrder()

    def confirm(**kwargs):
        calls.append(dict(kind='CONFIRM', owner=owner, **{k: kwargs[k] for k in ('order_type', 'rate', 'time_in_force')}))
        return True

    s = SimpleNamespace(order_types={'exit': 'limit', 'stoploss': 'market'},
                        order_time_in_force={'exit': 'GTC' if owner == 'old' else 'IOC'},
                        custom_exit_price=lambda **kw: 101.5 if owner == 'old' else 103,
                        confirm_trade_exit=confirm)
    bot.strategy = s
    bot.exchange = SimpleNamespace(get_funding_fees=lambda **kw: 0, create_order=create)
    bot.get_valid_price = lambda custom, proposed: custom
    bot.cancel_stoploss_on_exchange = lambda trade, **kw: trade
    bot._safe_exit_amount = lambda trade, pair, amount: amount
    bot.trading_mode = 'futures'
    t = SimpleNamespace(pair='BTC/USDT:USDT', amount=1, is_short=False,
                        date_last_filled_utc=NOW, set_funding_fees=lambda fees: None,
                        calc_profit_ratio=lambda rate: 0.02, leverage=2,
                        has_open_orders=False, exit_side='sell')
    try:
        bot.execute_trade_exit(t, 102, ExitCheckTuple(ExitType.ROI))
    except ProbeReachedOrder:
        pass
    return calls


# 3. Even after a correct exit decision, the current strategy controls final order.
old_wire, new_wire = order_boundary('old'), order_boundary('new')
check('exit_execution_requires_owner_context_through_order_boundary',
      old_wire[-1]['time_in_force'] == 'GTC' and new_wire[-1]['time_in_force'] == 'IOC'
      and old_wire[-1]['rate'] == 101.5 and new_wire[-1]['rate'] == 103,
      dict(old=old_wire, wrong_current=new_wire))

# 4. Native timeout is also owner config; a custom_exit hook does not cover it.
old.config, new.config = ({'unfilledtimeout': {'exit': x, 'unit': 'minutes'}} for x in (60, 1))
for s in (old, new):
    s.check_exit_timeout = lambda **kw: False
    s.check_entry_timeout = lambda **kw: False
timeout_trade = SimpleNamespace(pair=trade.pair, entry_side='buy', exit_side='sell')
timeout_order = SimpleNamespace(ft_order_side='sell', status='open', order_date_utc=NOW - timedelta(minutes=2))
timeouts = [s.ft_check_timed_out(timeout_trade, timeout_order, NOW) for s in (old, new)]
check('exit_timeout_uses_owner_config', timeouts == [False, True], dict(old=timeouts[0], wrong_current=timeouts[1]))


def fill_callback(owner, stoploss):
    bot = FreqtradeBot()
    trace = []
    bot.strategy = SimpleNamespace(stoploss=stoploss, use_custom_stoploss=False,
                                   order_filled=lambda **kw: trace.append(('filled', owner)))
    bot.exchange = SimpleNamespace()
    bot.wallets = SimpleNamespace(update=lambda: None)
    bot.config = {'stake_currency': 'USDT', 'dry_run': True}
    bot.margin_mode = 'isolated'
    t = SimpleNamespace(pair=trade.pair, entry_side='buy', amount=1, is_open=True, open_rate=100,
                        adjust_stop_loss=lambda rate, loss, **kw: trace.append(('stoploss', loss)))
    o = SimpleNamespace(status='closed', ft_order_side='buy')
    bot._update_trade_after_fill(t, o, send_msg=False)
    return trace


old_fill, new_fill = fill_callback('old', -0.03), fill_callback('new', -0.20)
check('fill_reconciliation_requires_owner_callback_and_stoploss',
      old_fill == [('filled', 'old'), ('stoploss', -0.03)]
      and new_fill == [('filled', 'new'), ('stoploss', -0.20)],
      dict(old=old_fill, wrong_current=new_fill))


def provider():
    dp = DataProvider()
    dp._config = dict(candle_type_def=CandleType.FUTURES, runmode=RunMode.LIVE)
    dp._DataProvider__cached_pairs = {}
    dp._DataProvider__slice_index = {}
    dp._emit_df = lambda *args: None
    return dp


# 5. Raw candles may be shared; analyzed frames cannot be keyed only by pair/timeframe.
dp = provider()
dp._set_cached_df(trade.pair, '1h', {'owner': 'old', 'exit_long': 1}, CandleType.FUTURES)
dp._set_cached_df(trade.pair, '1h', {'owner': 'new', 'exit_long': 0}, CandleType.FUTURES)
readback = dp.get_analyzed_dataframe(trade.pair, '1h')[0]
check('shared_native_analysis_cache_overwrites_owner_frame', readback['owner'] == 'new', readback)
old_dp, new_dp = provider(), provider()
for current_dp, owner in ((old_dp, 'old'), (new_dp, 'new')):
    current_dp._set_cached_df(trade.pair, '1h', {'owner': owner}, CandleType.FUTURES)
isolated = [x.get_analyzed_dataframe(trade.pair, '1h')[0]['owner'] for x in (old_dp, new_dp)]
check('separate_native_data_providers_share_no_analysis_cache', isolated == ['old', 'new'], isolated)
old_dp._pairlists = SimpleNamespace(whitelist=['BTC/USDT:USDT', 'ETH/USDT:USDT'])
new_dp._pairlists = SimpleNamespace(whitelist=['SOL/USDT:USDT'])
universes = dict(old=old_dp.current_whitelist(), new=new_dp.current_whitelist())
check('owner_pairlist_view_preserves_unheld_cross_section_members',
      universes['old'] == ['BTC/USDT:USDT', 'ETH/USDT:USDT']
      and universes['new'] == ['SOL/USDT:USDT'], universes)

# 6. Model updates do not require restart; same-candle reanalysis must be explicit.
s = strategy(0.01)
s.process_only_new_candles = True
s.disable_dataframe_checks = False
s.timeframe = '1h'
s.config = {'candle_type_def': CandleType.FUTURES}
s._IStrategy__last_candle_seen_per_pair = {}
s.dp = provider()
s.model_revision = 'A'
calls = []

def analyze(frame, metadata):
    calls.append(s.model_revision)
    result = frame.copy()
    result['model_revision'] = s.model_revision
    result['enter_long'] = 1
    return result

s.analyze_ticker = analyze
frame = pd.DataFrame([dict(date=pd.Timestamp(NOW), open=100, high=101, low=99, close=100, volume=1)])
s._analyze_ticker_internal(frame.copy(), {'pair': trade.pair})
s.model_revision = 'B'
s._analyze_ticker_internal(frame.copy(), {'pair': trade.pair})
cached_before = s.dp.get_analyzed_dataframe(trade.pair, '1h')[0].iloc[-1]['model_revision']
s.process_only_new_candles = False
try:
    s._analyze_ticker_internal(frame.copy(), {'pair': trade.pair})
finally:
    s.process_only_new_candles = True
cached_after = s.dp.get_analyzed_dataframe(trade.pair, '1h')[0].iloc[-1]['model_revision']
check('same_candle_model_update_needs_one_explicit_reanalysis',
      calls == ['A', 'B'] and cached_before == 'A' and cached_after == 'B',
      dict(analyze_calls=calls, before_explicit_refresh=cached_before, after_explicit_refresh=cached_after))


def main_commission_reader():
    """Run main's exact closure; external auth/cost readers are stubbed explicitly."""
    path = MAIN_ROOT / 'executor/freqtrade_bootstrap.py'
    node = next(n for n in ast.parse(path.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == 'install_current_commission_reader')
    namespace = dict(datetime=datetime, timedelta=timedelta, timezone=timezone)
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(path), 'exec'), namespace)
    return namespace['install_current_commission_reader']


# 7. Existing consumer intentionally freezes model dictionaries at hook install.
executor = ModuleType('executor')
client = ModuleType('executor.account_native_client')
fees = ModuleType('executor.current_commission')
exchange = ModuleType('freqtrade.exchange')
freqtrade = ModuleType('freqtrade')
client.need = lambda ok, why: None if ok else (_ for _ in ()).throw(ValueError(why))
client.encoded = lambda value: json.dumps(value, sort_keys=True)
client.check_entry_control = lambda *args, **kw: None
client.read_fixed = lambda *args: {'commission_quotes': {trade.pair: dict(observed_at='2026-12-03T12:00:00Z', valid_until='2026-12-03T12:01:00Z', source_sha256='a'*64, fee_rate='0.0004')}}
fees.REGISTERED_RULE_FEES = 'registered'
fees.read_policy = lambda value: {'mode': 'frozen_model', 'model_valid_until': {trade.pair: '2026-12-04T00:00:00Z'}}
fees.check_quote = lambda *args, **kw: None
exchange.timeframe_to_seconds = lambda timeframe: 3600
executor.account_native_client = client
injected = {'executor': executor, 'executor.account_native_client': client,
            'executor.current_commission': fees, 'freqtrade': freqtrade, 'freqtrade.exchange': exchange}
saved = {key: sys.modules.get(key) for key in injected}
sys.modules.update(injected)
try:
    raw_calls = []

    def populate(frame, metadata):
        raw_calls.append('CALLED')
        result = frame.copy()
        result['enter_long'] = 1
        result['enter_short'] = 0
        return result

    s = SimpleNamespace(model_exports={trade.pair: {'checkpoint': 'A'}},
                        model_valid_until={trade.pair: '2026-12-04T00:00:00Z'},
                        commission_observations={trade.pair: {'60': {'long': {}, 'short': {}}}},
                        timeframe='1h', populate_entry_trend=populate)
    guard = SimpleNamespace(binding={'execution_commission_read': {}, 'pairs': [trade.pair]},
                            control_owner=0, control='synthetic-no-file-read')
    installed = main_commission_reader()(s, guard, clock=lambda: NOW)
    s.model_exports = {trade.pair: {'checkpoint': 'B'}}
    rejected = s.populate_entry_trend(frame.copy(), {'pair': trade.pair})
    check('main_commission_reader_rejects_in_place_model_mutation',
          installed and raw_calls == [] and int(rejected.iloc[-1]['enter_long']) == 0
          and rejected.iloc[-1]['qf_commission_quote_status'] == 'ValueError',
          dict(strategy_callback_called=bool(raw_calls), entry=int(rejected.iloc[-1]['enter_long']),
               status=rejected.iloc[-1]['qf_commission_quote_status']))
finally:
    for key, previous in saved.items():
        if previous is None:
            sys.modules.pop(key, None)
        else:
            sys.modules[key] = previous

report = dict(scope='OFFLINE_EXACT_METHOD_DIFFERENTIAL_PROBES_NOT_PRODUCTION',
              private_main='b603b7bd79ad27c782199856fa50341de6b62607',
              upstream_commit='5defb92b6064de80c19c197f7d7668015118f4ba',
              source_blobs={('quant-fabric/' + str(p.relative_to(MAIN_ROOT)) if p.is_relative_to(MAIN_ROOT) else str(p.relative_to(FREQTRADE_ROOT))): h for p, h in PINS.items()},
              passed=len(checks), failed=0, checks=checks,
              limitations=['Trade, exchange, clocks, auth/commission readers are synthetic fixtures.',
                           'Only selected unmodified upstream/main method bodies are executed.',
                           'No exchange order is sent; sentinel stops at a synthetic create_order boundary.',
                           'No production runtime, lease, native database, funds, credentials or installation was exercised.'])
report['test_script_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
out = ARGS.output.resolve()
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(passed=len(checks), failed=0, result=str(out)), ensure_ascii=False))
