"""Freeze a generated rule for the existing official keyless Freqtrade CLI.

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


def _parent(plan_path, trial_id, mechanism):
    plan_path = Path(plan_path).resolve(strict=True)
    plan_raw = plan_path.read_bytes()
    plan = json.loads(plan_raw)
    settings, costs = history._generated_return(plan, trial_id)
    identity = plan["recipe_identity"]
    if identity["strategy"] != "QFHistoricalReturn" or identity["capital"] != 2500:
        raise ValueError("generated_return_forward_scope")
    if plan["source_files"]["producer/historical_return_strategy.py"] != mechanism:
        raise ValueError("generated_return_forward_parent_source_changed")
    candidate_path = history.pinned(plan["generated_candidate"], limit=500_000)
    candidate_raw = candidate_path.read_bytes()
    config = runtime.execution_config(plan["base_config"])
    if config["dry_run"] is not True or config["trading_mode"] != "futures" or config["margin_mode"] != "isolated":
        raise ValueError("generated_return_forward_keyless_futures")
    reference = dict(parent_trial_id=trial_id, candidate_id=json.loads(candidate_raw)["candidate_id"],
                     parent_plan=dict(path=str(plan_path), bytes=len(plan_raw), sha256=_hash(plan_raw)),
                     parent_candidate=plan["generated_candidate"])
    return identity, settings, costs, config, reference, plan_raw, candidate_raw


def _adapter(portfolio, observe_entries=False):
    adapter = Path(__file__).with_name("frozen_return_paper_strategy.py").read_bytes()
    if portfolio:
        # Keep the original single-market bytes and identity. This derivative
        # changes only the contract marker and the admitted pair membership.
        for old, new in (
                (b"generated_return_forward/v1", b"generated_return_forward/v2"),
                (b'self._pair = frozen["pair"]', b'self._pairs = frozenset(frozen["parent_plans"])'),
                (b"pair != self._pair", b"pair not in self._pairs")):
            if adapter.count(old) != 1:
                raise ValueError("generated_return_forward_portfolio_adapter_changed")
            adapter = adapter.replace(old, new)
    if observe_entries:
        base = b"class QFFrozenReturnPaper(QFHistoricalReturn):"
        imported = b"from producer.frozen_return_paper_strategy import QFFrozenReturnPaper as _FrozenReturnBase\n"
        observation = Path(__file__).with_name("observed_return_paper_strategy.py").read_bytes()
        if adapter.count(base) != 1 or observation.count(imported) != 1:
            raise ValueError("generated_return_forward_observation_source")
        adapter = adapter.replace(base, b"class _FrozenReturnBase(QFHistoricalReturn):")
        adapter += b"\n" + observation.replace(imported, b"")
    return adapter


def _portfolio_execution(config):
    # Both historical and forward builders replace these template values with
    # the bound recipe. In particular, a BTC template may produce a BNB plan.
    overridden = {"exchange", "timeframe", "max_open_trades", "dry_run_wallet",
                  "available_capital", "stake_amount", "fee"}
    return {key: value for key, value in config.items() if key not in overridden}


def prepare(plan_path, trial_id, forward_start, observation_end, output_root, *, now=None,
            additional=(), observe_entries=False):
    """Freeze one parent or a shared-wallet set of homogeneous parent plans."""
    if type(observe_entries) is not bool:
        raise ValueError("generated_return_forward_observe_entries_boolean")
    additional = tuple(additional)
    now = now or datetime.now(timezone.utc)
    start, end = _time(forward_start), _time(observation_end)
    mechanism_raw = Path(original.__file__).read_bytes()
    mechanism = dict(bytes=len(mechanism_raw), sha256=_hash(mechanism_raw))
    identity, settings, costs, config, reference, plan_raw, candidate_raw = _parent(plan_path, trial_id, mechanism)
    if end <= start + timedelta(hours=settings["hold_hours"]):
        raise ValueError("generated_return_forward_scope")
    pair = identity["pair"]
    pairs = [pair]
    origins = dict(reference, pair=pair)
    run_parent = dict(parent_trial_id=trial_id, pair=pair)
    schema = "generated_return_forward/v1"
    if additional:
        comparable = _portfolio_execution(config)
        if "entry_windows_ms" in settings:
            raise ValueError("generated_return_forward_portfolio_partial_parent")
        plans, candidates, parents = {pair: plan_raw.decode()}, {pair: candidate_raw.decode()}, {pair: reference}
        for path, other_trial in additional:
            other, rules, fees, execution, ref, plan, candidate = _parent(path, other_trial, mechanism)
            market = other["pair"]
            if (market in parents or rules != settings or fees != costs
                    or _portfolio_execution(execution) != comparable
                    or any(other[key] != identity[key] for key in ("capital", "stake_amount", "fee_per_side"))):
                raise ValueError("generated_return_forward_portfolio_parent_mismatch")
            parents[market], plans[market], candidates[market] = ref, plan.decode(), candidate.decode()
        schema = "generated_return_forward/v2"
        pairs = sorted(parents)
        origins = dict(parent_plans=parents)
        run_parent = dict(parent_trial_ids={market: parents[market]["parent_trial_id"] for market in pairs})
        plan_raw, candidate_raw = _raw(plans), _raw(candidates)

    adapter_raw = _adapter(bool(additional), observe_entries)
    imported = b"from producer.historical_return_strategy import QFHistoricalReturn\n"
    if adapter_raw.count(imported) != 1:
        raise ValueError("generated_return_forward_adapter_import")
    # Embed the exact source validated by every parent. A historical parent
    # can be rendered with its own pinned parser in an isolated checkout.
    source = mechanism_raw + b"\n" + adapter_raw.replace(imported, b"")
    config.update(timeframe="1h", dry_run_wallet=identity["capital"], available_capital=identity["capital"],
                  stake_amount=identity["stake_amount"], fee=identity["fee_per_side"], max_open_trades=len(pairs),
                  minimal_roi={}, stoploss=-.99, trailing_stop=False, position_adjustment_enable=False,
                  startup_candle_count=settings["lookback_hours"] + 2, process_only_new_candles=True,
                  use_exit_signal=True, exit_profit_only=False, ignore_roi_if_entry_signal=False,
                  force_entry_enable=False,
                  order_types=dict(entry="limit", exit="limit", stoploss="limit", stoploss_on_exchange=False),
                  order_time_in_force=dict(entry="GTC", exit="GTC"))
    config["exchange"] = dict(name="binance", pair_whitelist=pairs,
                              pair_blacklist=[], skip_pair_validation=False, enable_ws=False)
    settings.pop("end")
    frozen = dict(origins, schema=schema,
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
    if observe_entries:
        frozen["entry_observations"] = dict(
            source="freqtrade dry-run KeyValueStore qfop1:", identity="freeze/pair/side/hour/stage/value",
            stages=["RAW_CLOSED_BAR", "STRATEGY_CONFIRMATION"],
            coverage="first observed result per identity; absent confirmation and unmatched orders are UNKNOWN")
    # Provenance paths must not create a second book for the same trial/window.
    run = "return1h-" + _hash(_raw(dict(run_parent, **{key: frozen[key] for key in (
        "settings", "forward_start", "observation_end", "strategy_sha256", "execution")})))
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
    run_parent.pop("pair", None)
    return dict(run_parent, config_path=str(folder / "config.json"), freeze_sha256=_hash(freeze_raw),
                economic_qualification="NOT_GRANTED",
                trade_argv=[sys.executable, "-m", "freqtrade", "trade", "--config", str(folder / "config.json")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="append", required=True)
    parser.add_argument("--trial-id", action="append", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True, help="Observation endpoint; only full holds ending before it may enter.")
    parser.add_argument("--out", required=True)
    parser.add_argument("--observe-entries", action="store_true",
                        help="freeze a new dry-run with first-seen closed-bar and strategy confirmation evidence")
    args = parser.parse_args()
    if len(args.plan) != len(args.trial_id):
        parser.error("each --plan requires its matching --trial-id")
    print(json.dumps(prepare(args.plan[0], args.trial_id[0], args.start, args.end, args.out,
                             observe_entries=args.observe_entries, additional=list(zip(args.plan[1:], args.trial_id[1:]))), sort_keys=True))


if __name__ == "__main__":
    main()
