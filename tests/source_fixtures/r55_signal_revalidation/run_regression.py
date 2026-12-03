"""Portable stdlib-only runner; explicit original-source root, no network."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest



def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--source-root", type=Path, required=True,
                        help="Checkout containing the four pinned c6f467f3 source blobs")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.source_root.resolve()
    module_path = args.candidate_root.resolve() / "executor/opportunity_revalidation.py"
    spec = importlib.util.spec_from_file_location("signal_revalidation", module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["signal_revalidation"] = module
    spec.loader.exec_module(module)
    import test_signal_revalidation as T
    verified = {}
    for relative, expected in T.SOURCE_PINS.items():
        raw = (root / relative).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if actual != expected:
            raise SystemExit("SOURCE_PIN_MISMATCH " + relative + " expected=" + expected + " actual=" + actual)
        verified[relative] = actual
    os.environ["QF_FROZEN_SOURCE"] = str(root)
    suite = unittest.defaultTestLoader.loadTestsFromModule(T)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    here = Path(__file__).resolve().parent
    summary = {
        "scope": "offline no-create opportunity revalidation; not production acceptance",
        "source_commit": "c6f467f3db52e605e2b6016af286c44bfa34cc46",
        "verified_source_blobs": verified,
        "tests_run": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "skipped": len(result.skipped),
        "passed": result.wasSuccessful() and not result.skipped,
        "prototype_sha256": hashlib.sha256(module_path.read_bytes()).hexdigest(),
        "test_sha256": hashlib.sha256(Path(T.__file__).read_bytes()).hexdigest(),
        "venue_calls": 0, "existing_production_callers_changed": False,
        "candidate_module": "executor/opportunity_revalidation.py",
    }
    if args.output:
        args.output.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
