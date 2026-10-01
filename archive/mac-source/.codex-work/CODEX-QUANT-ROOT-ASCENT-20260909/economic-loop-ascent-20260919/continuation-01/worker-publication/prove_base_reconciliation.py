"""Prove the exact two-file correction and rollback locally, without Hub writes."""
import argparse
import difflib
import json
from pathlib import Path
import tempfile

import prepare_publication as prep

HERE = Path(__file__).resolve().parent
STALE = {
    "deepseek_harness_canary.py": "d1775f2f21128b556844b140625c578bafa188ebdf9a5f66bd206a5f87c9bf69",
    "local_worker_client.py": "7c4dac6959e80a0ad2787407143ebffe4f38b5b3bc80fdbfbd64d0c27aae643c",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observation-directory", type=Path, required=True)
    args = parser.parse_args()
    out = args.observation_directory.resolve()
    prep.require(out.is_relative_to(HERE / "base-divergence"), "observation_scope")
    observation_raw = prep.read(out / "read-only-observation.json")
    observation = json.loads(observation_raw)
    for key, wanted in (("root_sha256", prep.ROOT_SHA), ("archive_sha256", prep.BASE_PINS["archive"]),
                        ("manifest_sha256", prep.BASE_PINS["manifest"])):
        prep.require(observation[key] == observation["end_pins"][key] == wanted, "observation_pin_mismatch")
    pub = prep.module(HERE / "targets/v122/publish_worker_v122.py")
    base_dir = HERE / "targets/v122/base-v120"
    old = pub.decode_release(prep.read(base_dir / (prep.NAME + "_v120.zip")),
                             prep.read(base_dir / (prep.NAME + "_v120_manifest.json")), 120, prep.BASE_PINS)
    retained_client = prep.read(prep.PARITY / "preimage/11_packages" / prep.NAME / "local_worker_client.py")
    stale = {"local_worker_client.py": retained_client,
             "deepseek_harness_canary.py": prep.read(out / "live.deepseek_harness_canary.py")}
    mismatches = [n for n, item in observation["members"].items() if not item.get("live_zip_match")]
    prep.require(set(mismatches) == set(STALE), "unexpected_live_divergence")
    for name, raw in stale.items():
        prep.require(prep.sha(raw) == observation["members"][name]["live_sha256"] == STALE[name], "stale_identity")
        prep.require(observation["members"][name]["read_stable"], "unstable_live_file")
        prep.freeze(out / "preimage-custody" / name, raw)
        prep.freeze(out / "expected120" / name, old.members[name])
        diff = "".join(difflib.unified_diff(raw.decode().splitlines(keepends=True),
                      old.members[name].decode().splitlines(keepends=True),
                      fromfile="observed-live/" + name, tofile="pinned-package120/" + name))
        prep.freeze(out / (name + ".patch"), diff.encode())
    fixture_results = {}
    with tempfile.TemporaryDirectory(prefix=".reconcile-fixture-", dir=HERE) as temporary:
        temp = Path(temporary)
        root = temp / "root"
        packages = root / "11_packages"
        (packages / prep.NAME).mkdir(parents=True)
        (packages / pub.LOCK).touch()
        (root / "00_root_seed").mkdir()
        root_raw = b'{"fixture":"isolated-root-not-production"}\n'
        (root / pub.ROOT_POINTER).write_bytes(root_raw)
        for relative, raw in old.files().items():
            (packages / relative).write_bytes(raw)
        for name, raw in stale.items():
            (packages / prep.NAME / name).write_bytes(raw)
        before = {p: p.read_bytes() for p in packages.rglob("*") if p.is_file()}
        def dryrun():
            return pub.operate(root, HERE / "targets/v122/stage-v122", temp / "unused-publication-state",
                               prep.sha(root_raw), "dry-run", gate=lambda: {"dispatch_eligible": True})
        try:
            dryrun()
            raise AssertionError("expected_real_divergence_not_reproduced")
        except pub.Refused as error:
            prep.require("source_zip_manifest_mismatch" in str(error), "wrong_reproduction_failure")
            fixture_results["before"] = str(error)
        preimage = temp / "two-file-preimage"
        preimage.mkdir()
        for name, raw in stale.items():
            (preimage / name).write_bytes(raw)
        with pub.publication_lock(packages):
            for name in sorted(stale):
                path = packages / prep.NAME / name
                prep.require(prep.sha(path.read_bytes()) == STALE[name], "fixture_CAS_changed")
                pub.atomic(path, old.members[name], temp_dir=preimage)
        pub.current_release(packages, 120)
        fixture_results["after_exact_two_file_restore"] = dryrun()
        prep.require(not (temp / "unused-publication-state").exists(), "dry_run_wrote_state")
        with pub.publication_lock(packages):
            for name in sorted(stale):
                path = packages / prep.NAME / name
                prep.require(path.read_bytes() == old.members[name], "rollback_CAS_changed")
                pub.atomic(path, (preimage / name).read_bytes(), temp_dir=preimage)
        prep.require({p: p.read_bytes() for p in packages.rglob("*") if p.is_file()} == before,
                     "fixture_rollback_not_exact")
        try:
            dryrun()
            raise AssertionError("expected_restored_original_divergence")
        except pub.Refused as error:
            fixture_results["after_rollback"] = str(error)
        prep.require((root / pub.ROOT_POINTER).read_bytes() == root_raw, "root_modified")
        fixture_results["complete_original_tree_restored"] = True
    historical_path = prep.PARITY / "production-read-only-final.json"
    historical_raw = prep.read(historical_path)
    historical = json.loads(historical_raw)
    prep.require(all(historical["files"]["11_packages/" + prep.NAME + "/" + n] == digest
                     for n, digest in STALE.items()), "historical_source_identity_mismatch")
    plan = {
        "schema_version": "base120_shadow_source_reconciliation_v1",
        "fact_cutoff": observation["at"], "status": "READ_ONLY_CAUSE_PROVEN_LOCAL_RECONCILIATION_AND_ROLLBACK_PASS",
        "root_cause": "Published120 ZIP/manifest and authenticated Worker120 agree; Hub extraction retains older118 client identity and pre-predicate-fix helper.",
        "publisher_CAS_behavior": "CORRECT_FAIL_CLOSED; no pins or guards relaxed",
        "historical_same_divergence_at": historical["at"],
        "historical_observation_sha256": prep.sha(historical_raw),
        "causing_writer_or_original_deployment_event": "NOT_PROVEN; current bytes and preexisting divergence proven",
        "observation_sha256": prep.sha(observation_raw), "root_sha256": prep.ROOT_SHA,
        "unchanged_zip_and_manifest": prep.BASE_PINS, "worker": observation["worker"],
        "member_transitions": {n: {"from_sha256": STALE[n], "to_sha256": prep.sha(old.members[n]),
                                  "observed_stat": observation["members"][n]["stat"]} for n in sorted(STALE)},
        "other_24_members": "EXACT_PACKAGE120_MATCH", "candidate122_package_unchanged": True,
        "local_tests": fixture_results, "local_fixture_gate": "STUB_ELIGIBLE_NOT_PRODUCTION_GOVERNANCE_PROOF",
        "main_owned_corrective_path": [
            "Retain this evidence and the two original bytes; preserve new live preimage, modes, owner and exact full-tree inventory before mutation.",
            "Hold existing package publication lock; revalidate Root/ZIP/manifest and actual idle eligibility through the native gate; refuse extra paths or any unexpected byte identity.",
            "Recheck both stale hashes exactly. Atomically replace only these two extraction files from the fixed120 ZIP using same-filesystem temp/fsync/replace; preserve modes and owner.",
            "Keep ZIP, manifest, Root, ledgers and worker pointer untouched. Verify all26 extraction members now exactly equal the pinned120 release.",
            "Run unchanged122 publisher dry-run. Use a successor dry-run evidence filename; the previous failed immutable receipt must not be overwritten.",
            "Then main may perform its ordinary120->122 publication and native update; this helper has not done either.",
            "Before122 publication only, corrective rollback restores both exact preimage bytes under lock/CAS. This intentionally returns the observed historical split, not an accepted coherent release.",
        ],
        "preimage_custody": {n: prep.sha(stale[n]) for n in sorted(stale)},
        "production_writes": 0, "tasks_created": 0, "activation": False, "independent_acceptance": False,
    }
    raw = prep.enc(plan) + b"\n"
    prep.freeze(out / "diagnosis-and-corrective-plan.json", raw)
    print(json.dumps({"path": str(out / "diagnosis-and-corrective-plan.json"), "sha256": prep.sha(raw),
                      "local_tests": fixture_results}, indent=2))


if __name__ == "__main__":
    main()
