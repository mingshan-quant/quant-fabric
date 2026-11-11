"""Render two forward-only dryrun arms from the existing BTC leader template."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core/producer"))
import continuing_plan as C
from producer.freqai_research import digest

PAIRS = ["ETH/USDT:USDT", "SOL/USDT:USDT"]
PARAMETERS = dict(minimum_move=.005, holding_hours=1, lag=0, state_hours=24,
    stoploss="-0.035", preheat_hours=240, simulated_fee_per_side=.0005)
ARMS = (("fade", "QFPaperBtcFade", 16002), ("follow", "QFPaperBtcFollow", 16003))


def render(base, directory, start, end):
    """Base is the existing keyless R161 paper config, not a LIVE configuration."""
    start, end = (datetime.fromisoformat(t.replace("Z", "+00:00")) for t in (start, end))
    if start.tzinfo is None or end.tzinfo is None or not start < end or base.get("dry_run") is not True:
        raise ValueError("paper_rule_window_or_identity")
    start, end = start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()
    directory = Path(directory).resolve()
    row = dict(param_id="CSMLBTC", ema_fast=PARAMETERS["lag"], ema_slow=PARAMETERS["state_hours"],
        minimal_roi="0", stoploss=PARAMETERS["stoploss"])
    outputs = {}
    for direction, name, port in ARMS:
        folder = directory / direction
        cfg = dict(pairs=["BTC/USDT:USDT", *PAIRS], preheat_hours=PARAMETERS["preheat_hours"],
            leader_following=dict(minimum_move=PARAMETERS["minimum_move"],
                holding_hours=PARAMETERS["holding_hours"], direction=direction))
        source = C.research_strategy(row, name+"Mechanism", cfg)
        source += f'''

class {name}(QFThin{name}Mechanism):
    """Window restricts new entries; original fixed-horizon/stoploss exits remain."""
    def populate_entry_trend(self, dataframe, metadata):
        dataframe = super().populate_entry_trend(dataframe, metadata)
        closed_at = pd.to_datetime(dataframe["date"], utc=True) + pd.Timedelta(hours=1)
        inside = (closed_at >= pd.Timestamp({start!r})) & (closed_at < pd.Timestamp({end!r}))
        dataframe.loc[~inside, ["enter_long", "enter_short"]] = 0
        return dataframe

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
        return (self.config.get("dry_run") is True
                and pd.Timestamp({start!r}) <= pd.Timestamp(current_time) < pd.Timestamp({end!r}))
'''
        # Copy public execution settings and local API auth only, never exchange credentials.
        keep = ("dry_run_wallet", "stake_currency", "stake_amount", "max_open_trades", "tradable_balance_ratio",
            "trading_mode", "margin_mode", "entry_pricing", "exit_pricing", "order_types", "order_time_in_force",
            "unfilledtimeout", "internals", "api_server")
        config = {k:deepcopy(base[k]) for k in keep if k in base}
        config.update(dry_run=True, bot_name=name, strategy=name, strategy_path=str(folder),
            user_data_dir=str(folder/"user_data"), datadir=str(directory/"data/binance"),
            db_url="sqlite:///"+str(folder/"trades.dryrun.sqlite"), timeframe="1h",
            fee=PARAMETERS["simulated_fee_per_side"], initial_state="running", force_entry_enable=False,
            position_adjustment_enable=False, use_exit_signal=True, exit_profit_only=False,
            cancel_open_orders_on_exit=True, pairlists=[dict(method="StaticPairList")],
            exchange=dict(name=base["exchange"]["name"], key="", secret="", pair_whitelist=list(PAIRS),
                pair_blacklist=[], enable_ws=False))
        config.setdefault("api_server", {}).update(enabled=True, listen_port=port)
        outputs[direction] = dict(config=config, strategy_source=source, strategy_name=name,
            strategy_sha256=digest(source.encode()))
    prereg = dict(classification="FORWARD_PAPER_RULE_COMPARISON", scope="DRYRUN_NOT_LIVE_NOT_ECONOMIC_QUALIFICATION",
        parameters=deepcopy(PARAMETERS), source="existing continuing_plan.LEADER_FOLLOWING / CSMLBTC",
        engine="Freqtrade 2026.10", source_sha256={p:digest((Path(__file__).resolve().parents[1]/p).read_bytes()) for p in
            ("core/producer/continuing_plan.py", "producer/paper_rule_arms.py")},
        parameter_origin="Existing leader-following test coordinate chosen before this forward window; not selected on returns",
        data=dict(exchange=base["exchange"]["name"], trading_mode=base["trading_mode"], timeframe="1h",
            traded_pairs=PAIRS, informative_pairs=["BTC/USDT:USDT"], decision="Completed current hour, lag=0; 24h state tags only"),
        window=dict(entry_start_inclusive=start, entry_end_exclusive=end, late_start="No backfill or window extension",
            exit="After end no new entry; keep original 1h hold/3.5% stoploss managing existing positions"),
        budget={k:deepcopy(base[k]) for k in ("dry_run_wallet", "stake_currency", "stake_amount", "max_open_trades", "tradable_balance_ratio")},
        comparison="Follow vs fade on identical 1h public data/budget/fees/window. FreqAI is a separate 1m forecast arm: compare only aligned coin/decision times and 60m horizon, never sum single-coin returns.",
        evaluation="Fixed 6h/24h/72h interim/final observations; retain zero/negative/failed/missing rounds. Native closed paper trades/order IDs/fees/funding and drawdown; no post-result parameter/window tuning.",
        cost=dict(simulated_fee_per_side=PARAMETERS["simulated_fee_per_side"], simulated_funding="Native public funding observation when available; no configured zero substitute",
            actual_bilateral_fees_and_funding="UNKNOWN", promotion="NOT_GRANTED"),
        exit_decision="At 72h entry window end retire arms without simulated advantage; actual-cost advantage UNKNOWN until complete evidence. No sample-count qualification inferred.",
        arms={d:dict(strategy=v["strategy_name"], strategy_sha256=v["strategy_sha256"], config_sha256=digest(v["config"])) for d,v in outputs.items()})
    execution = {d:{k:v for k,v in arm["config"].items() if k not in
        ("strategy_path", "user_data_dir", "datadir", "db_url", "api_server")} for d,arm in outputs.items()}
    prereg["execution_sha256"] = {d:digest(cfg) for d,cfg in execution.items()}
    # Paths/API authentication are transport details, not a fresh research attempt.
    identity = {k:prereg[k] for k in ("parameters", "engine", "source_sha256", "data", "window", "budget", "execution_sha256")}
    prereg["experiment_id"] = "PAPER_BTC_FOLLOW_FADE_"+digest(identity)[:16]
    return outputs, prereg


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True); p.add_argument("--output", required=True)
    p.add_argument("--start", required=True); p.add_argument("--end", required=True)
    args = p.parse_args()
    base = json.loads(Path(args.base).read_bytes())
    outputs, prereg = render(base, args.output, args.start, args.end)
    prereg["registered_at"] = datetime.now(timezone.utc).isoformat()
    root = Path(args.output); root.mkdir(parents=True, exist_ok=False)
    for direction, value in outputs.items():
        folder = root/direction; (folder/"user_data").mkdir(parents=True)
        (folder/(value["strategy_name"]+".py")).write_text(value["strategy_source"])
        path=folder/"config.json"; path.write_text(json.dumps(value["config"], indent=2)+"\n"); path.chmod(0o600)
    (root/"PREREGISTER.json").write_text(json.dumps(prereg, indent=2)+"\n")
    print(json.dumps(dict(experiment_id=prereg["experiment_id"], output=str(root), status="RENDERED_NOT_STARTED")))


if __name__ == "__main__":
    main()
