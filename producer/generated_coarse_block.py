"""Share one native SDK load for comparable unsigned generated return trials."""

from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re

from producer.backtest_observation import _terminal_open_only
from producer.historical_return_strategy import cost_breakdown
from producer import research_funding_clock as funding_clock


def _configured_member(request):
    """Read a native prepared invocation, retaining every economic difference."""
    argv = request["argv"]
    binding = request["binding"]
    trial = binding["experiment_id"]
    if (argv[:3] != ["-m", "freqtrade", "backtesting"]
            or argv.count("--config") != 1
            or not re.fullmatch(r"rg1_[0-9a-f]{64}", trial)):
        raise ValueError("coarse_native_request")
    config_path = Path(argv[argv.index("--config") + 1])
    if (not config_path.is_absolute() or config_path.resolve() != config_path
            or not config_path.is_file() or config_path.stat().st_size > 65536):
        raise ValueError("coarse_config_path")
    raw = config_path.read_bytes()
    if sha256(raw).hexdigest() != binding["execution_config_sha256"]:
        raise ValueError("coarse_config_pin")
    config = json.loads(raw)
    exchange = config["exchange"]
    if (config["dry_run"] is not True or config["strategy"] != "QFHistoricalReturn"
            or config["trading_mode"] != "futures" or config["margin_mode"] != "isolated"
            or config["timeframe"] != "1h" or len(exchange["pair_whitelist"]) != 1
            or config["max_open_trades"] != 1 or any(exchange.get(k) for k in ("key", "secret", "password"))):
        raise ValueError("coarse_supported_recipe")
    settings = config["qf_return_history"]
    if (set(settings) != {"lookback_hours", "hold_hours", "threshold", "end"}
            or any(type(settings[k]) is not int or settings[k] < 1 for k in ("lookback_hours", "hold_hours"))
            or type(settings["threshold"]) not in (int, float) or not math.isfinite(settings["threshold"])):
        raise ValueError("coarse_member_coordinates")
    common = deepcopy(config)
    for key in ("db_url", "user_data_dir"):
        common.pop(key)
    for key in ("hold_hours", "threshold"):
        common["qf_return_history"].pop(key)
    for path_flag in ("--config", "--userdir", "--backtest-directory"):
        if argv.count(path_flag) != 1:
            raise ValueError("coarse_native_request")
    flags = zip(argv[3::2], argv[4::2], strict=True)
    common_args = [(k, v) for k, v in flags if k not in ("--config", "--userdir", "--backtest-directory")]
    common_binding = {k: binding[k] for k in ("data_sha256", "strategy_sha256",
        "research_funding_clock", "generated_return_costs", "backtest_valuation_grid")}
    return trial, settings, (common, common_args, common_binding, request["engine"])


def run(requests, *, minimum_trades, has_result, emit):
    """Evaluate one compatible block in an existing isolated native worker.

    The caller owns the frozen-data cache and the durable member destinations.
    Check every member before SDK startup. Keep successful member results as
    soon as they finish, so a later failure cannot replace them with guesses.
    """
    import freqtrade
    from freqtrade.commands import Arguments
    from freqtrade.commands.optimize_commands import setup_optimize_configuration
    from freqtrade.data import history
    from freqtrade.data.converter import trim_dataframes
    from freqtrade.enums import RunMode
    from freqtrade.optimize.backtesting import Backtesting

    if (freqtrade.__version__ != "2026.10" or os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"
            or sorted(p.name for p in Path("/sys/class/net").iterdir()) != ["lo"]):
        raise ValueError("coarse_official_keyless_sdk_required")
    if not requests or type(minimum_trades) is not int or minimum_trades < 1:
        raise ValueError("coarse_block_contract")
    members = [_configured_member(req) for req in requests]
    ids = {item[0] for item in members}
    if len(ids) != len(members) or any(item[2] != members[0][2] for item in members):
        raise ValueError("coarse_mixed_or_duplicate_block")
    todo = [(trial, settings) for trial, settings, _ in members if not has_result(trial)]
    if not todo:
        return

    first = requests[0]
    binding = first["binding"]
    raw_funding = binding["research_funding_clock"]["contract"]
    state = funding_clock.install(raw_funding)
    try:
        args = Arguments(first["argv"][2:]).get_parsed_arg()
        engine = Backtesting(setup_optimize_configuration(args, RunMode.BACKTEST))
        data, timerange = engine.load_bt_data()
        strategy, = engine.strategylist
        engine._set_strategy(strategy)
        processed = strategy.advise_all_indicators(data)
        start, end = history.get_timerange(trim_dataframes(processed, timerange, engine.required_startup))
        _terminal_open_only(processed, start, end, binding)
        for trial, settings in todo:
            strategy.hold_hours = settings["hold_hours"]
            strategy.threshold = settings["threshold"]
            isolated = {pair: frame.copy(deep=True) for pair, frame in processed.items()}
            original = engine.backtest(isolated, start_date=start, end_date=end)
            rows = original["results"].to_dict("records")
            trades = []
            for row in rows:
                trade = {k: row[k] for k in ("pair", "amount", "open_rate", "close_rate",
                    "profit_abs", "funding_fees", "fee_open", "fee_close", "exit_reason",
                    "is_open", "is_short", "leverage", "orders")}
                for label in ("open", "close"):
                    trade[label + "_timestamp"] = int(row[label + "_date"].timestamp() * 1000)
                trades.append(trade)
            net = sum((Decimal(str(t["profit_abs"])) for t in trades), Decimal(0))
            costs = cost_breakdown(trades, net, binding["generated_return_costs"], settings)
            verdict = "INSUFFICIENT" if len(trades) < minimum_trades else "ADVANCE" if net > 0 else "REJECT"
            emit(trial, dict(state=verdict, candidate=trial, settings=settings,
                trades=trades, costs=costs, engine=freqtrade.__version__, ranking_eligible=False))
    finally:
        state["restore"]()
