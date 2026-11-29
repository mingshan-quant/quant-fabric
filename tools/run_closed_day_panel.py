"""One offline evaluation of a published UTC cohort, invoked by the PIT Host."""

import argparse
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
from pathlib import Path

import panel_from_pit
from vec_panel_screen import default_grid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    args = parser.parse_args()
    config = json.loads(args.policy.read_bytes())
    draws = config.get("null_draws", 0)
    _, required = panel_from_pit.full_grid_geometry(default_grid(), config["warmup_hours"])
    if config["window_days"] * 24 < required:
        parser.error("window_days cannot fit the full-grid warmup and first exit")
    end = date.fromisoformat(args.day) + timedelta(days=1)
    earliest = date.fromisoformat(config.get("history_start_utc", args.start))
    start = max(earliest, end - timedelta(days=config["window_days"]))
    out = io.StringIO()
    with redirect_stdout(out):
        panel_from_pit.main([
            "--root", args.root, "--runtime", str(args.policy.parent), "--closed-days", "--full-grid",
            "--draws", str(draws),
            "--start", start.isoformat() + "T00:00:00Z",
            "--end", end.isoformat() + "T00:00:00Z", "--symbols", *args.symbols,
            "--warmup-hours", str(config["warmup_hours"]), "--min-n", str(config["min_symbols"]),
            "--capital", str(config["capital"]), "--fee-bps", str(config["fee_bps"]),
        ])
    result = json.loads(out.getvalue())
    result["status"] = result.get("status", "SCREENED" if result.get("best") else "NO_RANKED_COORDINATE")
    result["family_null"] = {
        "planned_draws": draws,
        "state": "NOT_REQUESTED" if not draws else result.get("verdict", "NOT_SCORED"),
    }
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
