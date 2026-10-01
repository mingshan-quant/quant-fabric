"""Local-only integration fixture over retained real template/data bytes.

Allocation references below are inert fixture identities, NOT authority grants.
No fixture may be published or dispatched. Caller must supply real policy refs.
"""
import json
from pathlib import Path

from artifact_rebind_template import digest, sha

HERE = Path(__file__).resolve().parent
BATCH = HERE.parents[1]


def pinned(path):
    return {"path": str(path), "sha256": sha(path.read_bytes())}


def inputs():
    package = BATCH / "research-input/correction-r1/package"
    relative = "11_packages/research_programs/economic-loop-btc-turnover-20260919"
    task_path = package / relative / "throttle12.identity-r1.task.json"
    task = json.loads(task_path.read_bytes())
    p = task["params"]
    artifact = p["research_input_artifact"]
    template = {
        "task": pinned(task_path),
        "contract": pinned(package / relative / (p["candidate_id"]+".contract.json")),
        "artifact_manifest": pinned(package / "11_packages/research_artifacts" / artifact["manifest_url"].rsplit("/",1)[1]),
        "artifact_bundle": pinned(package / "11_packages/research_artifacts" / artifact["bundle_url"].rsplit("/",1)[1]),
        "metadata_bundle": pinned(package / "11_packages" / p["deterministic_validator_metadata"]["bundle_filename"]),
        "metadata_registry": pinned(BATCH / "research-input/metadata-registry-entries.json"),
        "dsl_source": pinned(HERE.parent / "source/10_scripts/deterministic_hypothesis_dsl.py"),
    }
    worker = json.loads((HERE.parent / "initial-p0.json").read_bytes())["worker"]
    identity = {"version":worker["worker_version"], "source_hash":worker["runtime_source_hash"],
                "package_hash":worker["package_hash"], "manifest_identity_hash":worker["manifest_identity_hash"]}
    policy = {
        "created_at":"2026-09-19T20:00:00Z", "expires_at":"2026-09-20T20:00:00Z",
        "program_id":"fixture-only-materializer", "owner_contract":"FIXTURE_NOT_AUTHORITY",
        "batch_id":"FIXTURE_NO_EXECUTION", "research_root":"/opt/quant-fabric",
        "budget":{"max_task_seconds":1800}, "worker_identity":identity,
        "owner_allocation":{"path":"11_packages/fixtures/not-a-real-allocation.json", "sha256":"0"*64},
        "mission_source":{"path":"04_reports/fixtures/not-an-owner-mission.md", "sha256":"0"*64},
        "review_consumer":"fixture only; never published",
        "risk_limits":{"max_loss_fraction":0.1, "max_roi_fraction":0.2,
                       "max_roi_minutes":4320, "max_lookback_bars":240},
    }
    parent = {k:p[k] for k in ("semantic_lineage_sha256", "mechanism_lineage_id",
        "mechanism_family_lineage_sha256", "parent_lineage")}
    parent["parent_candidate_ids"] = [p["candidate_id"]]
    parent["evidence_refs"] = [{"path":"04_reports/fixtures/inert-parent-evidence.json", "sha256":"0"*64}]
    contract = {"schema_version":"deterministic_hypothesis_dsl_v1", "research_only":True,
        "live_forbidden":True, "deploy_forbidden":True, "dry_run_forbidden":True,
        "timeframe":"1h", "startup_candle_count":240, "can_short":True, "runtime_inputs":{},
        "features":[{"name":"prior_return", "source":{"kind":"candle", "column":"close", "lag_buckets":1},
                     "transforms":[{"op":"pct_change", "periods":12}]}],
        "signals":{"enter_long":{"op":"gt", "feature":"prior_return", "value":0.01},
                   "exit_long":{"op":"lt", "feature":"prior_return", "value":0},
                   "enter_short":None, "exit_short":None},
        "risk":{"stoploss":-0.05, "minimal_roi":{"0":0.05}}}
    proposal = {"execution_contract":contract, "execution_key":digest(contract),
        "experiment_kind":"MECHANISM_IMPROVEMENT", "fresh_reason":"Synthetic integration fixture, not a proposed real economic experiment.",
        "parent_lineage":parent["parent_lineage"], "information_source":"retained OHLCV",
        "mechanism_relation":"fixture causal lagged relation", "mechanism":"fixture_relation",
        "hypothesis":"Fixture verifies plumbing only; no economic hypothesis is admitted.",
        "falsifiers":["Negative development net result is not promoted."], "uncertainty":"NOT_ECONOMIC_EVIDENCE",
        "abstain":False, "independent_mechanism_increment":False,
        "sample_class":"DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"}
    return proposal, template, policy, parent
