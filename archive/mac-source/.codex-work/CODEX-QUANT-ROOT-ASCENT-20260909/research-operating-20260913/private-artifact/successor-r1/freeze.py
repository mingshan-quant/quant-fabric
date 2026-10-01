"""Freeze only after exact-source Builder tests and bounded peer review agree."""
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
N = BASE.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ref(path):
    raw = path.read_bytes()
    return {"path": str(path), "sha256": sha(raw), "bytes": len(raw)}


def save(path, value):
    raw = value if isinstance(value, bytes) else (json.dumps(value, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(raw)
    return ref(path)


def main():
    parent = json.loads((BASE / "manifest.json").read_bytes())
    for row in parent["objects"]:
        assert sha((BASE / row["path"]).read_bytes()) == row["sha256"], row["path"]
    test_path = HERE / "verification/20260913T041159094811Z/receipt.json"
    test = json.loads(test_path.read_bytes())
    assert test["pass"] and test["tests"] == 44
    review_path = N / "private-review/verification/20260913T041232506412Z/review.json"
    assert sha(review_path.read_bytes()) == "a8d30503f08fbcfcfaba5d00e41f28c40fe80de7013a5234fde3e8a2110ce231"
    review = json.loads(review_path.read_bytes())
    assert review["status"] == "NO_OPEN_BLOCKER_IN_REVIEWED_SNAPSHOT"
    assert all(row["exit_code"] == 0 for row in review["tests"])
    reviewed = {row["runtime_relative_path"]: row["snapshot"]["sha256"] for row in review["sources"]}
    tested = {row["path"].removeprefix("candidate/"): row["sha256"] for row in test["candidate"]}
    assert reviewed == tested
    changes = json.loads((BASE / "changes.json").read_bytes())
    for row in changes:
        path = HERE / "candidate" / row["target"]
        assert sha(path.read_bytes()) == reviewed[row["target"]]
        row["candidate_sha256"] = reviewed[row["target"]]
        row["staged_path"] = str(path)
        if row["target"] in {"10_scripts/paired_research_contract.py", "10_scripts/private_paired_artifact.py"}:
            old_path = BASE / "preimage" / row["target"]
            old = old_path.read_text() if old_path.exists() else ""
            diff = "".join(difflib.unified_diff(old.splitlines(True), path.read_text().splitlines(True),
                fromfile="a/" + row["target"], tofile="b/" + row["target"]))
            row["diff"] = save(HERE / "diffs" / (path.name + ".patch"), diff.encode())
    save(HERE / "changes.json", changes)
    references = [ref(BASE / name) for name in ("manifest.json", "STAGED-DELIVERY.json", "README.md",
                  "source-receipt.json", "current-hash-check.json", "public-link-inventory-reference.json")]
    references += [ref(review_path), ref(N / "private-review/initial-findings.json"),
                   ref(BASE / "test_private_artifact.py")]
    manifest = {"schema": "staged_private_artifact_candidate_successor_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(), "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
        "supersedes": ref(BASE / "manifest.json"), "supersede_reason": "R2 Hub/public-link consumer parity",
        "references": references, "objects": []}
    for path in sorted(HERE.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            item = ref(path); item["path"] = str(path.relative_to(HERE))
            manifest["objects"].append(item)
    manifest_ref = save(HERE / "manifest.json", manifest)
    delivery_ref = save(HERE / "STAGED-DELIVERY.json", {
        "status": "READY_FOR_MAIN_INTEGRATION_NOT_FORMAL_ACCEPTANCE",
        "manifest": manifest_ref, "merged_candidate_root": str(HERE / "candidate"), "changes": changes,
        "builder_tests": {**ref(test_path), "passed": 44},
        "bounded_peer_review": {**ref(review_path), "passed": 57, "formal_acceptance": False},
        "parent_preserved_verified": True, "worker_pair_identical_to_parent": True,
        "integration": "Main CAS Hub; same115 package two Worker members plus routing115; no extra release",
        "rollback": "parent README; restored public-route behavior tested, live service/package rollback NOT performed",
        "deployment": False, "private_publication": False, "dispatch": False, "budget_granted": False,
        "report_touched": False, "actual73_pnl_computed": False, "economic_delta": 0,
        "remaining": ["Main full API startup/dependency checks", "Windows115 authenticated private GET after authorized publication", "Hermes formal acceptance"]})
    print(json.dumps({"manifest": manifest_ref, "delivery": delivery_ref,
                      "builder_pass": 44, "peer_pass": 57, "candidate": tested}, indent=2))


if __name__ == "__main__":
    main()
