#!/usr/bin/env python3
"""Hash-pinned repair for the pandas-resolution sidecar timestamp bug."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import strategy_research_frontend as frontend


CANDIDATE_ID = "bnb_open_interest_impulse_deleveraging_continuation_v1"
OLD_SNIPPET = '''        timestamp_ms = (
            pd.to_datetime(dataframe["date"], utc=True).astype("int64")
            // 1_000_000
        )
        values = timestamp_ms.map(mapping)
        series = pd.Series(values, index=dataframe.index, dtype="float64")
        if int(series.notna().sum()) == 0:
            raise ValueError(f"feature_sidecar_field_unmatched:{field}")
'''
NEW_SNIPPET = '''        parsed_dates = pd.to_datetime(dataframe["date"], utc=True)
        # Timestamp.value is always epoch nanoseconds, independent of the
        # DatetimeArray storage resolution selected by the installed pandas.
        timestamp_ms = parsed_dates.map(
            lambda value: int(pd.Timestamp(value).value // 1_000_000)
        )
        values = timestamp_ms.map(mapping)
        series = pd.Series(values, index=dataframe.index, dtype="float64")
        if int(series.notna().sum()) == 0:
            dataframe_range = (
                f"{int(timestamp_ms.min())}:{int(timestamp_ms.max())}"
                if len(timestamp_ms)
                else "empty"
            )
            sidecar_range = f"{min(mapping)}:{max(mapping)}"
            raise ValueError(
                f"feature_sidecar_field_unmatched:{field}:"
                f"dataframe_ms={dataframe_range}:sidecar_ms={sidecar_range}"
            )
'''


def repair(*, apply: bool) -> dict:
    contract_path = (
        frontend.CANDIDATES / f"{CANDIDATE_ID}.contract.json"
    )
    contract = frontend.read_json(contract_path, {})
    if not contract:
        raise ValueError("candidate_contract_missing")
    if (
        contract.get("generated_by")
        != "research_opportunity_compiler_v1"
        or not contract.get("feature_sidecars")
    ):
        raise ValueError("candidate_is_not_typed_sidecar_artifact")
    artifact_path = frontend.CANDIDATES / str(
        contract.get("artifact_file") or ""
    )
    source = artifact_path.read_text(encoding="utf-8")
    current_artifact_sha = frontend.sha256_file(artifact_path)
    pinned_artifact_sha = str(contract.get("artifact_sha256") or "")
    if NEW_SNIPPET in source and current_artifact_sha == pinned_artifact_sha:
        return {
            "status": "ALREADY_APPLIED",
            "candidate_id": CANDIDATE_ID,
            "artifact_path": str(artifact_path),
            "artifact_sha256": current_artifact_sha,
            "contract_path": str(contract_path),
            "contract_sha256": frontend.sha256_file(contract_path),
        }
    if current_artifact_sha == pinned_artifact_sha:
        if source.count(OLD_SNIPPET) != 1:
            raise ValueError("expected_legacy_timestamp_snippet_not_unique")
        updated_source = source.replace(OLD_SNIPPET, NEW_SNIPPET)
        supersedes_artifact_sha = current_artifact_sha
    elif NEW_SNIPPET in source:
        updated_source = source
        supersedes_artifact_sha = pinned_artifact_sha
    else:
        raise ValueError("unpinned_artifact_hash_drift")
    updated_bytes = frontend.canonical_source(updated_source)
    new_artifact_sha = frontend.sha256_bytes(updated_bytes)
    with frontend.tempfile.TemporaryDirectory(
        prefix="qf-sidecar-timestamp-repair-"
    ) as raw:
        staged = Path(raw) / artifact_path.name
        staged.write_bytes(updated_bytes)
        validation = frontend.load_check(
            staged, str(contract.get("strategy_class") or "")
        )
    if not validation.get("passed"):
        raise ValueError(
            "repaired_artifact_load_check_failed:"
            + json.dumps(validation, sort_keys=True)
        )
    old_contract_sha = frontend.sha256_file(contract_path)
    lifecycle = contract.get("artifact_lifecycle")
    lifecycle = dict(lifecycle) if isinstance(lifecycle, dict) else {}
    updated_contract = {
        **contract,
        "artifact_sha256": new_artifact_sha,
        "artifact_revision": int(contract.get("artifact_revision") or 1) + 1,
        "supersedes_artifact_sha256": supersedes_artifact_sha,
        "artifact_compatibility_revision_reason": (
            "pandas_timestamp_resolution_independent_epoch_ms"
        ),
        "execution_contract_revision": int(
            contract.get("execution_contract_revision") or 1
        )
        + 1,
        "supersedes_contract_sha256": old_contract_sha,
        "artifact_lifecycle": {
            **lifecycle,
            "state": "VALIDATED",
            "artifact_sha256": new_artifact_sha,
            "validated_at": frontend.now_iso(),
            "validator": "sidecar_timestamp_artifact_repair_v1",
        },
    }
    result = {
        "status": "DRY_RUN_READY" if not apply else "APPLIED",
        "candidate_id": CANDIDATE_ID,
        "artifact_path": str(artifact_path),
        "supersedes_artifact_sha256": supersedes_artifact_sha,
        "artifact_sha256": new_artifact_sha,
        "contract_path": str(contract_path),
        "supersedes_contract_sha256": old_contract_sha,
        "contract_sha256": frontend.stable_hash(updated_contract),
        "validation": validation,
        "semantic_lineage_sha256": contract.get(
            "semantic_lineage_sha256"
        ),
        "economic_mechanism_unchanged": True,
        "research_only": True,
        "live_forbidden": True,
    }
    if not apply:
        return result
    frontend.atomic_bytes(artifact_path, updated_bytes)
    frontend.atomic_json(contract_path, updated_contract)
    result["contract_sha256"] = frontend.sha256_file(contract_path)
    timestamp = frontend.now_iso()
    frontend.append_jsonl(frontend.RECEIPTS, {
        "event": "strategy_artifact_compatibility_revision",
        "timestamp": timestamp,
        **result,
    })
    frontend.append_jsonl(frontend.SELF_AUDIT, {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "action_id": f"sidecar-timestamp-{new_artifact_sha[:16]}",
        "action_type": "pandas_timestamp_resolution_compatibility_repair",
        **result,
    })
    frontend.append_jsonl(frontend.FAILURES, {
        "event": "failure_pattern_observed",
        "timestamp": timestamp,
        "pattern_id": "sidecar_timestamp_storage_resolution_mismatch",
        "classification": "ENGINEERING_IMPLEMENTATION_FAILURE",
        "source_failure": "feature_sidecar_field_unmatched",
        "root_cause": (
            "DatetimeArray astype(int64) was treated as nanoseconds even "
            "when the installed pandas selected another storage resolution."
        ),
        "immunity_rule": (
            "Convert pandas timestamps through Timestamp.value before "
            "matching epoch-millisecond sidecar keys."
        ),
        "artifact_sha256": new_artifact_sha,
        "live_forbidden": True,
    })
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(
        repair(apply=args.apply),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
