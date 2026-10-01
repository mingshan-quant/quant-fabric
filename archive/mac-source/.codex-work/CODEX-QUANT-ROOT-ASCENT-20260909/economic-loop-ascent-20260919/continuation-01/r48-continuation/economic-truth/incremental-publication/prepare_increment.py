"""Prepare an additive publication bundle locally; no network or publication."""
import argparse
import copy
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "final-publication"
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
DOC = "qf-research-recovery-20260915.md"
MANIFEST = "qf-publication-manifest-20260915.json"
R29_SHA = "7797d233cf43351d66b7aba3bd253e82a2e0fdb860eea70996684d48e67005d1"
MACHINE_BASE = {
    "revision": 645,
    "sha256": "e9be7b6fb59cfd3503ddf5c1f208a38263fa238ed3fd825948655430e4b268c9",
}
PREFIX = "<!-- quant-handoff "


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate_facts(facts, now):
    require(re.fullmatch(r"[a-z0-9-]{1,48}", facts.get("delta_id", "")), "delta_identity")
    require(facts.get("publication_requested") is True, "await_main_exact_facts")
    at = datetime.fromisoformat(facts["fact_cutoff"].replace("Z", "+00:00"))
    require(at.tzinfo is not None and at <= now, "future_or_naive_fact_cutoff")
    for key, limit in (("appendix_markdown", 12000), ("state", 1000),
                       ("preferred_successor", 1000)):
        value = facts.get(key)
        require(isinstance(value, str) and 0 < len(value) <= limit, "bounded_" + key)
    require("\n" not in facts["state"] + facts["preferred_successor"], "coordination_single_line")
    refs = facts.get("references", {})
    review = facts.get("review_status", "VERDICT_RECORDED")
    require(review in {"VERDICT_RECORDED", "BLOCKED"}, "unknown_review_status")
    if review == "BLOCKED":
        require({"deployment", "native_return", "registry_state"} <= set(refs),
                "missing_blocked_review_evidence")
    else:
        require({"deployment", "independent_verdict"} <= set(refs), "missing_deployment_or_verdict")
    for ref in refs.values():
        path = PurePosixPath(ref["path"])
        require(not path.is_absolute() and ".." not in path.parts and
                path.parts and path.parts[0] in {"03_evidence", "04_reports", "15_hub_acceptance"},
                "reference_scope")
        require(re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]), "reference_hash")
    return facts


def build(base, facts, now):
    validate_facts(facts, now)
    before = base[DOC]
    require(sha(before) == R29_SHA, "r29_byte_identity_changed")
    header, history = before.decode().split("\n", 1)
    require(header.startswith(PREFIX) and header.endswith(" -->"), "source_header")
    metadata = json.loads(header[len(PREFIX):-4])
    manifest = json.loads(base[MANIFEST])
    require(metadata["revision"] == manifest["revision"] == 29, "source_revision")
    require(len(manifest["documents"]) == 1 and
            manifest["documents"][0]["key"] == "research-recovery-20260915" and
            manifest["documents"][0]["sha256"] == R29_SHA, "manifest_identity")
    marker = "<!-- delta:" + facts["delta_id"] + " -->"
    require(marker not in history, "duplicate_delta")
    metadata["revision"] = 30
    text = (PREFIX + json.dumps(metadata, ensure_ascii=False, separators=(",", ":")) +
            " -->\n" + history + "\n\n" + marker + "\n" +
            facts["appendix_markdown"].strip() + "\n")
    require(len(text.encode()) <= 65536, "document_size")
    manifest["revision"] = 30
    manifest["documents"][0]["sha256"] = sha(text.encode())
    checkpoint = json.loads(base["checkpoint.json"])
    source = json.loads(base["source-reference.json"])
    coordination = json.loads(base["coordination.json"])
    require(checkpoint["mission"] == MISSION, "mission_identity")
    entries = {entry["role"]: entry for entry in checkpoint["entries"]}
    require(len(entries) == len(checkpoint["entries"]), "duplicate_roles")
    for role, name in (("source_record", "source-reference.json"), ("coordination", "coordination.json")):
        require(entries[role]["sha256"] == sha(base[name]), "checkpoint_binding_" + role)
    source["publication_delta"] = {
        "id": facts["delta_id"], "at": facts["fact_cutoff"],
        "references": facts["references"], "status": facts["state"],
        "review_status": facts.get("review_status", "VERDICT_RECORDED"),
        "previous_source": copy.deepcopy(entries["source_record"]),
        "economic_values_unchanged": True,
    }
    coordination.update(at=facts["fact_cutoff"], state=facts["state"],
                        preferred_successor=facts["preferred_successor"])
    coordination["previous_coordination"] = copy.deepcopy(entries["coordination"])
    coordination["publication_delta"] = copy.deepcopy(source["publication_delta"])
    coordination["readbacks"] = {"source": "PREPARED_NOT_COMMITTED",
                                 "google": "NOT_YET_PUBLISHED", "mac": "NOT_YET_MIRRORED"}
    destination = "knowledge-closure-20260921-" + facts["delta_id"]
    files = {DOC: text.encode(), MANIFEST: encoded(manifest),
             "source-reference.json": encoded(source), "coordination.json": encoded(coordination)}
    for entry in checkpoint["entries"]:
        if entry["role"] in {"source_record", "coordination"}:
            name = "source-reference.json" if entry["role"] == "source_record" else "coordination.json"
            entry.update(path=destination + "/" + name, sha256=sha(files[name]),
                         recorded_at=facts["fact_cutoff"])
    files["checkpoint.json"] = encoded(checkpoint)
    for name, raw in base.items():
        files["preimage-" + name] = raw
    files["plan.json"] = encoded({
        "status": "LOCAL_PREPARED_NOT_PUBLISHED", "mission": MISSION,
        "delta_id": facts["delta_id"], "destination": destination,
        "expected_before": {name: sha(raw) for name, raw in base.items()},
        "references_to_fresh_verify_on_hub": facts["references"],
        "machine_baseline_not_a_write_target": MACHINE_BASE,
        "history_archive_before_commit": "qf-research-recovery-20260915.r29.md",
        "execution_route": ["identity_gated_context.run", "existing_publisher_writer_and_checkpoint_lock",
                            "verify_refs_and_CAS_all_original_sources", "validate_existing_contract",
                            "existing_human_publisher", "existing_observer_knowledge_projection",
                            "existing_machine_publisher", "existing_mac_handoff_pull", "separate_readbacks"],
        "no_model_research_budget_or_runtime_code_changes": True,
        "on_cas_conflict": "STOP_RECONCILE_NO_OVERWRITE",
        "on_existing_committed_delta": "READ_EXISTING_RECEIPTS_NO_NEW_REVISION",
        "native_receipt_custody": "Read exact original bytes; do not replace hash with reserialized capture",
    })
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("facts", type=Path, help="Main's exact deployment/verdict facts; no defaults")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    names = [DOC, MANIFEST, "source-reference.json", "coordination.json", "checkpoint.json"]
    base = {name: (BASE / name).read_bytes() for name in names}
    files = build(base, json.loads(args.facts.read_bytes()), datetime.now(timezone.utc))
    # Immutable local staging; no source publication or SSH at preparation time.
    args.output.mkdir(parents=True, exist_ok=True)
    for name, raw in files.items():
        target = args.output / name
        if target.exists():
            require(target.read_bytes() == raw, "local_staging_conflict:" + name)
        else:
            with target.open("xb") as stream:
                stream.write(raw)
    print(json.dumps({"status": "LOCAL_PREPARED_NOT_PUBLISHED", "output": str(args.output),
                      "files": len(files), "network_calls": 0}))


if __name__ == "__main__":
    main()
