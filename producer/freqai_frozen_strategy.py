"""Render an ordinary single-class strategy from explicit numerical FreqAI checkpoints.

No candidate, experiment, package or outbox mutation. Qualification remains external.
Only pandas/numpy and the ordinary Freqtrade strategy API are used by emitted source.
"""
import ast
import inspect
import json
import keyword
import math
from pathlib import Path
import textwrap
from producer import freqai_research as F


def signal_costs_observed(costs, decision_at):
    """Require a measured bilateral cost before interpreting no entry as a result."""
    import pandas as pd
    try:
        at = pd.Timestamp(decision_at)
        source = costs["source_ref"]
        if (costs["complete"] is not True or type(source) is not str or not source.strip()
                or source.strip().upper() in {"UNKNOWN", "MISSING"}
                or not pd.Timestamp(costs["observed_at"]) <= at <= pd.Timestamp(costs["valid_until"])):
            return False
        for side in ("long", "short"):
            rates = [costs[side][key] for key in ("entry_fee_rate", "exit_fee_rate", "funding_cost_rate")]
            if any(type(value) not in (str, int, float) for value in rates):
                return False
            entry, exit_, funding = map(float, rates)
            if not (0 <= entry <= 1 and 0 <= exit_ <= 1 and math.isfinite(funding)):
                return False
        return True
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def _checked_exports(exports):
    import numpy as np
    if type(exports) is not dict or not exports:
        raise ValueError("frozen_explicit_pair_map_required")
    models = json.loads(json.dumps(exports, sort_keys=True, allow_nan=False))
    for pair, model in models.items():
        if (model.get("pair") != pair or model.get("algorithm") != "sklearn.Ridge"
                or model.get("features") != list(F.AFFINE_FEATURES) or model.get("targets") != list(F.AFFINE_LABELS)
                or model.get("support") != [True]*7 or any(type(v) is not bool for v in model.get("support",[]))
                or model.get("input_dtype") != "float64"
                or model.get("output_dtype") != "float64" or type(model.get("trained_timestamp")) is not int
                or model["trained_timestamp"] <= 0
                or not model.get("model_version", "").endswith("_"+str(model["trained_timestamp"]))):
            raise ValueError("frozen_unsupported_model")
        if (np.asarray(model["coefficients"]).shape != (4,7)
                or np.asarray(model["intercept"]).shape != (4,)):
            raise ValueError("frozen_numeric_shape")
        for name, count in (("feature_scaler",7),("label_scaler",4)):
            scaler=model[name]
            if (type(scaler.get("clip")) is not bool or scaler.get("inverse_clips") is not False
                    or np.asarray(scaler.get("scale")).shape != (count,)
                    or np.asarray(scaler.get("min")).shape != (count,)
                    or not np.isfinite(scaler["scale"]).all() or min(scaler["scale"]) <= 0
                    or not np.isfinite(scaler["min"]).all()
                    or len(scaler["feature_range"]) != 2 or scaler["feature_range"][0] >= scaler["feature_range"][1]):
                raise ValueError("frozen_scaler_unsupported")
        if set(model.get("sources",{})) != {"freqai_research.py","freqai_multi_target_strategy.py","freqai/QFMultiTargetRegressor.py"}:
            raise ValueError("frozen_provenance_sources_required")
        for sha in (model.get("configuration_sha256"), *model.get("sources", {}).values(),
                *(model.get("native_files", {}).get(k, {}).get("sha256") for k in ("model","features","labels","metadata"))):
            if type(sha) is not str or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
                raise ValueError("frozen_provenance_hash_required")
        # Also verifies the original export checksum and numerical inference shapes.
        if not np.isfinite(F.affine_predict(model,np.zeros((1,7),dtype="float64"))).all():
            raise ValueError("frozen_nonfinite_inference")
    return models


# This class body is emitted verbatim; only its name and explicit constants vary.
_STRATEGY = '''class __STRATEGY_CLASS__(IStrategy):
    """Frozen numerical FreqAI checkpoint; no rolling retraining or qualification claim."""
    INTERFACE_VERSION = 3
    timeframe = "1m"
    startup_candle_count = 300
    process_only_new_candles = True
    can_short = True
    minimal_roi = {}
    stoploss = -0.99
    trade_horizon = 60
    model_exports = FROZEN_EXPORTS
    commission_observations = COMMISSION_OBSERVATIONS
    model_valid_until = MODEL_VALID_UNTIL

    def populate_indicators(self, dataframe, metadata):
        dataframe = features(dataframe)
        for label in ("&-return_5m", "&-return_15m", "&-return_60m", "&-return_240m"):
            dataframe[label] = float("nan")
        dataframe["do_predict"] = 0
        model = self.model_exports.get(metadata["pair"])
        dataframe["qf_frozen_model_version"] = model["model_version"] if model else "UNSUPPORTED"
        if model is None or dataframe.empty:
            return dataframe
        matrix = dataframe.loc[:,model["features"]]
        closed_at = pd.to_datetime(dataframe["date"],utc=True) + pd.Timedelta(minutes=1)
        usable = np.isfinite(matrix.to_numpy()).all(axis=1) & (closed_at >= pd.Timestamp(model["trained_timestamp"],unit="s",tz="UTC"))
        until = self.model_valid_until.get(metadata["pair"])
        if until is not None:
            usable &= closed_at < pd.Timestamp(until)
        if usable.any():
            values = affine_predict(model,matrix.loc[usable])
            dataframe.loc[usable,model["targets"]] = values
            dataframe.loc[usable,"do_predict"] = 1
        return dataframe

    def _signal_costs(self, pair, predicted_at):
        # Explicit account commission observation, never config.fee/get_fee defaults.
        configured = self.commission_observations.get(pair,{}).get("60")
        if configured is None:
            return None
        try:
            funding = self.dp.funding_rate(pair)
            observed_at = pd.Timestamp(datetime.now(timezone.utc))
            next_at = pd.to_datetime(funding["fundingTimestamp"],unit="ms",utc=True)
            if (predicted_at > observed_at or not next_at > observed_at + pd.Timedelta(minutes=60)
                    or not next_at > predicted_at + pd.Timedelta(minutes=60)):
                return None
            costs = deepcopy(configured)
            for side in ("long","short"):
                if side in costs:
                    costs[side]["funding_cost_rate"] = 0.0
            costs.update(funding_observed_at=observed_at.isoformat(),funding_timestamp=next_at.isoformat(),
                funding_source_ref=f"Freqtrade.DataProvider.funding_rate:{pair}:fundingTimestamp")
            return costs
        except Exception:
            return None

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = 0
        dataframe["enter_short"] = 0
        try:
            dataframe["qf_frozen_signal_context"] = ""
        except Exception:
            pass  # Optional evidence cannot change an original entry/exit.
        if dataframe.empty or metadata["pair"] not in self.model_exports:
            return dataframe
        index, row = dataframe.index[-1], dataframe.iloc[-1]
        predicted_at = pd.Timestamp(row["date"]).tz_convert("UTC") + pd.Timedelta(minutes=1)
        until = self.model_valid_until.get(metadata["pair"])
        if until is not None and (predicted_at >= pd.Timestamp(until) or pd.Timestamp(datetime.now(timezone.utc)) >= pd.Timestamp(until)):
            return dataframe
        costs = self._signal_costs(metadata["pair"],predicted_at)
        if costs is not None:
            side = signal_direction(row.get("&-return_60m"),row.get("do_predict"),costs,
                pd.Timestamp(costs["funding_observed_at"]))
            entry_side = None
            if side:
                entry_side = "long" if side > 0 else "short"
                dataframe.loc[index,"enter_" + entry_side] = 1
                dataframe.loc[index,"enter_tag"] = "freqai_frozen_60m"
            # Both a signal and an evaluated no-signal can identify the peer's
            # opportunity. A candle without a usable prediction has no such input.
            try:
                if row.get("do_predict") != 1 or (not side and
                        not signal_costs_observed(costs, costs["funding_observed_at"])):
                    return dataframe
                columns = self.model_exports[metadata["pair"]]["features"]
                context = dict(schema_version=1, pair=metadata["pair"],
                    model_version=str(row["qf_frozen_model_version"]),
                    feature_columns=list(columns),
                    feature_values=[float(row[name]) for name in columns],
                    prediction_column="&-return_60m", prediction=float(row["&-return_60m"]),
                    do_predict=int(row["do_predict"]),
                    candle_open_at=pd.Timestamp(row["date"]).isoformat(),
                    candle_closed_at=predicted_at.isoformat(),
                    decision_observed_at=costs["funding_observed_at"],
                    entry_side=entry_side, commission_funding_observation=costs,
                    model_valid_until=until)
                evidence = json.dumps(context,sort_keys=True,separators=(",",":"),allow_nan=False)
                dataframe.loc[index,"qf_frozen_signal_context"] = evidence
            except Exception:
                try:
                    dataframe.loc[index,"qf_frozen_signal_context"] = '{"schema_version":1,"status":"UNKNOWN","reason":"signal_context_unavailable"}'
                except Exception:
                    pass
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        if (trade.enter_tag or "").startswith("freqai_frozen_60m"):
            if current_time >= trade.open_date_utc + timedelta(minutes=60):
                return "freqai_horizon_due"
'''


def render(exports, commission_observations=None, *, strategy_class="QFThinNRFrozenRidge", valid_until=None,
           execution_commission_read=None):
    """Return source only. Existing signed-package admission/promotion is not invoked."""
    if (not strategy_class.isidentifier() or keyword.iskeyword(strategy_class)
            or strategy_class in ("IStrategy","features","indexed","affine_predict","signal_direction",
                                  "signal_costs_observed","digest")):
        raise ValueError("frozen_strategy_class")
    models = _checked_exports(exports)
    validity = dict(valid_until or {})
    if validity:
        from datetime import datetime, timezone
        if set(validity) != set(models):raise ValueError("frozen_validity_pairs")
        for pair, text in validity.items():
            end = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if end.tzinfo is None or end <= datetime.fromtimestamp(models[pair]["trained_timestamp"],timezone.utc):
                raise ValueError("frozen_validity_time")
    observations = json.loads(json.dumps(commission_observations or {},sort_keys=True,allow_nan=False))
    if type(observations) is not dict:
        raise ValueError("frozen_commission_pair_map")
    # Original public pure functions, not a new numerical implementation. Hub imports no producer module.
    embedded_methods = (F.digest,F.indexed,F.features,F.affine_predict,F.signal_direction,signal_costs_observed)
    embedded = [textwrap.dedent(inspect.getsource(fn)) for fn in embedded_methods]
    header = ('"""Explicit frozen FreqAI numerical export, not Hub retraining or promotion evidence."""\n'
        'from freqtrade.strategy import IStrategy\nimport numpy as np\nimport pandas as pd\n'
        'import hashlib\nimport json\nimport math\nfrom copy import deepcopy\n'
        'from datetime import datetime, timezone, timedelta\n')
    constants = "\nFROZEN_EXPORTS = "+repr(models)+"\nCOMMISSION_OBSERVATIONS = "+repr(observations)+"\n"
    constants += "MODEL_VALID_UNTIL = "+repr(validity)+"\n"
    if execution_commission_read is not None:
        selected=execution_commission_read.get('model_valid_until') if type(execution_commission_read)is dict else None
        if (type(selected)is not dict or not selected or not set(selected)<=set(validity)
                or any(validity[p]!=v for p,v in selected.items())):
            raise ValueError('frozen_current_commission_policy')
        constants += "EXECUTION_COMMISSION_READ = "+repr(execution_commission_read)+"\n"
    constants += "GENERATOR_SOURCE_SHA256 = "+repr(F.digest(Path(__file__).read_bytes()))+"\n"
    constants += "EMBEDDED_FUNCTION_SHA256 = "+repr({fn.__name__:F.digest(src.encode()) for fn,src in
        zip(embedded_methods,embedded)})+"\n"
    source = header+constants+"\n\n"+"\n\n".join(embedded)+"\n\n"+_STRATEGY.replace("__STRATEGY_CLASS__",strategy_class)
    ast.parse(source)
    if len(source.encode()) > 50_000:
        raise ValueError("frozen_strategy_source_over_50000_bytes")
    return source


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports",required=True,help="Explicit pair-to-export JSON, not an auto-selected model directory")
    parser.add_argument("--commission-observations")
    parser.add_argument("--strategy-class",default="QFThinNRFrozenRidge")
    args=parser.parse_args()
    exports=json.loads(Path(args.exports).read_bytes())
    costs=json.loads(Path(args.commission_observations).read_bytes()) if args.commission_observations else None
    print(render(exports,costs,strategy_class=args.strategy_class),end="")


if __name__ == "__main__":main()
