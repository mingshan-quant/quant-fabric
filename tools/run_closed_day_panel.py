"""One offline evaluation of a published UTC cohort, invoked by the PIT Host."""

import argparse
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import panel_from_pit
from vec_panel_screen import default_grid


def reservation_mismatch(runtime, raw):
    from continuing_plan import node_research, research_reserved_windows

    frozen = research_reserved_windows(runtime)
    if not 0 < len(raw) <= 32768:
        return "ACTIVE_RESEARCH_CONFIG_BOUND"
    with TemporaryDirectory() as directory:
        reader = Path(directory).resolve()
        (reader / "config").mkdir()
        (reader / "config/node_research.json").write_bytes(raw)
        try:
            if node_research(reader) is None:
                return "ACTIVE_RESEARCH_CONFIG_MISSING"
            active = research_reserved_windows(reader)
        except (ValueError, KeyError, TypeError):
            return "ACTIVE_RESEARCH_CONFIG_INVALID"
    # The evaluator still consumes the original frozen policy and exclusions.
    if set(frozen.values()) != set(active.values()):
        return "ACTIVE_RESEARCH_RESERVATIONS_CHANGED"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--bind-active-reservations", action="store_true")
    args = parser.parse_args()
    if args.bind_active_reservations:
        reason = reservation_mismatch(args.policy.parent, sys.stdin.buffer.read(32769))
        if reason is not None:
            print(json.dumps(dict(status="WAIT_RESEARCH_CONFIGURATION", reason=reason)))
            return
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
