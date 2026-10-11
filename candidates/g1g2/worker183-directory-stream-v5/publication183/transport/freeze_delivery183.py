"""Freeze-only local identity consumption. Does not execute publisher or caller."""
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import sys
import types

HERE = Path(__file__).resolve().parent
BOUND = HERE / "bound-r1"
OUT = HERE / "delivery-r2"
sha = lambda raw: hashlib.sha256(raw).hexdigest()

def raw(path):
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1
    with path.open("rb") as stream:
        value = stream.read(8 * 1024 * 1024 + 1)
        middle = os.fstat(stream.fileno())
    sig = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    assert len(value) <= 8 * 1024 * 1024
    assert sig(before) == sig(middle) == sig(path.lstat())
    return value

def obj(path):
    return json.loads(raw(path))

def row(path, base):
    value = raw(path)
    return {"path": str(path.relative_to(base)), "bytes": len(value), "sha256": sha(value),
            "git_blob_sha1": hashlib.sha1(b"blob " + str(len(value)).encode() + b"\0" + value).hexdigest()}

def verify(manifest, base, key="files"):
    value = obj(manifest)
    for expected in value[key]:
        path = base / expected["path"]
        assert not Path(expected["path"]).is_absolute() and path.resolve().is_relative_to(base.resolve())
        actual = row(path, base)
        assert all(actual[k] == expected[k] for k in actual)
    if "file_count" in value:
        assert len(value[key]) == value["file_count"]
    if "total_bytes" in value:
        assert sum(x["bytes"] for x in value[key]) == value["total_bytes"]
    return value

def emit(name, value):
    data = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()
    with (OUT / name).open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())

def main():
    assert not OUT.exists()
    assert sha(raw(BOUND / "MANIFEST.json")) == "7de9042e7f136d4abc418094f243f7985899018c7433275d6789b2695d169e48"
    assert sha(raw(BOUND / "PUBLICATION_SUBSET_MANIFEST.json")) == "3b656d4a2c2139251cec8baebbc75125c31f1b38fc79b893333237988bf6004e"
    full = verify(BOUND / "MANIFEST.json", BOUND)
    core = verify(BOUND / "PUBLICATION_SUBSET_MANIFEST.json", BOUND / "publication")
    static = verify(BOUND / "CALLER_STATIC_MANIFEST.json", BOUND / "caller-static")
    request = obj(HERE / "PUBLICATION_REQUEST.json")
    contract_path = Path(request["corrected_contract"]["path"])
    correction_root = contract_path.parents[2]
    correction = verify(correction_root / "FREEZE_RECEIPT.json", correction_root, "members")
    for key in ("corrected_contract", "correction_receipt", "package_review"):
        assert sha(raw(Path(request[key]["path"]))) == request[key]["sha256"]
    pub_path = BOUND / "publication/publish_worker183.py"
    pub = types.ModuleType("local183_pin_consumption")
    pub.__file__ = str(pub_path)
    exec(compile(raw(pub_path), str(pub_path), "exec"), pub.__dict__)
    identity = pub.identity(pub_path.parent)
    contract = pub.source_binding(pub_path.parent)
    component = HERE.parent / "transport183-preparation-r1/collector-component-r1/collect_preflight183.py"
    final_collector = BOUND / "caller-static/collect_preflight183.py"
    expected_collector = raw(component).replace(
        b"4cc0b9294e58b3a82fa470d9b0592ba972254456892176fddfbacd6d361a7a5a",
        b"17722e0d14bbcfb4d796e47ff70a4fa281a65cf7f9aa9d58f26934cd5d7bb8d6")
    assert raw(final_collector) == expected_collector
    for directory in ("publication", "caller-static"):
        assert not (BOUND / directory / "review/results.json").exists()
        assert not (BOUND / directory / "publication.json").exists()
        assert not (BOUND / directory / "preflight").exists()
    assert not any(p.name in ("INPUT.json", "ACTIVATION.json") for p in BOUND.rglob("*.json"))
    author = obj(HERE / "test-attempt-2/RESULTS.json")
    assert author["passed"] == author["tests_run"] == 33 and author["failures"] == author["errors"] == 0
    assert all(author[k] == 0 for k in ("Hub", "Windows", "Provider", "dispatch", "real_children"))
    OUT.mkdir()
    checks = {
        "schema": "worker183_final_actual_material_consumption_v1",
        "status": "AUTHOR_FIXED_MATERIALS_NOT_INDEPENDENT_REVIEW",
        "machine": platform.platform(), "python": sys.version, "executable": sys.executable,
        "bound_files_verified": full["file_count"], "bound_bytes_verified": full["total_bytes"],
        "publication_core_files": core["file_count"], "static_caller_files": len(static["files"]),
        "correction_originals_verified": len(correction["members"]),
        "actual_source_binding": "PASS", "actual_release_identity": identity,
        "collector_delta": "EXACT_CORRECTED_CONTRACT_SHA_ONLY_VS_18_PASS_COMPONENT",
        "diagnostic_wire": "UNCHANGED_BY_THREE_FIELD_METADATA_CORRECTION",
        "selector": contract["caller_contract"]["params"]["D_source_preflight"],
        "author_affected_tests_reused": 33, "tests_rerun": 0,
        "Hub": 0, "Windows": 0, "Provider": 0, "dispatch": 0,
        "actual_INPUT_created": False, "review_created": False,
        "future_activation_not_required_for_publication_review": True,
    }
    emit("FINAL_BINDING_CHECKS.json", checks)
    flow = obj(BOUND / "MAIN_FLOW.json")
    stage_rows = []
    for entry in core["files"]:
        stage_rows.append(dict(entry, local_path=str(BOUND / "publication" / entry["path"]),
                               destination=flow["Hub"] + "/" + entry["path"]))
    support_path = BOUND / "publication/orchestration/run_publication183.py"
    stage_rows.append(dict(row(support_path, BOUND / "publication"), local_path=str(support_path),
                           destination=flow["Hub"] + "/orchestration/run_publication183.py"))
    emit("STAGE_PLAN.json", {
        "schema": "worker183_Main_only_create_only_stage_plan_v1",
        "status": "STAGING_INSTRUCTIONS_NOT_PUBLICATION_PERMISSION",
        "file_count": len(stage_rows), "total_bytes": sum(r["bytes"] for r in stage_rows),
        "files": stage_rows, "existing_same_bytes": "READBACK_ONLY_NO_OVERWRITE",
        "existing_different_bytes": "STOP_NO_OVERWRITE",
        "review": {"destination": flow["Hub"] + "/review/results.json",
                   "source": "FUTURE_ACTUAL_POPPER_COMPOSITE_RECEIPT_ONLY",
                   "contracts": ["bound-r1/publication/PUBLICATION_REVIEW_CONTRACT.json",
                                 "bound-r1/REVIEW_EXTENSION_CONTRACT.json"]},
        "execute_argv": flow["publication"], "execute_permission": False,
        "activation_or_INPUT_required_for_publication": False})
    paths = [p for p in HERE.rglob("*") if p.is_file() and not p.is_relative_to(OUT)]
    paths += [OUT / "FINAL_BINDING_CHECKS.json", OUT / "STAGE_PLAN.json"]
    rows = [row(p, HERE) for p in sorted(paths)]
    emit("DELIVERY_MANIFEST.json", {"schema": "worker183_transport_author_delivery_v1",
         "base_directory": str(HERE), "state": "FROZEN_FOR_NONAUTHOR_REVIEW",
         "file_count": len(rows), "total_bytes": sum(r["bytes"] for r in rows), "files": rows})
    receipt = {
        "schema": "worker183_author_freeze_receipt_v1", "state": "FROZEN_FOR_NONAUTHOR_REVIEW",
        "delivery_manifest": row(OUT / "DELIVERY_MANIFEST.json", HERE),
        "publication_subset_manifest": row(BOUND / "PUBLICATION_SUBSET_MANIFEST.json", HERE),
        "full_bound_manifest": row(BOUND / "MANIFEST.json", HERE),
        "immutable_runtime_directory": str(BOUND),
        "changes_require_new_named_closure_and_new_applicable_review": True,
        "publication_or_dispatch_authorized_by_this_receipt": False,
        "Main_only_production_writer": True, "author_tests_passed": 33,
        "actual_INPUT_created": False}
    emit("FREEZE_RECEIPT.json", receipt)
    print(json.dumps({"freeze_receipt": row(OUT / "FREEZE_RECEIPT.json", HERE),
                      "delivery_manifest": receipt["delivery_manifest"],
                      "files": len(rows), "bytes": sum(r["bytes"] for r in rows),
                      "publication_stage_files": len(stage_rows),
                      "publication_stage_bytes": sum(r["bytes"] for r in stage_rows)}))

if __name__ == "__main__":
    main()

