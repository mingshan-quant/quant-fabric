"""FreqAI 1m forecasts; optional cost-covered signals are dryrun-only."""
from freqtrade.strategy import IStrategy
from datetime import timedelta
from datetime import datetime, timezone
from copy import deepcopy
import logging
from producer.freqai_research import features, horizons, paper_commission_costs, signal_direction, targets, write_scorecards

logger = logging.getLogger(__name__)


class QFMinuteMultiTarget(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1m"
    startup_candle_count = 300
    process_only_new_candles = True
    can_short = True
    minimal_roi = {}
    stoploss = -0.99

    def bot_start(self, **kwargs):
        if self.config.get("qf_freqai", {}).get("forward_capture_engine") == "2026.11":
            from producer.paper_forward_comparison import bind_forward_capture_writer
            bind_forward_capture_writer(self.config)
            return
        from freqtrade.enums import RunMode
        if self.config.get("runmode") is RunMode.DRY_RUN:
            from freqtrade.persistence.key_value_store import KeyValueStore
            if KeyValueStore.get_string_value("qf_forward_capture_writer") is not None:
                raise ValueError("forward_capture_writer_config_missing")

    def feature_engineering_standard(self, dataframe, metadata, **kwargs):
        return features(dataframe)

    def set_freqai_targets(self, dataframe, metadata, **kwargs):
        return targets(dataframe, horizons(self.config))

    def populate_indicators(self, dataframe, metadata):
        setting = self.config.get("qf_freqai", {})
        if setting.get("rule_baseline") is True:
            if self.config.get("dry_run") is not True:
                raise ValueError("minute_rule_baseline_dryrun_required")
            dataframe = features(dataframe)
            # Same completed 1m input and 60m hold; no model or future labels.
            horizon = setting.get("trade_horizon", 60)
            dataframe[f"&-return_{horizon}m"] = dataframe["%-return_5m"]
            dataframe["do_predict"] = dataframe["%-return_5m"].notna().astype(int)
            dataframe["qf_model_version"] = "PAST_5M_RETURN_SIGN_V1"
            dataframe["qf_recorded_at"] = datetime.now(timezone.utc).timestamp()
            return dataframe
        self.freqai_info = self.config["freqai"]
        dataframe = self.freqai.start(dataframe, metadata, self)
        if self.freqai.live:
            # Persist the native prediction record before any future answer exists.
            self.freqai.dd.save_historic_predictions_to_disk()
            try:
                write_scorecards(self.freqai.dd, dataframe, metadata["pair"], self.config,
                    datetime.now(timezone.utc))
            except (OSError, ValueError, TypeError, KeyError) as error:
                logger.warning("FreqAI scorecard %s: %s", metadata["pair"], error)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = 0
        dataframe["enter_short"] = 0
        setting = self.config.get("qf_freqai", {})
        horizon = setting.get("trade_horizon", 60)
        if self.config.get("dry_run") is True and horizon in horizons(self.config) and not dataframe.empty:
            import pandas as pd
            # Current funding evidence must never backfill earlier prediction rows.
            index, row = dataframe.index[-1], dataframe.iloc[-1]
            recorded = row.get("qf_recorded_at", 0)
            version = row.get("qf_model_version")
            if not recorded or not isinstance(version, str) or version in ("", "UNKNOWN", "UNTRAINED"):
                return dataframe
            at = pd.Timestamp(recorded, unit="s", tz="UTC")
            baseline = setting.get("rule_baseline") is True
            if baseline and not (pd.Timestamp(setting["entry_start"]) <= at < pd.Timestamp(setting["entry_end"])):
                return dataframe
            costs = self._paper_signal_costs(metadata["pair"], horizon, at)
            if costs is not None:
                decision_at = pd.Timestamp(costs["funding_observed_at"])
                side = signal_direction(row.get(f"&-return_{horizon}m"), row.get("do_predict"), costs, decision_at)
                if side:
                    logger.info("Paper %s signal pair=%s model=%s recorded=%s horizon=%sm side=%s fee_source=%s funding_read=%s next_settlement=%s",
                        "baseline" if baseline else "FreqAI", metadata["pair"], version, at, horizon, side, costs["source_ref"],
                        costs["funding_observed_at"], costs["funding_timestamp"])
                    dataframe.loc[index, "enter_long" if side > 0 else "enter_short"] = 1
                    dataframe.loc[index, "enter_tag"] = f"{'baseline' if baseline else 'freqai'}_{horizon}m"
        return dataframe

    def _paper_signal_costs(self, pair, horizon, predicted_at):
        """Frozen account commission plus a freshly observed settlement-free interval."""
        import pandas as pd
        decision_at = datetime.now(timezone.utc)
        quote = paper_commission_costs(self.config, at=decision_at.isoformat(), pairs=[pair])
        if quote["state"] == "WAIT":
            logger.warning("Paper signal fee WAIT pair=%s reason=%s", pair, quote["reason"])
            return None
        configured = quote["costs"].get(pair, {}).get(str(horizon))
        if configured is None:
            return None  # config.fee alone is a simulator setting, not commission evidence.
        try:
            funding = self.dp.funding_rate(pair)
        except Exception as error:
            logger.warning("FreqAI funding observation %s: %s", pair, error)
            return None
        try:
            observed_at = pd.Timestamp(datetime.now(timezone.utc))
            next_at = pd.to_datetime(funding["fundingTimestamp"], unit="ms", utc=True)
            # fundingTimestamp is the next settlement; nextFundingTimestamp can be later.
            if (predicted_at > observed_at or not next_at > observed_at + pd.Timedelta(minutes=horizon)
                    or not next_at > predicted_at + pd.Timedelta(minutes=horizon)):
                return None
            if quote["state"] == "RECEIVED" and not (
                    pd.Timestamp(configured["observed_at"]) <= observed_at < pd.Timestamp(configured["valid_until"])):
                logger.warning("Paper signal fee WAIT pair=%s reason=prepare_current_commission_expired", pair)
                return None
            costs = deepcopy(configured)
            for side in ("long", "short"):
                if side in costs:
                    costs[side]["funding_cost_rate"] = 0.0
            costs.update(funding_observed_at=observed_at.isoformat(), funding_timestamp=next_at.isoformat(),
                funding_source_ref=f"Freqtrade.DataProvider.funding_rate:{pair}:fundingTimestamp")
            return costs
        except (KeyError, TypeError, ValueError, OverflowError):
            return None

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        if self.config.get("dry_run") is True and not dataframe.empty:
            # Later analysis clears earlier flags; retain the actual last row, including zero.
            row = dataframe.iloc[-1]
            logger.info("Paper analyzed pair=%s candle=%s model=%s recorded=%s do_predict=%s enter_long=%s enter_short=%s exit_long=%s exit_short=%s",
                metadata["pair"], row.get("date", "UNKNOWN"), row.get("qf_model_version", "UNKNOWN"),
                row.get("qf_recorded_at", "UNKNOWN"), row.get("do_predict", "UNKNOWN"),
                row.get("enter_long", "UNKNOWN"), row.get("enter_short", "UNKNOWN"),
                row["exit_long"], row["exit_short"])
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        tag = trade.enter_tag or ""
        if tag.startswith(("freqai_", "baseline_")) and tag.endswith("m"):
            minutes = int(tag.rsplit("_", 1)[1][:-1])
            if current_time >= trade.open_date_utc + timedelta(minutes=minutes):
                return "freqai_horizon_due"
