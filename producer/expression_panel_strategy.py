"""Freqtrade adapter for the same closed-bar expression core in every run mode.

No recorded signal tape is read. Every populate_indicators call obtains the
entire frozen peer pool from DataProvider and invokes the shared evaluator.
This is a signal prototype: the existing native position_policy/owner binding,
signing/export and complete-cost evaluation remain external consumers.  It is
not an independently authorized account writer or an economic qualification.
"""
from __future__ import annotations

from collections.abc import Mapping

import pandas as pd
from freqtrade.strategy import IStrategy

from tools.expression_panel import HOUR_MS, PanelSpec, evaluate_panel


class QFExpressionPanel(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    # A peer's closed data can arrive or be revised while this pair's last
    # timestamp stays unchanged. The SDK's per-pair timestamp cache cannot
    # represent that whole-pool dependency; recompute each analysis invocation.
    process_only_new_candles = False
    can_short = True
    minimal_roi = {}
    # Same replay convention as QFHistoricalPanel's frozen-book mode. This is
    # not proof of equality with the research budget, liquidation or funding.
    stoploss = -.99
    # A single-file package may bake the frozen spec here; the Hub deliberately
    # constructs its own config and does not forward arbitrary producer keys.
    panel_specification = None
    # Main captures and merges the original closed quote/count/taker fields
    # only for a callable hook. OHLCV-only rules must retain no dependency.
    bind_closed_panel = None

    def __init__(self, config):
        super().__init__(config)
        self.panel_spec = PanelSpec.from_mapping(
            config.get("qf_expression_panel", type(self).panel_specification))
        if (type(self).panel_specification is not None
                and self.panel_spec != PanelSpec.from_mapping(type(self).panel_specification)):
            raise ValueError("expression_panel_baked_spec_changed")
        if (config.get("timeframe", self.timeframe) != self.timeframe
                or config.get("exchange", {}).get("pair_whitelist") != list(self.panel_spec.pairs)):
            raise ValueError("expression_panel_strategy_configuration")
        self.startup_candle_count = self.panel_spec.warmup_hours
        self._closed_panel = None
        if self.panel_spec.input_columns & {"quote_volume", "count", "taker_quote"}:
            self.bind_closed_panel = self._bind_closed_panel

    def _bind_closed_panel(self, snapshot):
        if not callable(snapshot):
            raise ValueError("expression_panel_closed_panel_provider")
        self._closed_panel = snapshot

    def informative_pairs(self):
        # The pair pool is fixed in the candidate; no dynamic pairlist inference.
        return [(pair, self.timeframe) for pair in self.panel_spec.pairs]

    def _settings_unchanged(self):
        if (self.process_only_new_candles is not False
                or PanelSpec.from_mapping(self.config.get("qf_expression_panel", type(self).panel_specification))
                != self.panel_spec
                or self.config.get("exchange", {}).get("pair_whitelist") != list(self.panel_spec.pairs)):
            raise ValueError("expression_panel_strategy_spec_changed")

    def populate_indicators(self, dataframe, metadata):
        self._settings_unchanged()
        pair = metadata.get("pair")
        if pair not in self.panel_spec.pairs:
            raise ValueError("expression_panel_strategy_pair")
        index = pd.DatetimeIndex(dataframe["date"])
        if index.tz is None or index.has_duplicates or not index.is_monotonic_increasing:
            raise ValueError("expression_panel_strategy_clock")
        clocks = [int(at.value // 1_000_000) for at in index]
        if self._closed_panel is not None:
            # Main's callback enforces its original frozen boundary. Its
            # RuleDataProvider owns the witnessed field merge; do not merge
            # another copy here or synthesize absent extended fields.
            if not clocks:
                raise ValueError("expression_panel_closed_panel_clock")
            closed = self._closed_panel(clocks[-1] + HOUR_MS)
            if not isinstance(closed, Mapping) or set(closed) != set(self.panel_spec.pairs):
                raise ValueError("expression_panel_closed_panel_pool")
        peers = {peer: self.dp.get_pair_dataframe(pair=peer, timeframe=self.timeframe)
                 for peer in self.panel_spec.pairs}
        # Raw funding evidence is an explicit extension. Standard OHLCV does
        # not supply exact settlement marks or a funding-coverage proof.
        funding = None
        if "funding_rate_last" in self.panel_spec.expression:
            provider = getattr(self.dp, "get_qf_panel_funding", None)
            if provider is not None:
                until = clocks[-1] + HOUR_MS if clocks else 0
                funding = {peer: provider(pair=peer, until_ms=until) for peer in self.panel_spec.pairs}
        points = evaluate_panel(self.panel_spec, peers, clocks, funding=funding)
        dataframe["panel_rebalance"] = [p["rebalance"] for p in points]
        dataframe["panel_long"] = [pair in p["long"] for p in points]
        dataframe["panel_short"] = [pair in p["short"] for p in points]
        dataframe["panel_score"] = [p["scores"][pair] for p in points]
        dataframe["panel_status"] = [p["status"] for p in points]
        dataframe["panel_eligible_count"] = [len(p["eligible"]) for p in points]
        dataframe["panel_unavailable"] = [p["unavailable"].get(pair, "") for p in points]
        dataframe["panel_execution_ms"] = [p["executable_open_ms"] for p in points]
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        self._settings_unchanged()
        dataframe["enter_long"] = (dataframe.panel_rebalance & dataframe.panel_long).astype(int)
        dataframe["enter_short"] = (dataframe.panel_rebalance & dataframe.panel_short).astype(int)
        dataframe["enter_tag"] = "expression_panel_closed_bar"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        self._settings_unchanged()
        dataframe["exit_long"] = (dataframe.panel_rebalance & ~dataframe.panel_long).astype(int)
        dataframe["exit_short"] = (dataframe.panel_rebalance & ~dataframe.panel_short).astype(int)
        return dataframe

    def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake,
                            min_stake, max_stake, leverage, entry_tag, side, **kwargs):
        # Backtests and forward paper may use their explicitly configured SDK
        # budget. LIVE needs the existing native writer to install its real
        # position_policy callback; never silently fall back to proposed_stake.
        if self.config.get("dry_run") is not True:
            return 0.0
        return min(proposed_stake, max_stake) if proposed_stake >= (min_stake or 0) else 0.0

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
        # Reject late/replayed entries. Closed decision d may execute only
        # during its intended next hour; there is no overdue signal catch-up.
        frame, _ = self.dp.get_analyzed_dataframe(pair=pair, timeframe=self.timeframe)
        if frame.empty:
            return False
        now = pd.Timestamp(current_time)
        if now.tz is None:
            return False
        at = int(now.value // 1_000_000)
        prior = at // HOUR_MS * HOUR_MS - HOUR_MS
        rows = frame.loc[pd.DatetimeIndex(frame["date"]).as_unit("ns").asi8 // 1_000_000 == prior]
        if len(rows) != 1:
            return False
        row = rows.iloc[0]
        flag = "enter_short" if side == "short" else "enter_long"
        return bool(row[flag] == 1 and row["panel_execution_ms"] == prior + HOUR_MS)
