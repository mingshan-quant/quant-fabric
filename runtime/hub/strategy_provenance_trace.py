#!/usr/bin/env python3
"""Strategy provenance tracer (read-only).

Given a candidate_id (or a substring), emit the recorded chain:

    authored alpha (idea)  ->  local proposal  ->  candidate identity  ->  artifact  ->  real backtests  ->  cost-after evaluation

Purpose (SOP-2.14.4 s4): research provenance must distinguish EXTERNAL literature/code,
MODEL proposal, HUMAN conception and LOCAL TEMPLATE derivation, and must bind the
available source, version/time, generation or transform, the actual data used and the
evaluation outcome to the existing candidate record. Where a source is not recorded,
say so explicitly instead of inventing one.

Read-only: it never writes governed records.
Usage:  python3 strategy_provenance_trace.py <candidate_id_substring> [--json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REGISTRY = ROOT / "09_configs/schemas/research_mechanism_registry_v1.json"
CANDIDATE_STATE = ROOT / "14_ledgers/strategy_family_candidate_state.json"
PROPOSALS = ROOT / "14_ledgers/strategy_family_proposals.jsonl"
TASKS = ROOT / "14_ledgers/tasks.jsonl"
TASK_TAIL_BYTES = 30_000_000


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def read_jsonl(path: Path, tail_bytes: int | None = None) -> list[dict]:
    rows: list[dict] = []
    try:
        with path.open("rb") as handle:
            if tail_bytes:
                handle.seek(max(0, path.stat().st_size - tail_bytes))
            blob = handle.read().decode("utf-8", "replace")
    except Exception:
        return rows
    for line in blob.splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except Exception:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def artifact_alpha_profile(candidate: dict) -> str:
    """The ALPHA_PROFILE the materialized artifact declares (read-only, bounded read)."""
    path = Path(str(candidate.get("artifact_path") or ""))
    if not path.is_file():
        return ""
    try:
        head = path.read_bytes()[:4096].decode("utf-8", "replace")
    except Exception:
        return ""
    marker = "ALPHA_PROFILE"
    for line in head.splitlines():
        if marker in line and "=" in line:
            return line.split("=", 1)[1].strip().strip("'\"").strip()
    return ""


def authored_alpha(candidate: dict) -> dict:
    """The registry alpha named by the candidate's artifact profiles, if any."""
    alpha_profile = str(candidate.get("alpha_profile") or "").strip() or artifact_alpha_profile(candidate)
    alpha_key = alpha_profile or str(candidate.get("artifact_file") or "")
    reg = read_json(REGISTRY)
    alphas = reg.get("alphas") or {}
    for name, body in alphas.items():
        if alpha_profile and name == alpha_profile:
            return {"alpha": name, "recorded": True, "source_fields": {
                key: body.get(key) for key in
                ("grammar_version", "parent_alphas", "origin_assets",
                 "knowledge_cutoff", "information_gain_score", "strategy_class")
            }, "economic_mechanism": body.get("economic_mechanism"),
               "hypothesis": body.get("hypothesis")}
        if not alpha_profile and alpha_key:
            blob = json.dumps(body, ensure_ascii=False)
            if alpha_key and alpha_key.lower().replace(".py", "") in blob.lower():
                return {"alpha": name, "recorded": True}
    return {"alpha": None, "recorded": False,
            "note": "the candidate record does not name a registry alpha profile"}


def proposals_for(candidate_id: str) -> list[dict]:
    out = []
    for row in read_jsonl(PROPOSALS):
        blob = json.dumps(row, ensure_ascii=False)
        if candidate_id and candidate_id in blob:
            out.append({key: row.get(key) for key in
                        ("candidate_id", "generated_by", "created_at",
                         "generated_at", "source", "source_kind", "origin")
                        if key in row})
    return out


def backtests_for(candidate_id: str) -> list[dict]:
    latest: dict[str, dict] = {}
    order: list[str] = []
    for row in read_jsonl(TASKS, TASK_TAIL_BYTES):
        params = row.get("params") or {}
        if str(params.get("candidate_id") or "") != candidate_id:
            continue
        if not str(row.get("task_type") or "").startswith("freqtrade"):
            continue
        task_id = str(row.get("task_id"))
        if task_id not in latest:
            order.append(task_id)
        latest[task_id] = {
            "task_id": task_id,
            "task_type": row.get("task_type"),
            "latest_status": row.get("status"),
            "created_at": row.get("ts") or row.get("created_at"),
            "strategy_artifact_id": params.get("strategy_artifact_id"),
        }
    return sorted((latest[t] for t in order), key=lambda r: str(r.get("created_at")))


def trace(needle: str) -> dict:
    state = read_json(CANDIDATE_STATE)
    candidates = state.get("candidates") or []
    hit = next((c for c in candidates if needle in str(c.get("candidate_id") or "")), None)
    if hit is None:
        return {"error": "candidate_not_found", "needle": needle,
                "candidate_count": len(candidates)}
    cid = str(hit.get("candidate_id"))
    basis = hit.get("asset_replication_identity_basis") or {}
    return {
        "candidate_id": cid,
        "1_idea_or_external_source": authored_alpha(hit),
        "1b_recorded_external_source": {
            "registry_records_a_source": bool(
                (authored_alpha(hit).get("source_fields") or {}).get("knowledge_cutoff")
                or (authored_alpha(hit).get("source_fields") or {}).get("parent_alphas")
            ),
            "note": "a null knowledge_cutoff/parent_alphas means the IDEA's external "
                    "origin is not recorded; market-data provenance is a different fact",
        },
        "2_local_rule_or_model_proposal": {
            "asset_transfer_schema": basis.get("schema_version"),
            "origin_asset": basis.get("origin_asset"),
            "origin_candidate_id": basis.get("origin_candidate_id"),
            "family_signature": basis.get("family_signature"),
            "derived": hit.get("asset_replication_identity_derived"),
            "proposals": proposals_for(cid),
            "kind": "LOCAL_TEMPLATE_DERIVATION" if basis else "UNRECORDED",
        },
        "3_candidate": {
            "candidate_stage": hit.get("candidate_stage"),
            "contract_sha256": hit.get("contract_sha256_actual"),
            "builder_translation_contract": hit.get("builder_translation_contract"),
            "baseline_lineage_sha256": hit.get("baseline_lineage_sha256"),
            "cost_model": hit.get("cost_model"),
        },
        "4_artifact": {
            "artifact_file": hit.get("artifact_file"),
            "artifact_path": hit.get("artifact_path"),
            "artifact_sha256": hit.get("artifact_sha256"),
            "lifecycle": hit.get("artifact_lifecycle"),
        },
        "5_real_backtests": backtests_for(cid),
        "6_cost_after_evaluation": {
            "note": "cost-after results live in 04_reports/*R*.json and the signed "
                    "acceptance record; this tracer does not restate them",
        },
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    needle = argv[1]
    result = trace(needle)
    if "--json" in argv or True:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if "error" not in result else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
