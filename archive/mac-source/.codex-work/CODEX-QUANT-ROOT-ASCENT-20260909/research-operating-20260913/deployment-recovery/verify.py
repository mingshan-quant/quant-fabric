"""Run unchanged parent cases against successor, with durable local-only evidence."""
from datetime import datetime, timezone
import difflib
import hashlib
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(path):
    raw = path.read_bytes()
    return {"path": str(path), "bytes": len(raw), "sha256": sha(raw)}


def put(path, data):
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def main():
    at = datetime.now(timezone.utc)
    out = HERE / ("proof-" + at.strftime("%Y%m%dT%H%M%S%fZ"))
    out.mkdir()
    preimage = HERE / "preimage"
    preimage.mkdir(exist_ok=True)
    originals = [HERE.parent / "deploy_hub_delta.py", HERE.parent / "test_deploy_hub_delta.py"]
    before = [identity(path) for path in originals]
    assert before[0]["sha256"] == "5c892eca31949d7cc50ba35debdc4e575303e3249d00f8dfd3d5e7c3bdd45aaa"
    for path in originals:
        dest = preimage / path.name
        raw = path.read_bytes()
        if dest.exists():
            assert dest.read_bytes() == raw
        else:
            with dest.open("xb") as handle:
                handle.write(raw)
    sources = [HERE / name for name in ("deploy_hub_delta.py", "test_receipt_recovery.py", "verify.py")]
    source_before = [identity(path) for path in sources]
    cases = importlib.import_module("test_receipt_recovery")
    loader = unittest.TestLoader()
    parent = loader.loadTestsFromModule(cases.original)
    assert parent.countTestCases() == 6
    added = loader.loadTestsFromTestCase(cases.ReceiptRecoveryTests)
    names = [test.id() for group in parent for test in group] + [test.id() for test in added]
    suite = unittest.TestSuite([parent, added])
    stream = io.StringIO()
    # Original fixtures also stay below the only owned directory, never /opt or a live root.
    with tempfile.TemporaryDirectory(prefix="fixtures-", dir=HERE) as scratch:
        old_tempdir = tempfile.tempdir
        tempfile.tempdir = scratch
        try:
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
        finally:
            tempfile.tempdir = old_tempdir
    after = [identity(path) for path in originals]
    source_after = [identity(path) for path in sources]
    put(out / "tests.json", {"at": at.isoformat(), "python": sys.version,
        "executable": sys.executable, "success": result.wasSuccessful(), "run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors), "original_cases": 6,
        "test_ids": names, "raw_output": stream.getvalue(), "injection_proof": cases.PROOF,
        "parent_unchanged": before == after, "tested_sources_stable": source_before == source_after,
        "scope": "LOCAL_TEMP_FILESYSTEM_AND_FRESH_PYTHON_BEHAVIOR_ONLY",
        "hub_writes": False, "independent_acceptance": False, "economic_attempts": 0})
    patch_text = "".join(difflib.unified_diff(
        originals[0].read_text().splitlines(True), sources[0].read_text().splitlines(True),
        fromfile="preimage/deploy_hub_delta.py", tofile="deploy_hub_delta.py"))
    with (out / "CHANGESET.patch").open("x") as handle:
        handle.write(patch_text)
    ok = result.wasSuccessful() and before == after and source_before == source_after
    put(out / "manifest.json", {"at": at.isoformat(),
        "status": "READY_FOR_MAIN_INTEGRATION" if ok else "BUILDER_TEST_FAILED",
        "parent_identity": before, "raw_preimages": [identity(preimage / p.name) for p in originals],
        "successor_sources": source_after,
        "proof": identity(out / "tests.json"), "patch": identity(out / "CHANGESET.patch"),
        "independent_acceptance": False, "live_deployment": False})
    print(stream.getvalue())
    print(json.dumps({"success": ok, "manifest": identity(out / "manifest.json")}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
