"""Isolated synthetic check of frozen generator counting; no production IO."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

base = Path(__file__).resolve().parent
source = base / "supply_generator_source.py"
spec = importlib.util.spec_from_file_location("r54_frozen_generator", source)
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)
campaign = G.example_spec()
campaign["families"][0]["parameter_grid"]["lookback"] = ["6h", "360m", "1d"]
universe = {
    "schema": "pit_universe/v1", "source_kind": "historical_events", "coverage": "complete",
    "snapshot_sha256": "c" * 64,
    "events": [dict(symbol=symbol, exchange="binance_usdm", market="perpetual", quote="USDT",
                    known_at="2026-08-01T00:00:00Z", effective_at="2026-08-01T00:00:00Z", eligible=True)
               for symbol in ("BTCUSDT", "ETHUSDT")],
}
first = G.generate_page(campaign, universe, [], limit=100)
history = [dict(trial_id=row["trial_id"], status="FAILED") for row in first["candidates"]]
renamed = copy.deepcopy(campaign)
renamed["campaign_id"] = "different-label"
renamed["families"][0]["family_id"] = "different-label"
second = G.generate_page(renamed, universe, history, limit=100)
result = {
    "scope": "SYNTHETIC_NO_MARKET_RESULT_NO_REGISTRATION",
    "frozen_git_commit": "25b0892a8f83fc2995da01687f7d5190e7de3a33",
    "source_git_blob_sha1": hashlib.sha1(b"blob " + str(source.stat().st_size).encode() + b"\0" + source.read_bytes()).hexdigest(),
    "raw_grid": ["6h", "360m", "1d"],
    "symbols": 2,
    "first": {k: first[k] for k in ("space_size", "counts", "registration_status", "evaluation_status")},
    "renamed_after_failed_history": {k: second[k] for k in ("space_size", "counts", "registration_status", "evaluation_status")},
    "interpretation": "6 theoretical coordinates -> 4 distinct proposals, 0 READY; renamed failed history -> 0 new proposals",
}
assert first["space_size"] == 6 and first["counts"]["emitted"] == 4
assert first["counts"]["duplicate_reused"] == 2 and first["counts"]["registered_unique"] == 0
assert second["counts"]["emitted"] == 0 and second["counts"]["duplicate_reused"] == 6
(base / "supply_probe_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(result, ensure_ascii=False, indent=2))
