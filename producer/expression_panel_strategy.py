"""Freqtrade adapter for the same closed-bar expression core in every run mode.

No recorded signal tape is read. Every populate_indicators call obtains the
entire frozen peer pool from DataProvider. Identical complete inputs may reuse
the same instance's last pure evaluation; every callback still validates them.
This is a signal prototype: the existing native position_policy/owner binding,
signing/export and complete-cost evaluation remain external consumers.  It is
not an independently authorized account writer or an economic qualification.
"""
from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd
from freqtrade.strategy import IStrategy

from tools.expression_panel import HOUR_MS, PanelSpec, evaluate_panel


class QFExpressionPanel(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    process_only_new_candles = False
    can_short = True
    minimal_roi = {}
    stoploss = -.99
    panel_specification = None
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
        self._panel_evaluation_cache = None
        if self.panel_spec.input_columns & {"quote_volume", "count", "taker_quote"}:
            self.bind_closed_panel = self._bind_closed_panel

    def _bind_closed_panel(self, snapshot):
        if not callable(snapshot):
            raise ValueError("expression_panel_closed_panel_provider")
        self._closed_panel = snapshot

    def informative_pairs(self):
        return [(pair, self.timeframe) for pair in self.panel_spec.pairs]

    def _settings_unchanged(self):
        if (self.process_only_new_candles is not False
                or PanelSpec.from_mapping(self.config.get("qf_expression_panel", type(self).panel_specification))
                != self.panel_spec
                or self.config.get("exchange", {}).get("pair_whitelist") != list(self.panel_spec.pairs)):
            raise ValueError("expression_panel_strategy_spec_changed")

    @staticmethod
    def _cacheable_frame(frame):
        # Only immutable scalar cells may be cached.
        if type(frame) is not pd.DataFrame or frame.attrs:
            return False
        scalars = (str, bytes, int, float, bool, type(None))
        def safe(values, dtype):
            if type(dtype) is pd.StringDtype:
                return all(type(v) is str or v is pd.NA or
                           (type(v) is float and np.isnan(v)) for v in np.asarray(values, dtype=object))
            if isinstance(dtype, np.dtype):
                if dtype.kind == "O":
                    return all(type(v) in scalars and not
                               (type(v) is float and v == 0 and np.signbit(v)) for v in values)
                if dtype.kind == "f":
                    values = np.asarray(values)
                    return not np.any((values == 0) & np.signbit(values))
                return dtype.kind in "biuMm"
            return type(dtype) is pd.DatetimeTZDtype
        for axis in (frame.index, frame.columns):
            if (type(axis) not in (pd.Index, pd.RangeIndex, pd.DatetimeIndex, pd.TimedeltaIndex)
                    or type(axis.name) not in scalars or not safe(axis, axis.dtype)):
                return False
        return all(safe(frame.iloc[:, i] if type(dtype) is pd.StringDtype or
                        (isinstance(dtype, np.dtype) and dtype.kind in "Of") else (), dtype)
                   for i, dtype in enumerate(frame.dtypes))

    def _evaluate_panel(self, peers, clocks, funding):
        # Funding's raw events and coverage are not bound by the frame equality
        # below. Preserve its original calculation, including missing-input
        # behavior, until that complete input contract has a separate proof.
        if "funding_rate_last" in self.panel_spec.expression:
            self._panel_evaluation_cache = None
            return evaluate_panel(self.panel_spec, peers, clocks, funding=funding)
        ordered = tuple(peers[pair] for pair in self.panel_spec.pairs)
        if not all(self._cacheable_frame(frame) for frame in ordered):
            self._panel_evaluation_cache = None
            return evaluate_panel(self.panel_spec, peers, clocks, funding=funding)
        clock_key = tuple(clocks)
        cached = self._panel_evaluation_cache
        if (cached is not None and cached[0] == self.panel_spec
                and cached[1] == clock_key
                and all(frame.equals(prior) for frame, prior in zip(ordered, cached[2]))):
            return cached[3]
        points = evaluate_panel(self.panel_spec, peers, clocks, funding=funding)
        # Own snapshots even when a provider revises values at the same clock.
        snapshots = tuple(frame.copy(deep=True) for frame in ordered)
        for frame in snapshots:
            frame.index = frame.index.copy(deep=True)
            frame.columns = frame.columns.copy(deep=True)
        self._panel_evaluation_cache = (self.panel_spec, clock_key, snapshots, points)
        return points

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
            if not clocks:
                raise ValueError("expression_panel_closed_panel_clock")
            closed = self._closed_panel(clocks[-1] + HOUR_MS)
            if not isinstance(closed, Mapping) or set(closed) != set(self.panel_spec.pairs):
                raise ValueError("expression_panel_closed_panel_pool")
        peers = {peer: self.dp.get_pair_dataframe(pair=peer, timeframe=self.timeframe)
                 for peer in self.panel_spec.pairs}
        funding = None
        if "funding_rate_last" in self.panel_spec.expression:
            provider = getattr(self.dp, "get_qf_panel_funding", None)
            if provider is not None:
                until = clocks[-1] + HOUR_MS if clocks else 0
                funding = {peer: provider(pair=peer, until_ms=until) for peer in self.panel_spec.pairs}
        points = self._evaluate_panel(peers, clocks, funding)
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
        if self.config.get("dry_run") is not True:
            return 0.0
        return min(proposed_stake, max_stake) if proposed_stake >= (min_stake or 0) else 0.0

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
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
