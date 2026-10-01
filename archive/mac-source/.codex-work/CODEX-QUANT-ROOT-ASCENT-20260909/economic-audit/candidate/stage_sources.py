#!/usr/bin/env python3
"""One-time exact source copies for a local-only candidate; never deploy."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
MISSION = AUDIT.parent
sources = {
    "evidence_index_bnb_min_backtest_absorber.py": AUDIT / "source/evidence_index_bnb_min_backtest_absorber.py",
    "research_program_controller.py": MISSION / "candidate/research_program_controller.py",
    "local_worker_client.py": MISSION / "worker-candidate/local_worker_client.py",
}
rows = []
for name, source in sources.items():
    raw = source.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    for directory in ("base", "patched"):
        target = HERE / directory / name
        if target.exists():
            raise SystemExit("Refusing to replace an existing candidate: " + str(target))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    rows.append({"name": name, "source": str(source), "base_sha256": sha})
(HERE / "base_manifest.json").write_text(json.dumps({"sources": rows,
    "hub_absorber_sha_readonly_verified": "76ab32a1235f29fcd16d374caed3428d4b76fcd6ceec7f31446c7c5890223d4e",
    "controller_source": "Main Builder local candidate; absent on Hub at staging",
    "worker_source": "Main Builder cashflow-integrated candidate; VERSION custody remains Main",
    "formal_acceptance": False}, indent=2) + "\n")
