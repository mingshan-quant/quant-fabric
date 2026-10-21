"""Root-only fixed197 package publication; original169 two locks/CAS.
No Windows adoption, research, signature, resource or permission is issued.
Template OLD_* and binding delta must be bound from actual Root observations.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

BASE = Path(__file__).resolve().parent
PACKAGES = Path("/opt/quant-fabric/11_packages")
STATE = Path("/opt/quant-fabric/14_ledgers/latest_node_state.json")
# Preserve the actual original168 lock even when this candidate is staged deeper.
PUBLICATION_LOCK = Path("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/"
                        "g1g2-ascent-20260926/factory-governance-sop219-20261009/worker-publication.lock")
CONTROL_LOCK = Path("/run/lock/quant-fabric-canonical-control-cycle.lock")
NEW_ZIP = '426293c741dab66a5615186ad222075edc4fae9882553a1a9939ccf2519263b8'
NEW_MANIFEST = 'a45897e718b064b0f4f3e4fc62e331e6d602c95e946c216008685f3fc7a10e2d'
NEW_SOURCE = '1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae'
NEW_MANIFEST_IDENTITY = '8f76ab6eb4250c420ba95d9677004177db115ef90c6fefee87f18e2d61ba6ce5'
BINDING_DELTA_MANIFEST = None
OLD_ZIP = '9d8bbff7645ad10d7af551913e6c833c535a5acfce7ac3e7f32c80fd6eb1d584'
OLD_MANIFEST = '535a404f716c672072af17a64ccd237b8eda98d219daf482f5dc0afcd3295cd8'
OLD_SOURCE = '5992b2caf40c5298e1ad2f020529d4bc1ebbd70771c45f28bc39b47e94c8dd04'
SCOPE = 'fixed213_dead212_corrective_original169_package_publication_only_r1'
OLD_MANIFEST_IDENTITY = '4e0518ccf2cb82cf9fd018c255c64fa81b780e0117932b91922e407c0dd02747'
API_SOURCE = Path("/opt/quant-fabric/06_services/cloud-hub-api/main.py")
API_SOURCE_SHA = "57e4be7f844a98661708aa3bd7411c5ec3e07670adbe376e05c963656275b413"
FINAL = "PUBLISHED_PENDING_NATIVE_ACTIVATION"
PHASES = {"PREPARED", "NAMED_LINK_INTENT", "NAMED_STAGED", "ZIP_SWAP_INTENT",
          "MANIFEST_SWAP_INTENT", FINAL}
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def plain(path):
    need(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
         "plain_single_link_required:" + path.name)
    return path


def occupied(path):
    return os.path.lexists(path)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, value):
    # A failed receipt replace must not wedge the next attempt on an old .next.
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".next.", dir=path.parent)
    with os.fdopen(fd, "wb") as stream:
        stream.write((json.dumps(value, indent=2) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_dir(path.parent)


def fresh(expected_generation=None):
    state = json.loads(plain(STATE).read_bytes())["workers"]["local-01"]
    stamp = datetime.fromisoformat(state["timestamp"].replace("Z", "+00:00"))
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    need(0 <= age < 120 and state["worker_version"] == '1.1.23.212'
         and not state.get("current_task") and not state.get("current_claim_id"),
         'worker_not_fresh_idle211')
    need(state["runtime_source_hash"] == OLD_SOURCE and state.get("package_hash") == OLD_ZIP
         and state["startup_owner"] == "task_scheduler_worker_host", 'worker211_identity_mismatch')
    generation = state.get("runtime_instance_id")
    need(isinstance(generation, str) and generation, "generation_missing")
    need(not state.get("worker_generation") or state["worker_generation"] == generation,
         "generation_conflict")
    need(expected_generation is None or expected_generation == generation, "generation_changed")
    need(state.get("canonical_authoritative") is True and state.get("identity_conflict") is False
         and state.get("manifest_identity_hash") == OLD_MANIFEST_IDENTITY,
         'actual211_canonical_manifest_preimage')
    return state


def copy_exact(source, target, expected):
    if occupied(target):
        need(sha(plain(target)) == expected, "existing_transaction_bytes_drift:" + target.name)
        return
    with plain(source).open("rb") as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer)
        writer.flush()
        os.fsync(writer.fileno())
    need(sha(plain(target)) == expected, "staged_bytes_drift:" + target.name)
    sync_dir(target.parent)


def review_binding(review_sha256):
    need(all(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
             for value in (NEW_ZIP, NEW_MANIFEST, NEW_SOURCE, NEW_MANIFEST_IDENTITY, BINDING_DELTA_MANIFEST)),
         "NOT_BUILT_NOT_BOUND_NO_PUBLICATION")
    need(isinstance(review_sha256, str) and re.fullmatch("[0-9a-f]{64}", review_sha256),
         "actual_full_review_sha_required")
    path = plain(BASE / "review/results.json")
    need(sha(path) == review_sha256, "review_identity_mismatch")
    review = json.loads(path.read_bytes())
    expected = {
        "verdict": 'QUALIFIED_WORKER213_PACKAGE_PUBLICATION_ONLY',
        "scope": SCOPE, "package_sha256": NEW_ZIP, "manifest_sha256": NEW_MANIFEST,
        "source_hash": NEW_SOURCE, "manifest_identity_hash": NEW_MANIFEST_IDENTITY,
        "binding_delta_manifest_sha256": BINDING_DELTA_MANIFEST,
        "publisher_sha256": sha(plain(Path(__file__).resolve())),
        "package_publication_only": True, "formal_research_activation_authorized": False,
        "model_execution_authorized": False, "freqtrade_switch_authorized": False,
        "source_scope_qualified": True, "package_binding_qualified": True, "publisher_scope_qualified": True, "blocking_findings": [],
        "Hermes_signature": False, "Registry_signature": False, "resource_grant": False,
    }
    for key, value in expected.items():
        need(type(review.get(key)) is type(value) and review[key] == value, "review_binding:" + key)
    source_review_sha = review.get("source_review_sha256")
    need(isinstance(source_review_sha, str) and re.fullmatch("[0-9a-f]{64}", source_review_sha),
         "actual_source_review_reference_required")
    need(sha(plain(BASE / "review/source-results.json")) == source_review_sha,
         "source_review_identity_mismatch")
    need(sha(plain(BASE / "binding-delta-MANIFEST.json")) == BINDING_DELTA_MANIFEST,
         "fixed_binding_delta_required")
    # This new197 destination is qualified explicitly against the actual
    # current authenticated private-package Source, not by bypassing original
    #195's historical unconditional unqualified-destination HOLD.
    need(sha(plain(API_SOURCE)) == API_SOURCE_SHA, "actual_private_API_Source_drift")
    for key,value in {"private_package_destination_qualified":True,
                      "private_package_API_source_sha256":API_SOURCE_SHA,
                      "manifest_bytes_unchanged":True,"signature_or_acceptance_added":False}.items():
        need(type(review.get(key)) is type(value) and review[key] == value,
             "private_package_review:"+key)
    need(all(type(x) is str and re.fullmatch("[0-9a-f]{64}",x)
             for x in (OLD_ZIP,OLD_MANIFEST,OLD_SOURCE,OLD_MANIFEST_IDENTITY)),
         "actual_preimage_not_bound")
    return {"review_sha256": review_sha256, "source_review_sha256": source_review_sha,
            "publisher_sha256": expected["publisher_sha256"],
            "binding_delta_manifest_sha256": BINDING_DELTA_MANIFEST}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-sha256", required=True)
    args = parser.parse_args(argv)
    binding = review_binding(args.review_sha256)
    with PUBLICATION_LOCK.open("a") as package_lock, CONTROL_LOCK.open("a") as cycle_lock:
        fcntl.flock(package_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(cycle_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = BASE / "publication.json"
        current_zip = plain(PACKAGES / "local-worker-client_windows_v1.zip")
        current_manifest = plain(PACKAGES / "local-worker-client_windows_v1_manifest.json")
        new_zip = plain(BASE / 'local-worker-client_windows_v1.1.23.213.zip')
        new_manifest = plain(BASE / 'local-worker-client_windows_v1.1.23.213_manifest.json')
        need(sha(new_zip) == NEW_ZIP and sha(new_manifest) == NEW_MANIFEST, "fixed_candidate_drift")
        named = PACKAGES / new_zip.name
        named_stage = PACKAGES / (new_zip.name + '.qf213-corrective-r1-next')
        staged_zip = PACKAGES / 'local-worker-client_windows_v1.zip.qf213-corrective-r1-next'
        staged_manifest = PACKAGES / 'local-worker-client_windows_v1_manifest.json.qf213-corrective-r1-next'
        pre_zip, pre_manifest = BASE / 'worker212-preimage.zip', BASE / 'worker212-preimage-manifest.json'
        immutable = {**binding, "package_sha256": NEW_ZIP, "manifest_sha256": NEW_MANIFEST,
            "source_hash": NEW_SOURCE, "manifest_identity_hash": NEW_MANIFEST_IDENTITY,
            "preimage_package_sha256": OLD_ZIP, "preimage_manifest_sha256": OLD_MANIFEST,
            "scope": SCOPE, "formal_hermes_acceptance": False, "research_default_switched": False,
            "model_execution_authorized": False, "freqtrade_switched": False, "new_economic_results": 0}
        if occupied(receipt):
            record = json.loads(plain(receipt).read_bytes())
            need(all(type(record.get(k)) is type(v) and record[k] == v for k, v in immutable.items()),
                 "original_transaction_identity_changed")
            need(record.get("phase") in PHASES, "unknown_transaction_phase")
        else:
            need(sha(current_zip) == OLD_ZIP and sha(current_manifest) == OLD_MANIFEST,
                 "canonical_preimage_drift")
            state = fresh()
            need(not occupied(named), "named_package_exists_before_transaction")
            record = {**immutable, "phase": "PREPARED", "started_utc": datetime.now(timezone.utc).isoformat(),
                      "baseline_generation": state["runtime_instance_id"], "baseline_heartbeat": state["timestamp"]}
            save(receipt, record)

        def pair():
            return sha(plain(current_zip)), sha(plain(current_manifest))

        def require_pair(expected):
            need(pair() == expected, "canonical_preimage_drift")

        def phase(value):
            record["phase"] = value
            save(receipt, record)

        # Manifest replacement can finish before its final receipt. Reconcile only
        # the already-durable intent and exact original transaction, without a new publication.
        if pair() == (NEW_ZIP, NEW_MANIFEST):
            need(record["phase"] in {"MANIFEST_SWAP_INTENT", FINAL}, "unowned_completed_canonical")
            need(sha(plain(pre_zip)) == OLD_ZIP and sha(plain(pre_manifest)) == OLD_MANIFEST,
                 "original_preimage_not_preserved")
            need(sha(plain(named)) == NEW_ZIP, "named_package_drift_reconcile")
            if record["phase"] != FINAL:
                record["finished_utc"] = datetime.now(timezone.utc).isoformat()
                phase(FINAL)
            print(json.dumps(record))
            return

        need(record["phase"] != FINAL, "published_canonical_drift")
        fresh(record["baseline_generation"])
        current_pair = pair()
        need(current_pair in {(OLD_ZIP, OLD_MANIFEST), (NEW_ZIP, OLD_MANIFEST)},
             "canonical_foreign_or_reversed_pair")
        if current_pair[0] == NEW_ZIP:
            need(record["phase"] in {"ZIP_SWAP_INTENT", "MANIFEST_SWAP_INTENT"},
                 "zip_changed_without_original_intent")
            need(sha(plain(pre_zip)) == OLD_ZIP, "original_zip_preimage_missing")
        else:
            need(record["phase"] != "MANIFEST_SWAP_INTENT", "canonical_reverted_after_manifest_intent")
            copy_exact(current_zip, pre_zip, OLD_ZIP)
        copy_exact(current_manifest, pre_manifest, OLD_MANIFEST)
        copy_exact(new_zip, staged_zip, NEW_ZIP)
        copy_exact(new_manifest, staged_manifest, NEW_MANIFEST)

        if occupied(named):
            need(record["phase"] != "PREPARED", "named_package_race_or_unrecorded_creation")
            if occupied(named_stage):
                # A crash immediately after link leaves exactly these two names.
                need(record["phase"] == "NAMED_LINK_INTENT"
                     and not named.is_symlink() and not named_stage.is_symlink()
                     and os.path.samefile(named_stage, named)
                     and named.stat().st_nlink == 2 and sha(named) == NEW_ZIP,
                     "named_link_recovery_identity_mismatch")
                named_stage.unlink()
                sync_dir(PACKAGES)
            need(sha(plain(named)) == NEW_ZIP, "named_package_drift_reconcile")
        else:
            need(record["phase"] in {"PREPARED", "NAMED_LINK_INTENT"}, "recorded_named_package_missing")
            copy_exact(new_zip, named_stage, NEW_ZIP)
            fresh(record["baseline_generation"])
            require_pair(current_pair)
            phase("NAMED_LINK_INTENT")
            fresh(record["baseline_generation"])
            require_pair(current_pair)
            os.link(named_stage, named)  # Same original atomic no-replace publication.
            named_stage.unlink()
            sync_dir(PACKAGES)
        if record["phase"] in {"PREPARED", "NAMED_LINK_INTENT"}:
            phase("NAMED_STAGED")

        fresh(record["baseline_generation"])
        require_pair(current_pair)
        if current_pair[0] == OLD_ZIP:
            phase("ZIP_SWAP_INTENT")
            fresh(record["baseline_generation"])
            require_pair((OLD_ZIP, OLD_MANIFEST))
            os.replace(staged_zip, current_zip)
            sync_dir(PACKAGES)
        fresh(record["baseline_generation"])
        require_pair((NEW_ZIP, OLD_MANIFEST))
        need(sha(plain(staged_manifest)) == NEW_MANIFEST and sha(plain(named)) == NEW_ZIP,
             "fixed_manifest_or_named_drift")
        phase("MANIFEST_SWAP_INTENT")
        fresh(record["baseline_generation"])
        require_pair((NEW_ZIP, OLD_MANIFEST))
        os.replace(staged_manifest, current_manifest)
        sync_dir(PACKAGES)
        require_pair((NEW_ZIP, NEW_MANIFEST))
        record["finished_utc"] = datetime.now(timezone.utc).isoformat()
        phase(FINAL)
        print(json.dumps(record))


# Explicit fixed-case opt-in; the normal fresh function and original main are
# retained. The corrective provider never asserts a fresh Worker heartbeat.
def corrective_entry(argv=None):
    import importlib.util
    import sys
    arguments=list(sys.argv[1:] if argv is None else argv)
    flag='--fixed-dead212-corrective213'
    if flag not in arguments:
        return main(arguments)
    need(arguments.count(flag)==1,'one_fixed_corrective_case')
    arguments.remove(flag)
    path=BASE/'corrective213_guard.Source.py'
    need(sha(plain(path))==CORRECTIVE_GUARD_SHA256,'fixed_corrective_guard_source_pin')
    spec=importlib.util.spec_from_file_location('fixed_dead212_corrective213_guard',path)
    guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
    return guard.run(sys.modules[__name__],arguments)


CORRECTIVE_GUARD_SHA256 = '4336db98656d521f6900c29ae166ae3279367c20ad0f3b9aae2f67a3264340db'
if __name__ == "__main__":
    corrective_entry()

