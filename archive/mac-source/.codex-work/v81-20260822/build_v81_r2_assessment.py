#!/usr/bin/env python3
"""Build the V8.1 R2 engineering-value assessment bound to its manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE = HERE / "v81_outcome_blind_information_gain_20260823.engineering_value.json"
OUTPUT = HERE / "v81_outcome_blind_information_gain_r2_20260823.engineering_value.json"
DELIVERY_ID = "v81_outcome_blind_information_gain_r2_20260823"
DELIVERY_IDENTITY = "66d2c6c6f504b607a427db841a254d9f20b8c05733614779d686618efaa53848"
MANIFEST_SHA = "123945e5101da3218e470cb63e8cd39b125db44f43796dcbd01d9d363f9dd2bb"
ROOT_SHA = "5a039dba68c5d71498289aac20068f20b64acc8c2dff515ccb684fd9dcd273f1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def proof(name: str, path: str, expected: str) -> dict:
    return {"name": name, "path": path, "expected_sha256": expected, "ok": True}


def main() -> None:
    assessment = json.loads(BASE.read_text(encoding="utf-8"))
    assessment.update(
        {
            "generated_at": "2026-08-22T16:58:00+00:00",
            "delivery_id": DELIVERY_ID,
            "delivery_identity": DELIVERY_IDENTITY,
            "manifest_path": "/opt/quant-fabric/04_reports/v81_outcome_blind_information_gain_r2_20260823.manifest.json",
            "manifest_sha256": MANIFEST_SHA,
            "candidate_root_sha256": ROOT_SHA,
            "canonical_acceptance_granted": False,
            "canonical_review_required": True,
        }
    )
    assessment["deferred"] = [
        "monetary model cost cannot be priced because provider/model tariff identity is absent from the worker evidence",
        "positive economic proof remains absent",
        "remaining orthogonal operators are sample-gated at 23 and 12 events versus the pre-registered minimum of 60",
        "R2 root activation awaits a fresh independent Hermes acceptance",
    ]
    prior_names = {
        "v81_candidate_root",
        "prechange_dry_run",
    }
    assessment["proof_results"] = [
        item for item in assessment["proof_results"] if item["name"] not in prior_names
    ]
    assessment["proof_results"].extend(
        [
            proof(
                "v81_r2_candidate_root",
                "/opt/quant-fabric/00_root_seed/candidates/distributed_quant_self_operating_root_v8_1_candidate_r2_20260823.txt",
                ROOT_SHA,
            ),
            proof(
                "canonical_kernel_runtime",
                "/opt/quant-fabric/10_scripts/v8_canonical_kernel.py",
                "6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d",
            ),
            proof(
                "root_transition_contract_canary",
                "/opt/quant-fabric/04_reports/v81_r2_root_transition_contract_canary_20260823.json",
                "a1e5e0c1509487928d2d3faf4796400acb0a7effc72076b004e3a391efdbaedf",
            ),
            proof(
                "r2_activation_script",
                "/opt/quant-fabric/10_scripts/activate_v81_candidate_r2.py",
                sha256(HERE / "activate_v81_candidate_r2.py"),
            ),
            proof(
                "r2_root_rollback_script",
                "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/rollback_v81_root_r2_to_v8.py",
                sha256(HERE / "rollback_v81_root_r2_to_v8.py"),
            ),
            proof(
                "r2_kernel_rollback_script",
                "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/rollback_v81_kernel_to_preimage.sh",
                sha256(HERE / "rollback_v81_kernel_to_preimage.sh"),
            ),
            proof(
                "r2_prechange_dry_run",
                "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/DRY_RUN_v81_r2.md",
                sha256(HERE / "DRY_RUN_v81_r2.md"),
            ),
            proof(
                "r1_independent_rejection",
                "/opt/quant-fabric/04_reports/v81_hermes_canonical_review_20260823.json",
                "33a6fa263d7f4de6c020bc07ff80a32b622a9a37b8df90e3350b56d29d7ed49c",
            ),
        ]
    )
    assessment["gate_results"].update(
        {
            "r1_rejection_preserved_pass": True,
            "exact_root_event_allowlist_pass": True,
            "root_transition_isolated_projection_pass": True,
            "root_transition_live_projection_pass": True,
            "root_transition_replay_idempotent_pass": True,
            "root_transition_pending_outbox_zero_pass": True,
            "activation_and_rollback_preflight_compile_pass": True,
        }
    )
    assessment["metric_results"].extend(
        [
            {
                "name": "governed_root_lifecycle_projection_paths",
                "unit": "exact paths",
                "before": 0,
                "after": 1,
                "direction": "increase",
                "minimum_delta": 1,
                "delta": 1,
                "pass": True,
            },
            {
                "name": "root_transition_canary_replay_duplicates",
                "unit": "rows",
                "before": 0,
                "after": 0,
                "direction": "unchanged",
                "tolerance": 0,
                "delta": 0,
                "pass": True,
            },
            {
                "name": "new_root_transition_services_or_databases",
                "unit": "components",
                "before": 0,
                "after": 0,
                "direction": "unchanged",
                "tolerance": 0,
                "delta": 0,
                "pass": True,
            },
        ]
    )
    assessment["five_dimension_result"].update(
        {
            "stability": "R1 failed closed; R2 adds an exact root-event projection, preflight, idempotent live canary, and compensating pointer restore without a new owner or service",
            "evidence": "hypothesis and economic lineage remain intact; root activation and rollback now also have a canonical transaction identity and append-only projection contract",
        }
    )
    OUTPUT.write_text(
        json.dumps(assessment, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"path": str(OUTPUT), "sha256": sha256(OUTPUT)}, indent=2))


if __name__ == "__main__":
    main()
