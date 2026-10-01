"""Run existing 21 tests plus the supplement; all fixture writes stay in R8.

Retain test fixtures rather than deleting anything. No guard execution, no Hub,
no network. The original test source and its HERE are unchanged; only its
TemporaryDirectory implementation is replaced with a retained R8 context.
"""
import datetime
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
HERE = Path(__file__).resolve().parent
CAPACITY = HERE.parent
ASCENT = HERE.parents[2]
MISSION = ASCENT.parent
D73 = ASCENT / "continuation-20260928-r71-r3"
PINS = {
    CAPACITY / "project_cache_summary.py": "b55fa1258d1befcb85190a33253b2c23d23cbdcfd234328a672ff652c14c0e0c",
    CAPACITY / "test_project_cache_summary.py": "29614b3e0c8845abbaf9ea29931a06019bc293dbae844a91956ae7b027e6b592",
    CAPACITY / "candidate-inputs.json": "51e5931ea3b2c8ee519191e90621ea91df5958effa336ee47e5d8a66e686d577",
    D73 / "consumer-proof/pre_mutation_consumer_proof.py": "add017402c6fd937bb45054825822984f9eea2338652c795ebe6777464c4e1ce",
    D73 / "consumer-proof/semantic_edges.py": "1debf39e33804a1fecec385752cc7688c5f4d51cdf80f03dedd170c42a56ed3e",
    D73 / "consumer-proof/legacy_guard.py": "21462bcf9f703388bbf06d9fb8ec5355348aab8cb0ff8635487ec3355649f2a0",
    D73 / "native-run/consumer-proof-independent-review-successor.md": "0a8d6d1ef2045ea3a191908c1d380d1abd901026162eaa51d20d9e2903041939",
    D73 / "consumer-proof/repair-F1-F4-tests-03-PASS.txt": "a7e334268174b8650717911718239ac388ac99b6ec1cb4baf50e6e9a226678e8",
    MISSION / "storage/weekly-minimal/maintenance_retention_v2.py": "b078126b8e688c8931c1c3f94cd47f14a632266bfae874deddcf4ac6211d705c",
}
SOURCES = list(PINS) + [CAPACITY / "closure-intake.md", CAPACITY / "independent-r5/capacity-audit.md",
                          ASCENT / "continuation-20260928-r71-r2/hub-evidence-index.json"]


def within(path):
    if isinstance(path, int):
        return False
    return Path(path).resolve().is_relative_to(HERE)


def audit(event, args):
    if event == "open":
        name, mode, flags = args
        if (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)) and not within(name):
            raise PermissionError("R8_only_write_boundary")
    if event in {"os.remove", "os.rmdir", "os.rename"}:
        raise PermissionError("no_asset_deletion_or_rename")
    if event == "os.mkdir" and not within(args[0]):
        raise PermissionError("R8_only_directory_boundary")
    if event in {"os.symlink", "os.link"} and not within(args[1]):
        raise PermissionError("R8_only_link_destination")
    if event.startswith("socket.") or event in {"os.system", "os.exec", "os.posix_spawn"}:
        raise PermissionError("offline_only")
    if event == "subprocess.Popen":
        argv = args[1]
        if argv[:3] != [sys.executable, "-B", str(CAPACITY / "project_cache_summary.py")]:
            raise PermissionError("only_existing_projector_CLI_tests_allowed")


def snapshot():
    rows = []
    for path in SOURCES:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if path in PINS and PINS[path] != digest:
            raise ValueError("source_pin_mismatch:" + str(path))
        rows.append({"path": str(path), "sha256": digest, "bytes": len(raw),
                     "expected_pin_verified": path in PINS})
    return rows


class RetainedTemporaryDirectory:
    def __init__(self, *args, **kwargs):
        self.name = tempfile.mkdtemp(prefix="retained-fixture-", dir=HERE)

    def __enter__(self):
        return self.name

    def __exit__(self, *args):
        return False


def main():
    sys.addaudithook(audit)
    before = snapshot()
    spec = importlib.util.spec_from_file_location("original_projector_tests", CAPACITY / "test_project_cache_summary.py")
    original = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(original)
    import test_audit_supplement
    import audit_supplement as supplement
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(original),
                               unittest.defaultTestLoader.loadTestsFromModule(test_audit_supplement)])
    stream = io.StringIO()
    with patch.object(tempfile, "TemporaryDirectory", RetainedTemporaryDirectory):
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (HERE / "tests.log").write_text(stream.getvalue())
    after = snapshot()
    assert before == after, "original_source_changed_during_tests"
    # Real cross-directory hardlinks, retained in R8, never touching candidate data.
    directory = Path(tempfile.mkdtemp(prefix="retained-hardlinks-", dir=HERE))
    (directory / "a").mkdir()
    (directory / "b").mkdir()
    first, second = directory / "a/data", directory / "b/data"
    raw = b"x" * 4096
    first.write_bytes(raw)
    os.link(first, second)
    records = []
    for path in (first, second):
        info = path.stat()
        record = {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                  "regular_file": True, "protected": False, "read_required": False}
        record.update({key: getattr(info, "st_" + key) for key in
                       ("dev", "ino", "nlink", "blocks", "size", "mtime_ns", "ctime_ns")})
        records.append(record)
    one = supplement.link_accounting(records[:1])
    both = supplement.link_accounting(records)
    assert one["potential_allocated_bytes"] == 0
    assert both["potential_allocated_bytes"] == records[0]["blocks"] * 512
    receipt = {"schema": "capacity_r8_local_diagnostic_receipt_v1",
               "recorded_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "scope": "BUILDER_OFFLINE_ONLY_NOT_ACCEPTANCE", "tests_run": result.testsRun,
               "tests_successful": result.wasSuccessful(), "failures": len(result.failures),
               "errors": len(result.errors), "original_sources_unchanged": before == after,
               "sources": before, "real_hardlinks": {"records": records, "one_name": one, "both_names": both},
               "capacity_retained_stage_sample_not_fresh_hub": supplement.capacity_gap(31924109312, 8022142976, 1695825920),
               "test_log_sha256": hashlib.sha256(stream.getvalue().encode()).hexdigest(),
               "hub_access": False, "guard_executed": False, "acceptance_signed": False,
               "consumer_patch_deployable": False, "candidate_safe_flags_changed": False,
               "source_write_boundary": str(HERE), "fixture_cleanup": "RETAINED_NO_DELETION"}
    (HERE / "verification.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(stream.getvalue())
    print(json.dumps({"tests": result.testsRun, "passed": result.wasSuccessful(),
                      "source_pins_verified": len(PINS), "original_sources_unchanged": before == after,
                      "real_hardlink_allocation_controls": "PASS"}))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
