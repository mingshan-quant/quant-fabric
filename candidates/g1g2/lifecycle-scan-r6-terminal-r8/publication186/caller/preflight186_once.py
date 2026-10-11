"""One exact186 CLAIMED readonly source preflight; no claim material is synthesized."""
import argparse
import ast
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import types

BASE = Path(__file__).resolve().parent
PUBLISHER_SHA = '166d5abdd6c1fd84cf9a2d722f133350f8b964ce901ed0f806370e722f163732'
path = BASE / "publish_worker186.py"
if PUBLISHER_SHA is None:
    raise ValueError("WAIT_ACTUAL186_PUBLISHER_BINDING")
raw = path.read_bytes()
if path.is_symlink() or path.stat().st_nlink != 1 or hashlib.sha256(raw).hexdigest() != PUBLISHER_SHA:
    raise ValueError("fixed186_publisher_identity")
pub = types.ModuleType("fixed186_publication")
pub.__file__ = str(path)
exec(compile(raw, str(path), "exec"), pub.__dict__)
read, sha, need = pub.read, pub.sha, pub.need
ORIGINAL_SHA = "dcc1e81f6500a32ad2b326bc702b2e9f7193639383590693bd233dc3d3482997"
PROFILE_SHA = "bccb0e53aa5b811ce91f1451492e90b76fdfb58d5ece92f90a7f4db8fffd1995"
API_SHA = "ad44aa277fce1d53eb6cb595886adfdf7df64598fec101fd02c8b28bc76af5ae"
OWNER_SHA = "b3668cd229e05d06c5d14fbf5c49ef573a4b48c768dbd0a477eaaf88153e1021"
VERDICT = "QUALIFIED_EXACT_WORKER186_CLAIMED_DIAGNOSTIC_V7_ONCE"
FILES = (
    "preflight186_once.py", "publish_worker186.py", "api28_binding.py",
    "consumer_owner_scope.json", "reuse/d_once.py", "reuse/original_profile_once.py",
    "FIXED_CONFIG_RELEASE_BOUND.json", "source/DIAGNOSTIC_CONTRACT_FINAL.json", "RELEASE_IDENTITY.json", "binding-delta-MANIFEST.json",
    "preflight/CALLER_BINDING.json", "preflight/ACTIVATION.json",
    "preflight/INPUT.json", "preflight/original_profile_once.py",
    "collect_preflight186.py", "reuse/collect_metadata180.py", "reuse/collect_maintenance010_r2.py",
    "run_bounded186.py",
)

REVIEWER = pub.REVIEWER
FALSE_AUTHORITY = ("Provider_authorized", "new_budget_authorized", "engine_authorized",
                   "model_execution_authorized", "freqtrade_switch_authorized",
                   "first_adopt_mutation_qualified", "research_grant", "resource_grant",
                   "Hermes_signature", "Registry_signature", "native_Windows_already_passed")

def forbid_authority(review, authors):
    reviewer = review.get("reviewer_thread_id")
    need(reviewer == REVIEWER and reviewer not in
         {*authors, "019e40ff-ce83-7791-9a83-5768cfa08586"}, "actual_non_author_review_required")
    for field in FALSE_AUTHORITY:
        need(review.get(field) is False, "forbidden_qualification:" + field)

def payload(base, ident, task_id):
    config = json.loads(pub.pinned(base / "FIXED_CONFIG_RELEASE_BOUND.json", pub.CONFIG_SHA))
    need(config.get("final_contract_sha256") == 'd8021b4140030561ef4cc5dcddb4816830552432d86441a0312b9dae5db03078'
         and config.get("D_project_observer_mode_source_sha256") == 'a843cdc1b1d366d750a178c14d6665ac2ae8ef723362a569af2de22807ca52bf',
         "fixed_R8_source_contract_required")
    need(task_id != 'qf-r10r2-claimed-preflight185-v7-20261012-001', "consumed185_task_no_replay")
    params = copy.deepcopy(config["params_template"])
    ref = params["D_readonly_bundle_ref"]
    for key, source in (("package_hash", "package_sha256"), ("source_hash", "source_hash"),
                        ("manifest_identity_hash", "manifest_identity_hash"),
                        ("worker_version", "worker_version")):
        need(ref[key] == ident[source], "fixed186_release_config_drift")
    need(re.fullmatch("[a-z0-9][a-z0-9-]{1,126}", task_id) is not None, "fixed_task_id_required")
    return {"task_id": task_id, "task_type": config["task_type"], "target_node": "local-01",
            "priority": 30, "require_worker_version": ident["worker_version"], "params": params}

def materials(base=BASE):
    binding_raw = read(base / "preflight/CALLER_BINDING.json")
    cfg = json.loads(binding_raw)
    need(set(cfg) == {"schema", "task_id", "source", "identity_sha256", "activation_sha256",
                     "publication_review_sha256", "input_sha256"}
         and cfg["schema"] == "exact186_claimed_preflight_once_v1", "fixed_binding_schema")
    need(re.fullmatch("[a-z0-9][a-z0-9-]{1,126}", cfg["source"]) is not None, "fixed_source_required")
    pub.pinned(base / "RELEASE_IDENTITY.json", cfg["identity_sha256"])
    ident = pub.identity(base)
    task = json.loads(pub.pinned(base / "preflight/INPUT.json", cfg["input_sha256"]))
    need(task == payload(base, ident, cfg["task_id"]), "full_FIXED_CONFIG_exact_no_claim_fields")
    activation = json.loads(pub.pinned(base / "preflight/ACTIVATION.json", cfg["activation_sha256"]))
    generation = activation_generation(activation, ident)
    return cfg, ident, generation, sha(binding_raw)

def activation_generation(activation, ident):
    worker = activation["worker"]
    for key, expected in (("worker_version", ident["worker_version"]), ("package_hash", ident["package_sha256"]),
                          ("runtime_source_hash", ident["source_hash"]),
                          ("manifest_identity_hash", ident["manifest_identity_hash"])):
        need(worker.get(key) == expected, "actual186_activation:" + key)
    generation = worker.get("runtime_instance_id")
    need(isinstance(generation, str) and re.fullmatch("[0-9a-f]{32}", generation)
         and generation not in ("d411d99af72a4de9a7420baad99bfc56", "a7a8bc970939433883f6b39a81654ad9", "4de80c3fb0264eaf8ce6652b947ffca9", "0c15271dce8f4956b667ffbe1c45e46c", "a05a6480e8d64275a63e9d6dcb55203f", 'a6cf12455c2547ca9fb3e850ae122f63'), "actual_new186_generation_required")
    need(worker.get("worker_generation") == generation, "activation_generation_pair_required")
    need(worker.get("startup_owner") == "task_scheduler_worker_host", "activation_original_host_required")
    need(activation.get("manifest_sha256") == ident["manifest_sha256"]
         and worker.get("canonical_authoritative") is True and not worker.get("identity_conflict"),
         "actual186_canonical_required")
    return generation

def load_caller(base=BASE):
    cfg, ident, generation, binding_sha = materials(base)
    raw = pub.pinned(base / "reuse/d_once.py", ORIGINAL_SHA)
    tree = ast.parse(raw)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "snapshot")
    changed = 0
    for item in ast.walk(fn):
        if isinstance(item, ast.Constant) and item.value == "worker_system_observability":
            item.value = "system_observability"
            changed += 1
    need(changed == 1, "original_snapshot_type_literal_count")
    original = types.ModuleType("fixed186_original_once")
    original.__file__ = str(base / "reuse/d_once.py")
    exec(compile(tree, original.__file__, "exec"), original.__dict__)
    original.BASE, original.INPUT = base / "preflight", "INPUT.json"
    original.TASK, original.SOURCE = cfg["task_id"], cfg["source"]
    original.VERSION, original.GENERATION = ident["worker_version"], generation
    original.PACKAGE, original.WORKER_SOURCE = ident["package_sha256"], ident["source_hash"]
    original.MANIFEST_RAW, original.MANIFEST_ID = ident["manifest_sha256"], ident["manifest_identity_hash"]
    snapshot = original.snapshot
    def guarded_snapshot(common):
        need(materials(base) == (cfg, ident, generation, binding_sha), "caller_materials_changed")
        return snapshot(common)
    original.snapshot = guarded_snapshot
    return original, cfg, ident

def bind_common(common, base=BASE):
    raw = common.pinned(base / "api28_binding.py", API_SHA)
    module = types.ModuleType("fixed186_original_api28_binding")
    module.__file__ = str(base / "api28_binding.py")
    exec(compile(raw, module.__file__, "exec"), module.__dict__)
    return module.forward_common(common, base, OWNER_SHA)

def validate(original, common, cfg, ident, review_sha, base=BASE):
    review = json.loads(common.pinned(base / "preflight/REVIEW.json", review_sha))
    need(review.get("verdict") == VERDICT and review.get("task_id") == cfg["task_id"]
         and review.get("blocking_findings") == [], "exact186_preflight_review")
    forbid_authority(review, ident["author_thread_ids"])
    for name in FILES:
        need(review.get("files", {}).get(name) == sha(read(base / name)), "review_file:" + name)
    need(review.get("publication_review_sha256") == cfg["publication_review_sha256"],
         "publication_review_reference")
    pub.load_engine(base).review_binding(cfg["publication_review_sha256"])
    receipt = json.loads(read(base / "publication.json"))
    need(receipt.get("phase") == "PUBLISHED_PENDING_NATIVE_ACTIVATION"
         and receipt.get("review_sha256") == cfg["publication_review_sha256"]
         and all(receipt.get(k) == ident[k] for k in
                 ("package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash")),
         "actual_original_publication_receipt_required")
    for path, digest in ((common.SCOPE, common.PINS["scope"]), (common.OWNER, common.PINS["owner"]),
                         (common.BOOT, common.PINS["bootstrap"]), (common.CLI, common.PINS["CLI"]),
                         (original.ROOT / "11_packages/local-worker-client_windows_v1.zip", original.PACKAGE),
                         (original.ROOT / "11_packages/local-worker-client_windows_v1_manifest.json", original.MANIFEST_RAW)):
        common.pinned(path, digest)
    materials(base)

def main(argv=None):
    pub.identity()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("dryrun", "ingest"), required=True)
    parser.add_argument("--review-sha256", required=True)
    args = parser.parse_args(argv)
    need(BASE == pub.HUB_RELEASE, "Main_fixed_Hub_staging_only")
    need(os.environ.get("QF_ROOT") in (None, "", "/opt/quant-fabric"), "root_override")
    original, cfg, ident = load_caller()
    common = bind_common(original.original_common())
    validate(original, common, cfg, ident, args.review_sha256)
    response = original.original_response(common)
    fd = os.open(original.BASE / "invocation.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = original.invoke(common, response, args.mode, args.review_sha256)
    print(json.dumps(result))
    return 0 if result["state"] == "RETURNED_CONFIRMED" else 2

if __name__ == "__main__":
    raise SystemExit(main())
