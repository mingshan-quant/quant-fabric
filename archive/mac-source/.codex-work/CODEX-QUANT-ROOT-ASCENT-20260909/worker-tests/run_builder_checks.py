"""Generate a hash-bound local Builder receipt; optional primary-source check."""

import argparse
import hashlib
import io
import json
import platform
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "worker-candidate"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-official", action="store_true")
    args = parser.parse_args()
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(
        unittest.defaultTestLoader.discover(str(HERE), pattern="test_*.py"))
    from test_cashflow import WorkerIntegrationTests, base_module, cf, exported, params, trade
    control = WorkerIntegrationTests()
    control.setUp()
    controls = []
    for label, rows in (("long_credit", [trade()]), ("short_debit", [trade(True, "-3")]), ("zero", [])):
        old = control.extract(control.base, exported(rows), params())
        new = control.extract(control.worker, exported(rows), params())
        report = new.pop("trade_cashflow_evidence")
        controls.append({
            "label": label, "all_legacy_fields_unchanged": old == new,
            "native_profit_total_abs": old["profit_total_abs"],
            "legacy_fee_estimate": old["fee_estimate"],
            "cashflow_totals": report["totals"],
            "cashflow_sha256": report["canonical_sha256"],
            "complete": report["complete"], "status": report["status"],
        })
    receipt = {
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "builder_side": True,
        "independent_acceptance": False, "live_windows_cim_tested": False,
        "production_or_protected_outcomes_read": False, "remote_writes": False,
        "python": sys.version, "platform": platform.platform(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tests_run": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "skipped": len(result.skipped),
        "status": "PASS" if result.wasSuccessful() else "FAIL",
        "base_worker_version": base_module.VERSION, "synthetic_baseline_controls": controls,
    }
    if args.verify_official:
        from verify_official_sources import verify
        receipt["official_source_verification"] = verify()
    files = sorted((ROOT / "worker-candidate").glob("*")) + sorted(HERE.glob("*.py"))
    files.append(ROOT / "worker-base" / "local_worker_client.py")
    receipt["file_sha256"] = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in files if path.is_file()
    }
    (HERE / "builder_results.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (HERE / "test_results.txt").write_text(log.getvalue(), encoding="utf-8")
    print(json.dumps({"status": receipt["status"], "tests_run": result.testsRun,
                      "receipt": str(HERE / "builder_results.json"),
                      "official_sources_verified": args.verify_official}, sort_keys=True))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
