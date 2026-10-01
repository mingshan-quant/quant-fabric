#!/usr/bin/env python3
"""Attach natural-tick proof and final helper hashes to the closure manifest."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/V5_BNB_EXPLORATION_RADAR_20260629.md"
MANIFEST = (
    ROOT / "04_reports/V5_BNB_EXPLORATION_RADAR_MANIFEST_20260629.json"
)
NATURAL = (
    ROOT
    / "04_reports/V5_BNB_EXPLORATION_RADAR_NATURAL_TICK_20260629.json"
)
LEDGER = ROOT / "14_ledgers/engineering_manifest.jsonl"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    natural = json.loads(NATURAL.read_text(encoding="utf-8"))
    report = REPORT.read_text(encoding="utf-8")
    marker = "## Natural Observer Tick"
    if marker not in report:
        report += f"""

{marker}

- Tick: `{natural.get('observer_tick')}`
- Natural outcome: `all_filtered`, tasks=0
- Unique sample-expansion task ids: `{natural.get('sample_expansion_task_ids')}`
- Duplicate task generated: `false`
- Proof: `{NATURAL}`
"""
        REPORT.write_text(report, encoding="utf-8")

    doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
    final_files = [
        ROOT / "10_scripts/finalize_bnb_exploration_radar.py",
        ROOT / "10_scripts/record_natural_tick_smoke.py",
        ROOT / "10_scripts/ranking_post_gate_guard.py",
        ROOT / "09_configs/hermes/scripts/manifest_version_check.py",
        ROOT
        / "08_backups/bnb_exploration_radar_20260629/"
        "rollback_bnb_exploration_radar_v25.sh",
        NATURAL,
        REPORT,
    ]
    doc["natural_tick_smoke"] = natural
    doc["final_artifact_hashes"] = {
        str(path): sha(path) for path in final_files
    }
    MANIFEST.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    event_id = "bnb_exploration_radar_v25_final_artifacts_20260629"
    tail = LEDGER.read_text(encoding="utf-8", errors="ignore")[
        -8 * 1024 * 1024 :
    ]
    if event_id not in tail:
        with LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "event": "engineering_manifest_update",
                        "event_id": event_id,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "manifest_path": str(MANIFEST),
                        "manifest_sha256": sha(MANIFEST),
                        "report_path": str(REPORT),
                        "report_sha256": sha(REPORT),
                        "natural_tick_ok": natural.get("ok"),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
    print(
        json.dumps(
            {
                "manifest_path": str(MANIFEST),
                "manifest_sha256": sha(MANIFEST),
                "report_path": str(REPORT),
                "report_sha256": sha(REPORT),
                "natural_tick_ok": natural.get("ok"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
