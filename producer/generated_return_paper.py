"""Freeze one generated rule for the existing official keyless Freqtrade CLI.

This produces runnable paper inputs, never a signed Hub package.
Historical and forward fills differ; simulated costs do not grant qualification.
"""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

import supply_core as core
from producer import freqai_historical_run as history
from producer import historical_return_strategy as original
from producer import runtime_context_v1 as runtime


def _raw(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _time(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("generated_return_forward_utc")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    if parsed.minute or parsed.second or parsed.microsecond:
        raise ValueError("generated_return_forward_hour_boundary")
    return parsed


def _save(path, raw):
    try:
        core.exclusive(path, raw)
    except ValueError as exc:
        if str(exc).startswith("exclusive_output_conflict:"):
            raise ValueError("generated_return_forward_existing_changed") from exc
        raise


def _publish_freeze(path, frozen, start, now):
    if not path.exists():
        if now.tzinfo is None or now > start:
            raise ValueError("generated_return_forward_preregister_before_start")
        created = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            _save(path, _raw(dict(frozen, frozen_at=created)))
        except ValueError as exc:
            if str(exc) != "generated_return_forward_existing_changed":
                raise
            # Another publisher may have won with an earlier freeze timestamp.
    raw = path.read_bytes()
    prior = json.loads(raw)
    created = prior.pop("frozen_at")
    stamp = datetime.fromisoformat(created.replace("Z", "+00:00"))
    if (prior != frozen or stamp.tzinfo is None or stamp > start
            or raw != _raw(dict(frozen, frozen_at=created))):
        raise ValueError("generated_return_forward_existing_changed")
    core.sync_file(path, raw)
    return raw


def prepare(plan_path, trial_id, forward_start, observation_end, output_root, *, now=None):
    """Read exact parent pins; a new forward window is explicit and independent."""
    now = now or datetime.now(timezone.utc)
    start, end = _time(forward_start), _time(observation_end)
    plan_path = Path(plan_path).resolve(strict=True)
    plan_raw = plan_path.read_bytes()
    plan = json.loads(plan_raw)
    settings, costs = history._generated_return(plan, trial_id)
    identity = plan["recipe_identity"]
    if (identity["strategy"] != "QFHistoricalReturn" or identity["capital"] != 2500
            or end <= start + timedelta(hours=settings["hold_hours"])):
        raise ValueError("generated_return_forward_scope")
    mechanism_raw = Path(original.__file__).read_bytes()
    if plan["source_files"]["producer/historical_return_strategy.py"] != {
            "bytes": len(mechanism_raw), "sha256": _hash(mechanism_raw)}:
        raise ValueError("generated_return_forward_parent_source_changed")
    candidate_path = history.pinned(plan["generated_candidate"], limit=500_000)
    candidate_raw = candidate_path.read_bytes()
    adapter_path = Path(__file__).with_name("frozen_return_paper_strategy.py")
    adapter_raw = adapter_path.read_bytes()
    imported = b"from producer.historical_return_strategy import QFHistoricalReturn\n"
    if adapter_raw.count(imported) != 1:
        raise ValueError("generated_return_forward_adapter_import")
    # Bundle the pinned base, so an unrelated later installation cannot alter
    # an already running forward rule or add a runtime producer dependency.
    source = mechanism_raw + b"\n" + adapter_raw.replace(imported, b"")
    config = runtime.execution_config(plan["base_config"])
    if config["dry_run"] is not True or config["trading_mode"] != "futures" or config["margin_mode"] != "isolated":
        raise ValueError("generated_return_forward_keyless_futures")
    config.update(timeframe="1h", dry_run_wallet=identity["capital"], available_capital=identity["capital"],
                  stake_amount=identity["stake_amount"], fee=identity["fee_per_side"], max_open_trades=1,
                  minimal_roi={}, stoploss=-.99, trailing_stop=False, position_adjustment_enable=False,
                  startup_candle_count=settings["lookback_hours"] + 2, process_only_new_candles=True,
                  use_exit_signal=True, exit_profit_only=False, ignore_roi_if_entry_signal=False,
                  force_entry_enable=False,
                  order_types=dict(entry="limit", exit="limit", stoploss="limit", stoploss_on_exchange=False),
                  order_time_in_force=dict(entry="GTC", exit="GTC"))
    config["exchange"] = dict(name="binance", pair_whitelist=[identity["pair"]],
                              pair_blacklist=[], skip_pair_validation=False, enable_ws=False)
    settings.pop("end")
    frozen = dict(schema="generated_return_forward/v1", parent_trial_id=trial_id,
                  candidate_id=json.loads(candidate_raw)["candidate_id"],
                  parent_plan=dict(path=str(plan_path), bytes=len(plan_raw), sha256=_hash(plan_raw)),
                  parent_candidate=plan["generated_candidate"], pair=identity["pair"],
                  settings=settings, forward_start=forward_start, observation_end=observation_end,
                  mechanism_sha256=_hash(mechanism_raw), adapter_sha256=_hash(adapter_raw),
                  strategy_sha256=_hash(source), execution=config,
                  costs=dict(costs, configured_fee_per_side=identity["fee_per_side"],
                             historical_fill="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST",
                             forward_fill="FREQTRADE_DRY_RUN_SIMULATED_ORDER_BOOK",
                             actual_fills_fees_funding="UNKNOWN"),
                  pending_entry_policy="CANCEL_AT_COMPLETE_HOLD_CUTOFF_ON_NEXT_SDK_CHECK",
                  late_fill_policy="RETAIN_ACTUAL_FILL_AND_NATURAL_EXIT_OUTSIDE_COMPLETE_WINDOW",
                  economic_qualification="NOT_GRANTED", counts_as_new_hypothesis=False)
    # Provenance paths must not create a second book for the same trial/window.
    run = "return1h-" + _hash(_raw({k: frozen[k] for k in (
        "parent_trial_id", "pair", "settings", "forward_start", "observation_end", "strategy_sha256", "execution")}))
    folder = Path(output_root).resolve() / run
    freeze_path = folder / "strategies/FORWARD.json"
    freeze_raw = _publish_freeze(freeze_path, frozen, start, now)
    config = dict(config, strategy="QFFrozenReturnPaper", strategy_path=str(folder / "strategies"),
                  user_data_dir=str(folder / "user_data"), datadir=str(folder / "user_data/data"),
                  db_url="sqlite:///" + str(folder / "trades.dryrun.sqlite"),
                  qf_return_paper=dict(freeze_sha256=_hash(freeze_raw)), initial_state="running",
                  force_entry_enable=False, internals=dict(process_throttle_secs=5))
    (folder / "strategies").mkdir(parents=True, exist_ok=True)
    (folder / "user_data").mkdir(exist_ok=True)
    # The runnable configuration is published last; earlier complete originals
    # are immutable and can be resumed without replacing an existing book.
    for path, raw in ((folder / "strategies/strategy.py", source),
                      (folder / "SOURCE_PLAN.json", plan_raw), (folder / "CANDIDATE.json", candidate_raw),
                      (folder / "config.json", _raw(config))):
        _save(path, raw)
    return dict(config_path=str(folder / "config.json"), freeze_sha256=_hash(freeze_raw),
                parent_trial_id=trial_id, economic_qualification="NOT_GRANTED",
                trade_argv=[sys.executable, "-m", "freqtrade", "trade", "--config", str(folder / "config.json")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--trial-id", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True, help="Observation endpoint; only full holds ending before it may enter.")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.plan, args.trial_id, args.start, args.end, args.out), sort_keys=True))


if __name__ == "__main__":
    main()
