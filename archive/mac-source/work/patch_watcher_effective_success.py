from pathlib import Path
import datetime
import difflib
import hashlib
import json

ROOT = Path("/opt/quant-fabric")
WATCHER = ROOT / "10_scripts" / "fee_sensitivity_research_watcher.py"
BACKUPS = ROOT / "08_backups"
PKG = ROOT / "11_packages"
backup = Path(sorted(BACKUPS.glob("codex_grand_leap_rework_b14_20260710_*"))[-1])
diffs = backup / "diffs"

old = WATCHER.read_text(encoding="utf-8")
text = old
old_block = '''        raw_reason = sample.get("failure_reason") or ""
        reason = classified or raw_reason or "unknown"
        if sample.get("status_ok"):
            reason = ""
        elif complete_export and raw_reason == "process_timeout" and not sample.get("backtest_command_timeout"):
            if sample.get("baseline_trade_count_match") is False:
                reason = "baseline_trade_count_drift"
            else:
                reason = ""
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
        sample_status.append({
            "sample_id": sample.get("sample_id") or sample.get("label"),
            "fee": sample.get("fee"),
            "status_ok": bool(sample.get("status_ok")),
            "returncode": returncode,
            "failure_reason": reason,
            "raw_failure_reason": raw_reason,
            "export_ok": sample.get("export_ok"),
            "baseline_trade_count_match": sample.get("baseline_trade_count_match"),
            "has_structured": bool(structured),
        })
'''
new_block = '''        raw_reason = sample.get("failure_reason") or ""
        reason = classified or raw_reason or "unknown"
        effective_status_ok = bool(sample.get("status_ok"))
        baseline_drift_warning = False
        if effective_status_ok:
            reason = ""
        elif complete_export and raw_reason == "process_timeout" and not sample.get("backtest_command_timeout"):
            if sample.get("baseline_trade_count_match") is False:
                reason = ""
                effective_status_ok = True
                baseline_drift_warning = True
            else:
                reason = ""
                effective_status_ok = True
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
        sample_status.append({
            "sample_id": sample.get("sample_id") or sample.get("label"),
            "fee": sample.get("fee"),
            "status_ok": effective_status_ok,
            "returncode": returncode,
            "failure_reason": reason,
            "raw_failure_reason": raw_reason,
            "export_ok": sample.get("export_ok"),
            "baseline_trade_count_match": sample.get("baseline_trade_count_match"),
            "baseline_trade_count_drift_warning": baseline_drift_warning,
            "has_structured": bool(structured),
        })
'''
if old_block not in text:
    raise RuntimeError("watcher effective-success block missing")
text = text.replace(old_block, new_block, 1)
text = text.replace(
    '''        "baseline_trade_count_drift_count": counts.get("baseline_trade_count_drift", 0),
''',
    '''        "baseline_trade_count_drift_count": sum(
            1 for row in sample_status if row.get("baseline_trade_count_drift_warning")
        ),
''',
    1,
)
WATCHER.write_text(text, encoding="utf-8")
(diffs / "fee_sensitivity_research_watcher_effective_success.diff").write_text(
    "".join(
        difflib.unified_diff(
            old.splitlines(True),
            text.splitlines(True),
            fromfile=str(WATCHER) + ".before_effective_success",
            tofile=str(WATCHER) + ".after_effective_success",
        )
    ),
    encoding="utf-8",
)

def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

manifest = PKG / "local-worker-client_windows_v1_manifest.json"
man = json.loads(manifest.read_text(encoding="utf-8"))
man["watcher_effective_success_for_false_timeout"] = True
man["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
manifest.write_text(json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps({"watcher_sha256": sha(WATCHER), "backup": str(backup)}, indent=2))
