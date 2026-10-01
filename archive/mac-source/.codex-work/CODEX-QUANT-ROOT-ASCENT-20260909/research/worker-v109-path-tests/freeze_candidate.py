"""Local immutable packaging only. No publication, control plane or task dispatch."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
OLD = BASE / "worker-v108"
NEW = BASE / "worker-v109"
CAP = "research_artifact_compact_workspace_v1"
NAME = "local-worker-client_windows_v1_v109"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def create(path, raw):
    with path.open("xb") as handle:
        handle.write(raw)


def main():
    pre = json.loads((HERE / "pre-freeze-verification.json").read_bytes())
    final = json.loads((HERE / "frozen-verification.json").read_bytes())
    compat = json.loads((HERE / "python311-pre-freeze-verification.json").read_bytes())
    assert compat["passed"] and compat["total_tests"] == 149 and compat["python"].startswith("3.11.")
    assert compat["sources"] == final["sources"]
    assert compat["test_output_sha256"] == sha((HERE / "python311-pre-freeze-TEST_OUTPUT.txt").read_bytes())
    for receipt in (pre, final):
        assert receipt["passed"] and receipt["total_tests"] == 149
        assert receipt["baseline_and_inputs_unchanged"]
        assert receipt["test_output_sha256"] == sha((HERE / (receipt["phase"] + "-TEST_OUTPUT.txt")).read_bytes())
        for name, expected in receipt["test_sources"].items():
            assert sha((HERE / name).read_bytes()) == expected
    before = (HERE / "pre-freeze-worker-source.py").read_bytes()
    after = (NEW / "local_worker_client.py").read_bytes()
    assert sha(before) == pre["sources"]["local_worker_client.py"]
    pre_tree, final_tree = ast.parse(before), ast.parse(after)
    for node in final_tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets):
            assert node.value.value == "1.1.23.109"
            node.value.value = "1.1.23.108"
    matches = 0
    for node in ast.walk(final_tree):
        if isinstance(node, ast.List) and any(isinstance(x, ast.Constant) and x.value == CAP for x in node.elts):
            node.elts = [x for x in node.elts if not (isinstance(x, ast.Constant) and x.value == CAP)]
            matches += 1
    assert matches == 1 and ast.dump(final_tree) == ast.dump(pre_tree), "only version/capability may change after pre-test"
    assert pre["sources"]["qf_research_artifact_transport.py"] == final["sources"]["qf_research_artifact_transport.py"]
    pins = json.loads((HERE / "BASE_PINS.json").read_bytes())
    for name, expected in pins.items():
        assert sha((BASE / name).read_bytes()) == expected, name
    original = json.loads((OLD / "local-worker-client_windows_v1_v108_manifest.json").read_bytes())
    members = {item["path"]: (NEW / item["path"]).read_bytes() for item in original["files"]}
    assert len(members) == 22
    changed = sorted(name for name, raw in members.items() if raw != (OLD / name).read_bytes())
    assert changed == ["local_worker_client.py", "qf_research_artifact_transport.py"]
    for name, raw in members.items():
        assert Path(name).name == name
        if name.endswith(".py"):
            compile(raw, name, "exec")
    for name, expected in final["sources"].items():
        assert sha(members[name]) == expected, name
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, raw in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 10, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    package = buffer.getvalue()
    manifest = dict(original)
    for key in ("capabilities", "required_capabilities", "routing_capabilities", "runtime_capabilities"):
        assert CAP not in original[key]
        manifest[key] = [*original[key], CAP]
    # Predecessor history is available by its pinned manifest, not current roles.
    for key in ("based_on_staged_release", "supersedes_published_release", "rollback"):
        manifest.pop(key, None)
    manifest["based_on_local_release"] = dict(version="1.1.23.108",
        source_sha256=pins["worker-v108/local_worker_client.py"],
        package_sha256=pins["worker-v108/local-worker-client_windows_v1_v108.zip"],
        manifest_sha256=pins["worker-v108/local-worker-client_windows_v1_v108_manifest.json"],
        target_publication_state="NOT_PROBED_THIS_TASK")
    manifest["rollback"] = dict(scope="Main-owned exact v108 restore; not executed by this task",
        restores_worker_version="V1.1.23.108",
        source_sha256=pins["worker-v108/local_worker_client.py"],
        package_sha256=pins["worker-v108/local-worker-client_windows_v1_v108.zip"],
        manifest_sha256=pins["worker-v108/local-worker-client_windows_v1_v108_manifest.json"])
    now = datetime.now(timezone.utc).isoformat()
    manifest.update(worker_version="V1.1.23.109", current_worker_version="V1.1.23.109",
        manifest_id="local-worker-client_windows_v1_V1.1.23.109", generated_at=now, updated_at=now,
        source_hash=sha(after), package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package),
        files=[dict(path=name, sha256=sha(raw)) for name, raw in sorted(members.items())],
        candidate_status="LOCAL_FROZEN_AWAITING_INDEPENDENT_REVIEW", publication_owner="Main",
        published=False, independent_package_acceptance=False)
    manifest["research_artifact_workspace_contract"] = dict(
        capability=CAP, marker_schema="research_input_artifact_materialization_v2",
        cache_key="full_sha256_canonical_json_immutable_identity",
        identity_fields=["schema_version", "task_id", "consumer_node", "artifact_id", "artifact_version",
                         "bundle_sha256", "manifest_sha256", "research_identity_sha256"],
        root="work/.qf_ra", path_budget_absolute_utf16_units=240,
        temporary_names="uuid4_fixed_length_no_task_or_artifact_names",
        cached_manifest_bundle_members_rehashed=True, cached_semantics_revalidated=True,
        legacy_cache_reused=False, corrupt_cache_redownloaded=False,
        automatic_local_io_retry=False, live_fallback=False,
        safe_oserror_fields=["family", "code", "phase", "transient", "os_error", "errno", "winerror"],
        transport_sha256=sha(members["qf_research_artifact_transport.py"]),
        tests=149, actual_windows_target_tested=False, economic_spec_changed=False,
        compatibility_tested_python="3.11.15 and 3.13.3 on macOS; Windows opens injected",
        python311_test_receipt_sha256=sha((HERE / "python311-pre-freeze-verification.json").read_bytes()),
        target_root_cause="HIGH_CONFIDENCE_PATH_LENGTH_CANDIDATE_NOT_PROVEN_NO_TARGET_ERRNO",
        pre_test_receipt_sha256=sha((HERE / "pre-freeze-verification.json").read_bytes()),
        frozen_source_test_receipt_sha256=sha((HERE / "frozen-verification.json").read_bytes()))
    raw_manifest = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    receipt = dict(status="LOCAL_FROZEN_AWAITING_INDEPENDENT_REVIEW", version="1.1.23.109",
        tested_capability=CAP, source_sha256=sha(after),
        transport_sha256=sha(members["qf_research_artifact_transport.py"]),
        package_sha256=sha(package), manifest_sha256=sha(raw_manifest),
        manifest_identity_sha256=sha(encoded(manifest)), package_members=22,
        changed_members=changed, unchanged_members=20, tests=149,
        published=False, independent_acceptance=False, economic_acceptance=False,
        no_ssh=True, no_local01_direct=True, engine_started=False,
        publication_owner="Main", existing_publication_workflow="research/worker-v108-publication/publish_worker_v108.py",
        no_local_io_auto_retry=True, original_v8_rerun=False, attempt_accounting_modified=False,
        original_attempt_accounting="5/6 remains charged; Main-owned",
        economic_v8_spec_changed=False, source_bundle_or_contract_changed=False,
        rollback=manifest["rollback"], python311_compatibility_passed=True)
    create(NEW / (NAME + ".zip"), package)
    create(NEW / (NAME + "_manifest.json"), raw_manifest)
    create(NEW / "CAS_RECEIPT.json", (json.dumps(receipt, indent=2) + "\n").encode())
    for name in changed:
        diff = "".join(difflib.unified_diff((OLD / name).read_text().splitlines(True),
            (NEW / name).read_text().splitlines(True), fromfile="worker-v108/" + name, tofile="worker-v109/" + name))
        create(HERE / (name + ".patch"), diff.encode())
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
