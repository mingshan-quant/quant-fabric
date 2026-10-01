#!/usr/bin/env python3
import hashlib
import json
import tempfile
from pathlib import Path

import data_backfill_absorber as absorber


def append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def main():
    originals = {
        name: getattr(absorber, name)
        for name in (
            "ROOT",
            "LEDGERS",
            "INBOX",
            "REPORTS",
            "RESULTS",
            "EVIDENCE_INDEX",
            "EQ",
            "COVERAGE_LEDGER",
            "STATE",
        )
    }
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            absorber.ROOT = root
            absorber.LEDGERS = root / "14_ledgers"
            absorber.INBOX = root / "03_evidence/inbox"
            absorber.REPORTS = root / "04_reports"
            absorber.RESULTS = absorber.LEDGERS / "results.jsonl"
            absorber.EVIDENCE_INDEX = (
                absorber.LEDGERS / "evidence_index.jsonl"
            )
            absorber.EQ = (
                absorber.LEDGERS / "execution_quality_ledger.jsonl"
            )
            absorber.COVERAGE_LEDGER = (
                absorber.LEDGERS / "data_coverage_ledger.jsonl"
            )
            absorber.STATE = (
                absorber.LEDGERS / "bnb_data_coverage_state.json"
            )
            task_id = "observer-backfill-test"
            evidence_name = "backfill.json"
            evidence_path = absorber.INBOX / evidence_name
            evidence_path.parent.mkdir(parents=True)
            evidence_path.write_text('{"proof":true}\n', encoding="utf-8")
            evidence_sha = hashlib.sha256(
                evidence_path.read_bytes()
            ).hexdigest()
            downloads = {
                timeframe: {
                    "total_count": 2,
                    "success_count": 2,
                    "records": [
                        {"date": "2025-06-01", "ok": True},
                        {"date": "2025-06-02", "ok": True},
                    ],
                    "start_date": "2025-06-01",
                    "end_date": "2025-06-02",
                    "first_candle_time": "2025-06-01",
                    "last_candle_time": "2025-06-02",
                    "source_trust": "official_public_binance_vision",
                }
                for timeframe in ("1h", "4h")
            }
            conversions = {
                timeframe: {"ok": True, "converted_candles": 2}
                for timeframe in ("1h", "4h")
            }
            append(
                absorber.RESULTS,
                {
                    "event": "task_result",
                    "task_id": task_id,
                    "status": "success",
                    "details": {
                        "pair": absorber.PAIR,
                        "backfill_mode": "historical_prepend",
                        "backfill_complete": True,
                        "historical_ranges": {},
                        "coverage_fingerprint": "b" * 64,
                        "binance_vision_downloads": downloads,
                        "freqtrade_data_conversions": conversions,
                    },
                },
            )
            append(
                absorber.EVIDENCE_INDEX,
                {
                    "task_id": task_id,
                    "evidence_type": "freqtrade_download_sample_data",
                    "stored_as": evidence_name,
                    "content_sha256": evidence_sha,
                },
            )
            assert absorber.main() == 0
            state = json.loads(absorber.STATE.read_text())
            assert state["backfill_complete"] is True
            assert state["coverage_gate_passed"] is True
            assert state["evidence_file_verified"] is True
            assert state["post_backfill_action"] == (
                "rerun_fixed_sample_expansion_once"
            )
            eq_lines = absorber.EQ.read_text().splitlines()
            assert len(eq_lines) == 1
            assert json.loads(eq_lines[0])["verdict"] == (
                "DATA_COVERAGE_GATE_PASSED"
            )
            assert absorber.main() == 0
            assert len(absorber.EQ.read_text().splitlines()) == 1
    finally:
        for name, value in originals.items():
            setattr(absorber, name, value)
    print("data_backfill_absorber: PASS")


if __name__ == "__main__":
    main()
