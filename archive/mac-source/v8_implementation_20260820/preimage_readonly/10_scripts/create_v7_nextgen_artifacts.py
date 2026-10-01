#!/usr/bin/env python3
"""Create auditable delivery metadata without rewriting append-only ledgers."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


BACKUP = Path("/opt/quant-fabric/08_backups/CODEX-V7-NEXTGEN-20260817T045200Z")
LATEST_PATCH_BACKUP = Path("/opt/quant-fabric/08_backups/CODEX-SEMIVARIANCE-TOPOLOGY-DATA-WAIT-20260817T053422Z")
SLEEP_WAKE_TIMER_BACKUP = Path("/opt/quant-fabric/08_backups/CODEX-SLEEP-WAKE-TIMER-20260817T054300Z")
SLEEP_WAKE_POST_ACTIVATION = SLEEP_WAKE_TIMER_BACKUP / "post_activation.json"
TASK_RETIREMENT_BACKUP = Path("/opt/quant-fabric/08_backups/CODEX-TASK-RETIREMENT-STATE-20260817T055200Z")
TOPOLOGY_MANIFEST_CHECK_BACKUP = Path("/opt/quant-fabric/08_backups/CODEX-ACTIVE-TOPOLOGY-MANIFEST-CHECK-20260817T055800Z")
REPORT = Path("/opt/quant-fabric/04_reports")
HANDOFF = REPORT / "LOCAL01_CODEBUDDY_HANDOFF_V0202_20260817.md"
TASK_ID = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260817-045423"


def sha(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def tail_task_state() -> dict:
    path = Path("/opt/quant-fabric/14_ledgers/tasks.jsonl")
    last = {}
    if not path.exists():
        return last
    with path.open(errors="replace") as f:
        for line in f:
            if TASK_ID not in line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("event") == "task_lifecycle":
                last = {
                    key: row.get(key)
                    for key in (
                        "task_id", "timestamp", "status", "claimed_by",
                        "claim_id", "result_path", "evidence_path",
                        "failure_reason", "lease_expires_at",
                    )
                }
    return last


def write_rollback() -> None:
    target = BACKUP / "rollback_v7_nextgen.sh"
    target.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
BASE=/opt/quant-fabric/08_backups/CODEX-V7-NEXTGEN-20260817T045200Z/preimage
ALLOW_DERIVED_STATE_RESTORE=0
if [[ ${1:-} == --restore-derived-state ]]; then ALLOW_DERIVED_STATE_RESTORE=1; fi
if [[ $EUID -ne 0 ]]; then echo 'root required' >&2; exit 2; fi

# Restore code only by default. Append-only tasks/results/evidence are never rewritten.
for rel in \
  10_scripts/research_opportunity_compiler.py \
  10_scripts/hypothesis_execution_gate.py \
  10_scripts/strategy_family_proposer.py \
  10_scripts/strategy_research_frontend.py; do
  install -m 0755 "$BASE/$rel" "/opt/quant-fabric/$rel"
done

if [[ $ALLOW_DERIVED_STATE_RESTORE -eq 1 ]]; then
  for rel in \
    11_packages/strategy_family_candidates/bnb_flow_oi_deleveraging_exhaustion_reversal_v1.contract.json \
    11_packages/strategy_family_candidates/strategy_family_recipe_catalog.json \
    14_ledgers/strategy_artifact_registry.json \
    14_ledgers/strategy_family_candidate_state.json \
    14_ledgers/strategy_research_frontend_state.json \
    14_ledgers/research_opportunity_compiler_state.json \
    14_ledgers/strategy_hypothesis_supply_state.json; do
    install -m 0644 "$BASE/$rel" "/opt/quant-fabric/$rel"
  done
fi

echo 'rollback code restored; append-only ledgers untouched'
""",
        encoding="utf-8",
    )
    target.chmod(0o755)


def main() -> None:
    BACKUP.mkdir(parents=True, exist_ok=True)
    write_rollback()
    tracked = [
        Path("/opt/quant-fabric/10_scripts/research_opportunity_compiler.py"),
        Path("/opt/quant-fabric/10_scripts/hypothesis_execution_gate.py"),
        Path("/opt/quant-fabric/10_scripts/autonomy_sleep_wake.py"),
        Path("/opt/quant-fabric/10_scripts/task_lifecycle_closure_audit.py"),
        Path("/opt/quant-fabric/09_configs/hermes/scripts/manifest_version_check.py"),
        Path("/opt/quant-fabric/10_scripts/strategy_family_candidate_engine.py"),
        Path("/opt/quant-fabric/10_scripts/strategy_family_proposer.py"),
        Path("/opt/quant-fabric/10_scripts/strategy_research_frontend.py"),
        Path("/opt/quant-fabric/11_packages/strategy_family_candidates/bnb_flow_oi_deleveraging_exhaustion_reversal_v1.contract.json"),
        Path("/opt/quant-fabric/11_packages/strategy_family_candidates/bnb_semivariance_shock_reversal_v1.contract.json"),
        Path("/opt/quant-fabric/14_ledgers/strategy_artifact_registry.json"),
        Path("/opt/quant-fabric/14_ledgers/strategy_family_candidate_state.json"),
        Path("/opt/quant-fabric/14_ledgers/strategy_research_frontend_state.json"),
        Path("/opt/quant-fabric/14_ledgers/research_opportunity_compiler_state.json"),
        Path("/opt/quant-fabric/14_ledgers/strategy_hypothesis_supply_state.json"),
        HANDOFF,
        Path("/opt/quant-fabric/08_backups/CODEX-HUB-SLIM-20260817T050100Z/cleanup_result.json"),
        LATEST_PATCH_BACKUP / "DRY_RUN.json",
        LATEST_PATCH_BACKUP / "preimage.json",
        LATEST_PATCH_BACKUP / "rollback_topology_data_wait.sh",
        Path("/etc/systemd/system/quant-fabric-autonomy-sleep-wake.service"),
        Path("/etc/systemd/system/quant-fabric-autonomy-sleep-wake.timer"),
        SLEEP_WAKE_TIMER_BACKUP / "DRY_RUN.json",
        SLEEP_WAKE_TIMER_BACKUP / "preimage.json",
        SLEEP_WAKE_TIMER_BACKUP / "rollback_sleep_wake_timer.sh",
        SLEEP_WAKE_POST_ACTIVATION,
        TASK_RETIREMENT_BACKUP / "DRY_RUN.json",
        TASK_RETIREMENT_BACKUP / "SHA256SUMS.before",
        TASK_RETIREMENT_BACKUP / "rollback_task_retirement_state.sh",
        TASK_RETIREMENT_BACKUP / "preimage" / "autonomy_sleep_wake.py",
        TASK_RETIREMENT_BACKUP / "preimage" / "task_lifecycle_closure_audit.py",
        TOPOLOGY_MANIFEST_CHECK_BACKUP / "DRY_RUN.json",
        TOPOLOGY_MANIFEST_CHECK_BACKUP / "SHA256SUMS.before",
        TOPOLOGY_MANIFEST_CHECK_BACKUP / "rollback_manifest_check_topology.sh",
        TOPOLOGY_MANIFEST_CHECK_BACKUP / "preimage" / "manifest_version_check.py",
    ]
    files = [{"path": str(p), "exists": p.exists(), "sha256": sha(p), "size": p.stat().st_size if p.exists() else None} for p in tracked]
    payload = {
        "schema": "codex_v7_nextgen_delivery_manifest_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "active_root": "/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt",
        "active_root_revision": "V7.0-R2-20260714",
        "active_root_sha256": "af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b",
        "active_topology": ["cloud-hub-01", "local-01"],
        "retired_topology": ["local-02"],
        "official": {
            "hermes": {"version": "0.20.2", "tag": "v2026.8.16", "commit": "df4b65147d7ddd74dd449f9067aabbca5aef0ec7"},
            "freqtrade": {"version": "2026.7", "tag": "2026.7", "commit": "52bc96f4480b1a0da6a9b455bd00b17fbb6786a5"},
        },
        "worker_desired": {
            "version": "V1.1.23.50",
            "package_sha256": "91ba8803f583e36043b3b1605f7adbcde38571571d3fdd1431488d4651449ac1",
            "runtime_source_sha256": "fbc61977d1af4dc5f5ea481b9c9583d61e1d4317f5101a2e964a7c1e81fc01c4",
            "manifest_identity_sha256": "29ca6c61119b8906bbb9ce812c5293c9e4ecdea1f9902e9dc7d559416bb69ca0",
            "capability_count": 128,
        },
        "natural_canary": tail_task_state(),
        "trading_gates": {"verified_positive": 0, "forward_candidate": 0, "live_small": "NOT_READY"},
        "files": files,
        "rollback": str(BACKUP / "rollback_v7_nextgen.sh"),
        "latest_patch_rollback": str(LATEST_PATCH_BACKUP / "rollback_topology_data_wait.sh"),
        "latest_patch_preimage": str(LATEST_PATCH_BACKUP / "preimage.json"),
        "sleep_wake_timer_rollback": str(SLEEP_WAKE_TIMER_BACKUP / "rollback_sleep_wake_timer.sh"),
        "sleep_wake_post_activation": str(SLEEP_WAKE_POST_ACTIVATION),
        "task_retirement_state_rollback": str(TASK_RETIREMENT_BACKUP / "rollback_task_retirement_state.sh"),
        "task_retirement_state_preimage": str(TASK_RETIREMENT_BACKUP / "preimage"),
        "topology_manifest_check_rollback": str(TOPOLOGY_MANIFEST_CHECK_BACKUP / "rollback_manifest_check_topology.sh"),
        "preimage": str(BACKUP / "preimage.json"),
        "append_only_untouched": True,
    }
    manifest = BACKUP / "manifest.json"
    manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sums = BACKUP / "SHA256SUMS"
    with sums.open("w", encoding="utf-8") as f:
        for p in [manifest, BACKUP / "rollback_v7_nextgen.sh", HANDOFF, BACKUP / "cleanup_result.json"]:
            if p.exists():
                f.write(f"{sha(p)}  {p}\n")
    print(json.dumps({"manifest": str(manifest), "manifest_sha256": sha(manifest), "sha256sums": str(sums), "rollback": str(BACKUP / "rollback_v7_nextgen.sh"), "natural_canary": payload["natural_canary"]}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
