"""One offline evaluation of a published UTC cohort, invoked by the PIT Host."""

import argparse
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
from pathlib import Path

import panel_from_pit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    args = parser.parse_args()
    config = json.loads(args.policy.read_bytes())
    end = date.fromisoformat(args.day) + timedelta(days=1)
    start = max(date.fromisoformat(args.start), end - timedelta(days=config["window_days"]))
    out = io.StringIO()
    with redirect_stdout(out):
        panel_from_pit.main([
            "--root", args.root, "--runtime", str(args.policy.parent), "--closed-days",
            "--start", start.isoformat() + "T00:00:00Z",
            "--end", end.isoformat() + "T00:00:00Z", "--symbols", *args.symbols,
            "--warmup-hours", str(config["warmup_hours"]), "--min-n", str(config["min_symbols"]),
            "--capital", str(config["capital"]), "--fee-bps", str(config["fee_bps"]),
        ])
    result = json.loads(out.getvalue())
    result["status"] = result.get("status", "SCREENED" if result.get("best") else "NO_RANKED_COORDINATE")
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
