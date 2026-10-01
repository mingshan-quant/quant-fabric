#!/usr/bin/env python3
import json
import tempfile
from pathlib import Path

import evidence_index_parameter_matrix_absorber as absorber


def main():
    original_inbox = absorber.INBOX
    with tempfile.TemporaryDirectory() as tmp:
        inbox = Path(tmp)
        absorber.INBOX = inbox
        try:
            stored = "radar.json"
            document = {
                "task_id": "radar-task",
                "pair": absorber.PAIR,
                "research_axis": "strategy_family_radar_discovery_v1",
                "task_family": "bnb_strategy_family_radar_v1",
                "radar_stage": "discovery",
                "radar_window_id": "20260301_20260601",
                "radar_effectiveness": {
                    "probe_present": True,
                    "stage": "discovery",
                    "rows": [
                        {
                            "parameter_set_id": "breakout",
                            "eligible": True,
                            "cost_adjusted_net": 3.3,
                        }
                    ],
                    "candidate_count": 1,
                },
                "matrix_results": [
                    {
                        "parameter_set_id": "breakout",
                        "strategy_family_label": "donchian_breakout",
                        "parameter_set": {
                            "parameter_set_id": "breakout",
                            "strategy_family": "donchian_breakout",
                            "slippage_assumption": 0.0005,
                        },
                        "structured_backtest_result": {
                            "pair": absorber.PAIR,
                            "strategy": "RadarBreakout",
                            "timeframe": "15m",
                            "timerange": "20260301-20260601",
                            "total_trades": 32,
                            "wins": 20,
                            "losses": 12,
                            "winrate": 62.5,
                            "profit_total_abs": 4.0,
                            "profit_factor": 1.2,
                            "max_drawdown": 0.08,
                            "exit_reason_counts": {
                                "roi": 20,
                                "stop_loss": 12,
                            },
                            "exit_reason_unknown_ratio": 0,
                        },
                    }
                ],
            }
            (inbox / stored).write_text(
                json.dumps(document), encoding="utf-8"
            )
            entries, error = absorber.extract_entries(
                {
                    "stored_as": stored,
                    "task_id": "radar-task",
                    "content_sha256": "fixture",
                    "node_id": "local-02",
                    "timestamp": "2026-06-29T00:00:00+00:00",
                    "_evidence_index_line": 1,
                },
                1,
                [1],
            )
            assert error is None
            assert len(entries) == 1
            entry = entries[0]
            assert entry["verdict"] == "RADAR_DISCOVERY_ELIGIBLE"
            assert entry["candidate_gate"] == "OOS_REQUIRED"
            assert entry["positive"] is False
            assert entry["near_positive"] is False
            assert entry["radar_cost_adjusted_net"] == 3.3
            assert entry["strategy_family_label"] == "donchian_breakout"
            structured = absorber.structured_record(entry)
            assert structured["promotion_decision"] == (
                "oos_validation_required"
            )

            document["research_axis"] = (
                "strategy_family_radar_sample_expansion_v1"
            )
            document["radar_stage"] = "sample_expansion"
            document["radar_effectiveness"]["stage"] = "sample_expansion"
            stored_sample = "radar_sample.json"
            (inbox / stored_sample).write_text(
                json.dumps(document), encoding="utf-8"
            )
            sample_entries, error = absorber.extract_entries(
                {
                    "stored_as": stored_sample,
                    "task_id": "radar-sample-task",
                    "content_sha256": "sample-fixture",
                    "node_id": "local-02",
                    "timestamp": "2026-06-29T00:01:00+00:00",
                    "_evidence_index_line": 2,
                },
                2,
                [2],
            )
            assert error is None
            assert sample_entries[0]["verdict"] == (
                "RADAR_SAMPLE_EXPANSION_ELIGIBLE"
            )
            assert sample_entries[0]["candidate_gate"] == "OOS_REQUIRED"
            assert sample_entries[0]["positive"] is False
            assert sample_entries[0]["near_positive"] is False
            assert absorber.structured_record(sample_entries[0])[
                "promotion_decision"
            ] == "oos_validation_required"
        finally:
            absorber.INBOX = original_inbox
    print("absorber_radar_semantics: PASS")


if __name__ == "__main__":
    main()
