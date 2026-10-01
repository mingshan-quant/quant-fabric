#!/usr/bin/env python3
from __future__ import annotations

import csv
import io
import json
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from local_worker_client import LocalWorker


FIELDS = (
    "sum_open_interest",
    "sum_open_interest_value",
    "sum_taker_long_short_vol_ratio",
)


def source_row(timestamp: datetime, value: float) -> dict[str, str]:
    return {
        "create_time": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        "sum_open_interest": str(value),
        "sum_open_interest_value": str(value * 10),
        "sum_taker_long_short_vol_ratio": str(1 + value / 10000),
    }


def write_archive(
    path: Path,
    day: datetime,
    *,
    include_midnight: bool,
    omit_minute: int | None = None,
) -> None:
    rows = []
    if include_midnight:
        rows.append(source_row(day, 999.0))
    cursor = day + timedelta(minutes=5)
    end = day + timedelta(days=1)
    index = 0
    while cursor <= end:
        if not (
            cursor.hour == 0
            and cursor.minute == omit_minute
            and cursor.date() == day.date()
        ):
            rows.append(source_row(cursor, float(index + 1)))
        cursor += timedelta(minutes=5)
        index += 1
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=("create_time", *FIELDS), lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    member = path.name.replace(".zip", ".csv")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, buffer.getvalue())


def run_case(*, missing_consumed_sample: bool) -> dict:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        source = root / "source"
        source.mkdir()
        first = datetime(2026, 5, 31, tzinfo=timezone.utc)
        write_archive(
            source / "BNBUSDT-metrics-2026-05-31.zip",
            first,
            include_midnight=False,
            omit_minute=55 if missing_consumed_sample else None,
        )
        write_archive(
            source / "BNBUSDT-metrics-2026-06-01.zip",
            first + timedelta(days=1),
            include_midnight=True,
        )
        worker = LocalWorker.__new__(LocalWorker)

        def checked_archive(_url: str, target: Path) -> dict:
            fixture = source / target.name
            return {
                "ok": True,
                "local_path": str(fixture),
                "actual_sha256": "0" * 64,
                "size_bytes": fixture.stat().st_size,
                "http_status": 200,
            }

        worker._download_checked_archive = checked_archive
        layout = {"data_path": root / "data"}
        run_dir = root / "run"
        run_dir.mkdir()
        spec = {
            "feature_id": "binance_usdm_daily_metrics",
            "source": "binance_vision_usdm_daily_metrics",
            "symbol": "BNBUSDT",
            "source_period": "5m",
            "output_period": "1h",
            "fields": list(FIELDS),
            "aggregation": "last_complete_bucket",
            "availability_lag_buckets": 1,
            "checksum_required": True,
            "continuity_required": True,
            "start_date": "2026-05-31",
            "end_date": "2026-06-02",
            "knowledge_cutoff": "20260601",
        }
        return worker._prepare_binance_metrics_sidecar(layout, spec, run_dir)


def main() -> int:
    tolerated = run_case(missing_consumed_sample=False)
    assert tolerated["ok"] is True
    assert tolerated["record_count"] == 48
    assert tolerated["source_grid_continuity_passed"] is False
    assert tolerated["feature_continuity_passed"] is True
    assert tolerated["missing_source_five_minute_count"] == 1
    assert tolerated["missing_output_bucket_count"] == 0
    assert tolerated["duplicate_conflicting_input_rows"] == 1
    assert tolerated["consumed_conflicting_timestamp_count"] == 0

    blocked = run_case(missing_consumed_sample=True)
    assert blocked["ok"] is False
    assert blocked["feature_continuity_passed"] is False
    assert blocked["missing_output_bucket_count"] == 1
    print(json.dumps({
        "status": "PASS",
        "tolerated_source_gap": {
            key: tolerated[key]
            for key in (
                "record_count",
                "missing_source_five_minute_count",
                "missing_output_bucket_count",
                "duplicate_conflicting_input_rows",
                "feature_continuity_passed",
            )
        },
        "consumed_sample_gap": {
            key: blocked[key]
            for key in (
                "record_count",
                "missing_source_five_minute_count",
                "missing_output_bucket_count",
                "feature_continuity_passed",
            )
        },
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
