"""FreqAI 1m forecasts; optional cost-covered signals are dryrun-only."""
from freqtrade.strategy import IStrategy
from datetime import timedelta
from datetime import datetime, timezone
import logging
from producer.freqai_research import features, horizons, signal_direction, targets, write_scorecards

logger = logging.getLogger(__name__)


class QFMinuteMultiTarget(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1m"
    startup_candle_count = 300
    process_only_new_candles = True
    can_short = True
    minimal_roi = {}
    stoploss = -0.99

    def feature_engineering_standard(self, dataframe, metadata, **kwargs):
        return features(dataframe)

    def set_freqai_targets(self, dataframe, metadata, **kwargs):
        return targets(dataframe, horizons(self.config))

    def populate_indicators(self, dataframe, metadata):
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
        horizon = setting.get("trade_horizon")
        if self.config.get("dry_run") is True and horizon in horizons(self.config):
            import pandas as pd
            costs = setting.get("signal_costs", {}).get(metadata["pair"], {}).get(str(horizon))
            for index, row in dataframe.iterrows():
                recorded = row.get("qf_recorded_at", 0)
                at = pd.Timestamp(recorded, unit="s", tz="UTC") if recorded else row["date"] + timedelta(minutes=1)
                side = signal_direction(row.get(f"&-return_{horizon}m"), row.get("do_predict"), costs, at)
                if side:
                    dataframe.loc[index, "enter_long" if side > 0 else "enter_short"] = 1
                    dataframe.loc[index, "enter_tag"] = f"freqai_{horizon}m"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        tag = trade.enter_tag or ""
        if tag.startswith("freqai_") and tag.endswith("m"):
            minutes = int(tag[7:-1])
            if current_time >= trade.open_date_utc + timedelta(minutes=minutes):
                return "freqai_horizon_due"
