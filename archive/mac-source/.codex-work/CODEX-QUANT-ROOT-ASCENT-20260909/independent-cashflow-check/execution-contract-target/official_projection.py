"""Execute only official export field expressions against synthetic local values.

This is not the native engine or a replacement for it. It prevents independently
invented fixture units/defaults while excluding all performance calculations.
"""
import ast
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

OFFICIAL = Path(__file__).resolve().parent / 'snapshot/independent-cashflow-check/official'
TREE = ast.parse((OFFICIAL / 'optimize_reports.py').read_text())


def eval_node(node, values):
    return eval(compile(ast.Expression(node), '<pinned-official-expression>', 'eval'),
                {'__builtins__': {'int': int, 'float': float, 'min': min, 'len': len}}, values)


def dictionary(function, required_key):
    func = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == function)
    return next(n for n in ast.walk(func) if isinstance(n, ast.Dict) and
                any(isinstance(k, ast.Constant) and k.value == required_key for k in n.keys))


def native_projection(params, strategy, start, end, run):
    config = {k: params[k] for k in ('stake_amount', 'max_open_trades', 'timeframe', 'timerange')}
    config.update(trading_mode='futures', stake_currency='USDT')
    content = {'config': config, 'backtest_start_time': run, 'backtest_end_time': run + 5,
               'run_id': 'a' * 64}
    values = dict(config=config, content=content, strategy=strategy, pairlist=params['pairs'][:],
        min_date=datetime.fromtimestamp(start / 1000, timezone.utc),
        max_date=datetime.fromtimestamp(end / 1000, timezone.utc), start_balance=1000,
        TradingMode=SimpleNamespace(SPOT='spot'))
    function = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'generate_strategy_stats')
    maximum = next(n for n in ast.walk(function) if isinstance(n, ast.Assign) and
                   any(isinstance(t, ast.Name) and t.id == 'max_open_trades' for t in n.targets))
    values['max_open_trades'] = eval_node(maximum.value, values)
    wanted = {'strategy_name', 'pairlist', 'timeframe', 'timeframe_detail', 'timerange',
        'stake_amount', 'stake_currency', 'trading_mode', 'starting_balance', 'dry_run_wallet',
        'max_open_trades', 'max_open_trades_setting', 'backtest_start_ts', 'backtest_end_ts',
        'backtest_run_start_ts', 'backtest_run_end_ts'}
    node = dictionary('generate_strategy_stats', 'backtest_run_start_ts')
    native = {k.value: eval_node(v, values) for k, v in zip(node.keys, node.values)
              if isinstance(k, ast.Constant) and k.value in wanted}
    assert set(native) == wanted
    meta_node = dictionary('generate_backtest_stats', 'run_id')
    metadata = {k.value: eval_node(v, values) for k, v in zip(meta_node.keys, meta_node.values)}
    columns_tree = ast.parse((OFFICIAL / 'bt_fileutils.py').read_text())
    columns = next(n.value for n in columns_tree.body if isinstance(n, ast.Assign) and
                   any(isinstance(t, ast.Name) and t.id == 'BT_DATA_COLUMNS' for t in n.targets))
    assert 'strategy' not in ast.literal_eval(columns) and 'timeframe' not in ast.literal_eval(columns)
    return native, {strategy: metadata}
