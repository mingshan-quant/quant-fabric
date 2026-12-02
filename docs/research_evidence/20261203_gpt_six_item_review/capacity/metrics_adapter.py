#!/usr/bin/env python3
"""Offline R52 candidate: verify, normalize and inspect official USD-M metrics archives.
Research data only. No network, account access, scheduler or production writes.
Archive labels remain labels: historical publication/availability is UNKNOWN.
"""
import argparse
import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

SCHEMA = "QF_R52_METRICS_RESEARCH_CANDIDATE_V1"
FIELDS = (
    "sum_open_interest", "sum_open_interest_value",
    "count_toptrader_long_short_ratio", "sum_toptrader_long_short_ratio",
    "count_long_short_ratio", "sum_taker_long_short_vol_ratio",
)
COLUMNS = ("create_time", "symbol") + FIELDS
LIMIT = 2_000_000

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def utc_ms(text):
    value = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None or value.utcoffset() != dt.timedelta(0):
        raise ValueError("UTC_REQUIRED")
    return int(value.timestamp() * 1000)

def decimal_value(raw):
    if raw.strip().lower() in {"", "nan", "null", "none"}:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation as error:
        raise ValueError("INVALID_DECIMAL") from error
    if not value.is_finite() or value < 0:
        raise ValueError("INVALID_NONNEGATIVE_METRIC")
    return raw  # original decimal text, no float rounding

def normalize_archive(raw, checksum, metadata):
    if metadata.get("status") != 200 or not 0 < len(raw) <= LIMIT:
        raise ValueError("ORIGINAL_NOT_SUCCESSFUL_OR_BOUND")
    digest = sha(raw)
    if metadata.get("sha256") != digest or metadata.get("bytes") != len(raw):
        raise ValueError("ORIGINAL_METADATA_MISMATCH")
    parts = checksum.decode("ascii").strip().split()
    if len(parts) != 2 or parts[0] != digest:
        raise ValueError("OFFICIAL_CHECKSUM_MISMATCH")
    filename = parts[1].lstrip("*")
    if not re.fullmatch(r"[^/\\]+-metrics-\d{4}-\d{2}-\d{2}\.zip", filename):
        raise ValueError("CHECKSUM_FILENAME")
    if not metadata["url"].endswith("/" + filename):
        raise ValueError("CHECKSUM_SOURCE_MISMATCH")
    observed_at = utc_ms(metadata["completed_at"])
    expected = filename[:-4] + ".csv"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if archive.namelist() != [expected] or archive.getinfo(expected).file_size > LIMIT:
            raise ValueError("ARCHIVE_MEMBERS_OR_BOUND")
        body = archive.read(expected)
    reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError("METRICS_SCHEMA_CHANGED")
    by_key, labels, duplicate_count = {}, [], 0
    for ordinal, row in enumerate(reader, start=2):
        if set(row) != set(COLUMNS) or None in row.values():
            raise ValueError("ROW_WIDTH")
        label = row["create_time"]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", label):
            raise ValueError("EVENT_LABEL_FORMAT")
        stamp = utc_ms(label.replace(" ", "T") + "Z")
        symbol = row["symbol"]
        if not filename.startswith(symbol + "-metrics-"):
            raise ValueError("SYMBOL_SOURCE_MISMATCH")
        values = {field: decimal_value(row[field]) for field in FIELDS}
        key = (symbol, stamp)
        if key in by_key:
            prior = by_key[key]
            if prior["values"] != values:
                raise ValueError("CONFLICTING_DUPLICATE")
            prior["source_csv_rows"].append(ordinal)
            duplicate_count += 1
            continue
        labels.append(stamp)
        by_key[key] = {
            "symbol": symbol, "event_label_ms": stamp, "event_label_utc": label,
            "values": values, "source_zip_sha256": digest, "source_csv_rows": [ordinal],
            "source_url": metadata["url"], "observed_at_ms": observed_at,
            "historical_available_at_ms": None,
            "availability_status": "UNKNOWN_HISTORICAL_PUBLICATION_AND_REVISION_CLOCK",
        }
    if not by_key:
        raise ValueError("EMPTY_ARCHIVE")
    rows = [by_key[key] for key in sorted(by_key)]
    sorted_labels = [r["event_label_ms"] for r in rows]
    report = {
        "schema": SCHEMA, "status": "OFFLINE_RESEARCH_NORMALIZED",
        "production_consumer": "NOT_CONNECTED", "economic_qualification": "NOT_GRANTED",
        "raw_zip_bytes": len(raw), "raw_zip_sha256": digest, "csv_sha256": sha(body),
        "rows": len(rows), "exact_duplicates": duplicate_count,
        "source_sorted": all(a < b for a,b in zip(labels,labels[1:])),
        "source_descending_pairs": sum(a > b for a,b in zip(labels,labels[1:])),
        "label_min_ms": min(sorted_labels), "label_max_ms": max(sorted_labels),
        "observed_step_ms": sorted({b-a for a,b in zip(sorted_labels,sorted_labels[1:])}),
        "unknown_cells": {field:sum(r["values"][field] is None for r in rows) for field in FIELDS},
        "observed_at_ms": observed_at,
        "historical_asof_qualification": "UNKNOWN_NO_PUBLICATION_OR_REVISION_HISTORY",
    }
    return rows, report

def observed_asof(rows, symbol, decision_ms, *, max_age_ms):
    """A real observed-time consumer; never backdates today's download into an old decision."""
    eligible = [r for r in rows if r["symbol"] == symbol
                and r["event_label_ms"] <= decision_ms
                and r["observed_at_ms"] <= decision_ms]
    if not eligible:
        return {"status":"UNKNOWN_NOT_YET_OBSERVED"}
    row = max(eligible, key=lambda r:r["event_label_ms"])
    if decision_ms-row["event_label_ms"] > max_age_ms:
        return {"status":"UNKNOWN_STALE", "source_zip_sha256":row["source_zip_sha256"]}
    return {"status":"OBSERVED", "row":row}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zip", required=True);p.add_argument("--checksum",required=True)
    p.add_argument("--metadata",required=True);p.add_argument("--out",required=True)
    a=p.parse_args()
    rows,report=normalize_archive(Path(a.zip).read_bytes(),Path(a.checksum).read_bytes(),
                                  json.loads(Path(a.metadata).read_bytes()))
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    encoded=b"".join((json.dumps(r,sort_keys=True,separators=(",",":"))+"\n").encode() for r in rows)
    (out/"rows.jsonl").write_bytes(encoded)
    report["normalized_sha256"]=sha(encoded)
    report["adapter_sha256"]=sha(Path(__file__).read_bytes())
    (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()

