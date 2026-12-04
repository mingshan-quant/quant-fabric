"""Materialize the two deterministic inputs declared in frozen_protocol.json."""
import csv
from pathlib import Path

root = Path(__file__).resolve().parent
fields = ["case", "attempt", "version", "input", "evidence", "null_unit", "matures_utc", "p_value"]
with (root / "raw_executions.csv").open("w", newline="", encoding="utf-8") as stream:
    rows = csv.writer(stream)
    rows.writerow(fields)
    for case in ("repeated_100", "independent_100"):
        for attempt in range(1, 101):
            unit = 1 if case == "repeated_100" else attempt
            observed_p = "0.012" if unit == 1 else f"0.{100 + unit:03d}"
            rows.writerow([case, attempt, f"v{unit}", "panel-A", f"obs-{unit}", unit,
                           "2026-12-03T00:00:00Z", observed_p])
        rows.writerow([case, 101, "future", "panel-B", "unobserved", "pending",
                       "2026-12-05T00:00:00Z", ""])
