"""Copy immutable prior package; correct only missing parent identity encoding."""
import copy
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent
REL = Path("11_packages/research_programs/economic-loop-btc-turnover-20260919")
PARENT = "observer-organ-bnb_strategy_family_-btc_usdt_usd-20260915-lay074207"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n")
    return sha(path.read_bytes())


def build():
    parent = load(OLD / "development-read.json")["tasks"][PARENT]["params"]
    semantic = parent["semantic_lineage_sha256"]
    assert parent["mechanism_lineage_id"] == "mechanism_" + semantic[:20]
    original = load(OLD / "package-manifest.json")
    for row in original:
        raw = (OLD / "package" / row["path"]).read_bytes()
        assert sha(raw) == row["sha256"] and len(raw) == row["bytes"]
        dest = HERE / "package" / row["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    program = load(OLD / "program.fragment.json")
    patches = []
    for trial in program["trials"]:
        old_path = trial["task_payload_path"]
        before = load(HERE / "package" / old_path)
        new_path = old_path.replace(".task.json", ".identity-r1.task.json")
        path = HERE / "package" / new_path
        after = copy.deepcopy(before)
        assert "semantic_lineage_sha256" not in after["params"]
        assert after["params"]["mechanism_lineage_id"] == parent["mechanism_lineage_id"]
        after["params"]["semantic_lineage_sha256"] = semantic
        prior_sha = trial["task_payload_sha256"]
        trial["task_payload_path"] = new_path
        trial["task_payload_sha256"] = write(path, after)
        patches.append({"path": new_path, "supersedes_path": old_path, "old_sha256": prior_sha,
            "new_sha256": trial["task_payload_sha256"], "json_patch": [
                {"op": "test", "path": "/params/mechanism_lineage_id", "value": parent["mechanism_lineage_id"]},
                {"op": "add", "path": "/params/semantic_lineage_sha256", "value": semantic}]})
    write(HERE / "package" / REL / "trials.identity-r1.json", program["trials"])
    write(HERE / "program.fragment.json", program)
    manifest = [{"path": str(path.relative_to(HERE / "package")), "sha256": sha(path.read_bytes()),
                 "bytes": path.stat().st_size} for path in sorted((HERE / "package").rglob("*")) if path.is_file()]
    write(HERE / "package-manifest.json", manifest)
    old_paths = {r["path"]: r for r in original}
    changes = [r["path"] for r in manifest if r["path"] not in old_paths]
    assert len(changes) == 4 and sum(name.endswith(".task.json") for name in changes) == 3
    assert all(row == old_paths[row["path"]] for row in manifest if row["path"] in old_paths)
    write(HERE / "correction.json", {"schema": "builder_identity_encoding_correction_v1",
        "parent_task_id": PARENT, "semantic_lineage_sha256": semantic,
        "mechanism_lineage_id": parent["mechanism_lineage_id"],
        "reason": "Parent semantic lineage hash omitted from task templates, causing derived_legacy_descriptor fallback on annotation.",
        "task_patches": patches, "new_package_files": changes,
        "unchanged_package_files": 18, "production_code_patch": None,
        "old_program_fragment_sha256": sha((OLD / "program.fragment.json").read_bytes()),
        "new_program_fragment_sha256": sha((HERE / "program.fragment.json").read_bytes()),
        "new_package_manifest_sha256": sha((HERE / "package-manifest.json").read_bytes()),
        "metadata_registry_entries": "unchanged; use ../metadata-registry-entries.json",
        "data_strategy_contract_execution_contract_cost_and_archive_bytes": "unchanged",
        "authority": "Main rebuilds integrated program hash and activation plan; no authority emitted here",
        "old_package_verified_unchanged": True, "dispatched": False})


if __name__ == "__main__":
    build()
    print(json.dumps(load(HERE / "correction.json"), indent=2))
