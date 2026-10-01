"""Append-only offline compatibility revalidation; never execute real cashflows."""

import argparse
from contextlib import contextmanager
import importlib.util
import json
import time

import assemble as assembly

HERE = assembly.HERE
CORE = assembly.core
CORE_SHA = "efe138be270f37664cfd3a9c43112e8d82d7df735582a5569951f8d890f17be4"
RECEIPT_SHA = "a71195e63f2563f02514ca3249eac57a5db9b4541ff0025e5796f29df1829217"
FINDING_SHA = "244b25858b7bbcd8b543d9179c3382a5e266b6cfa821573811a39610f7f01868"
OLD_TEST_SHA = "9cc4256eff27667f83e7ea00ead91695fc6f58eb2f61e2ef2f61e90f8e93a0ae"


@contextmanager
def historical_assembler():
    """Replay the pinned original assembler with its retained original core."""
    old_dir = HERE / "cli-binding-preimage"
    old_path = old_dir / "qf_paired_calibration.py"
    assembly.read(old_path, assembly.CORE_SHA)
    spec = importlib.util.spec_from_file_location("paired_preimage_quality_only", old_path)
    old_core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old_core)
    saved = assembly.core, assembly.PAIRED
    try:
        assembly.core, assembly.PAIRED = old_core, old_dir
        yield old_core
    finally:
        assembly.core, assembly.PAIRED = saved


def make():
    assembly.read(assembly.PAIRED / "qf_paired_calibration.py", CORE_SHA)
    assembly.read(assembly.HELPERS / "qf_research_cashflow.py", assembly.HELPER_SHA)
    receipt_raw = assembly.read(HERE / "assembly-receipt.json", RECEIPT_SHA)
    receipt = json.loads(receipt_raw)
    assembly.read(HERE / "assemble.py", receipt["assembler_sha256"])
    assembly.read(HERE / "CORE-COMPATIBILITY-FINDING.json", FINDING_SHA)
    assembly.read(assembly.PAIRED / "TEST-RESULTS.json", OLD_TEST_SHA)
    # Rebuild byte-identically from the 84 frozen inputs before validating with
    # new code. The historical failure and all original artifacts must survive.
    with historical_assembler():
        old_outputs = assembly.make()
        assembly.publish(old_outputs, verify=True)
    assembly.require(old_outputs["assembly-receipt.json"] == receipt_raw, "historical_receipt_changed")
    old_handoff = json.loads(old_outputs["GIBBS-HANDOFF.json"])
    pins = json.loads(old_outputs["task-bound-pins.json"])
    raw = old_outputs[old_handoff["artifact_filename"]]
    bundle = json.loads(raw)
    quality = CORE.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 30)
    assembly.require(quality["no_economic_results_computed"] is True, "unexpected_economic_compute")
    funding = [c for c in bundle["inputs"] if c["kind"] == "funding"]
    inventory = [{"symbol": c["symbol"], "sha256": c["artifact"]["sha256"],
                  "rows": len(json.loads(c["artifact"]["content"])),
                  "raw_rate_types": sorted({r["rateType"] for r in json.loads(c["artifact"]["content"])})}
                 for c in funding]
    assembly.require(sum(i["rows"] for i in inventory) == 81
                     and all(i["raw_rate_types"] == ["Regular"] for i in inventory), "frozen_funding_inventory_changed")
    report = dict(json.loads(old_outputs["quality.json"]),
                  schema="qf_paired_prepared_quality_report_v2",
                  status="CORE_QUALITY_PASS_WITH_DECLARED_METADATA_SCOPE_GAP",
                  core_quality=quality, runtime_core_sha256=CORE_SHA, shared_core_mutated=True,
                  funding_inventory=inventory,
                  supersedes={"path": "quality.json", "sha256": assembly.sha(old_outputs["quality.json"]),
                              "scope": "current compatible-core quality observation only; original failure retained"},
                  changes=["Four fields remain valid; optional rateType accepts only Regular; raw bytes unchanged.",
                           "CLI marker and outer report bind required execution-binding-sha256; pure API unchanged."],
                  real_cashflow_calculated=False, original_artifact_bytes_unchanged=True,
                  original_pins_unchanged=True, formal_acceptance=False)
    handoff = dict(old_handoff, schema="qf_paired_inactive_program_handoff_v2",
                   core_sha256=CORE_SHA, core_quality_pass=True, core_quality_failure=None,
                   quality_file="quality-successor-v2.json",
                   supersedes={"path": "GIBBS-HANDOFF.json", "sha256": assembly.sha(old_outputs["GIBBS-HANDOFF.json"])},
                   cli_required_arguments=["--input", "--input-sha256", "--pins", "--execution-binding-sha256", "--output", "--timeout-seconds"],
                   execution_binding="Worker supplies SHA256(canonical task/allocation/claim binding); receiver checks marker and outer report before any recovery/acceptance.",
                   pure_report_keys=["result", "result_sha256", "result_bytes"],
                   outer_fields_to_validate_then_strip=["metering", "execution_binding_sha256"],
                   recomputation_requires_actual_compute_authority=True,
                   frozen_worker_package_or_deployment_claimed=False)
    outputs = {"quality-successor-v2.json": assembly.dump(report),
               "GIBBS-HANDOFF-successor-v2.json": assembly.dump(handoff)}
    successor = {"schema": "qf_paired_quality_successor_receipt_v1",
        "scope": "LOCAL_BUILDER_QUALITY_ONLY_NOT_ACCEPTANCE",
        "core_sha256": CORE_SHA, "helper_sha256": assembly.HELPER_SHA,
        "revalidator_sha256": assembly.sha(assembly.read(HERE / "revalidate_successor.py")),
        "historical_receipt_sha256": RECEIPT_SHA, "original_finding_sha256": FINDING_SHA,
        "original_test_record_sha256": OLD_TEST_SHA, "source_files_reverified": receipt["source_files_verified"],
        "all_original_output_files_reproduced_unchanged": [
            {"path": name, "sha256": assembly.sha(body), "bytes": len(body)} for name, body in old_outputs.items()],
        "outputs": [{"path": name, "sha256": assembly.sha(body), "bytes": len(body)} for name, body in outputs.items()],
        "no_pnl": True, "no_network": True, "no_dispatch": True, "no_new_authority": True}
    outputs["quality-successor-receipt-v2.json"] = assembly.dump(successor)
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    outputs = make()
    if args.write or args.verify:
        assembly.publish(outputs, verify=args.verify)
    print(json.dumps({"status": "VERIFIED" if args.verify else "WRITTEN" if args.write else "DRY_RUN",
                      "quality": "PASS_WITH_DECLARED_METADATA_SCOPE_GAP", "real_funding_rows": 81,
                      "events": 73, "core_sha256": CORE_SHA, "no_pnl": True,
                      "no_network": True, "admitted": False}, sort_keys=True))


if __name__ == "__main__":
    main()
