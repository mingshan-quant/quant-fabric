from pathlib import Path
import datetime
import difflib
import hashlib
import json
import shutil
import stat
import zipfile


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BACKUPS = ROOT / "08_backups"
PKG = ROOT / "11_packages"
SCRIPTS = ROOT / "10_scripts"
LEDGERS = ROOT / "14_ledgers"
TS = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")

backup = BACKUPS / ("codex_grand_leap_rework_b14_20260710_" + TS)
pre = backup / "preimage"
diffs = backup / "diffs"
post = backup / "postimage"
for d in (pre, diffs, post):
    d.mkdir(parents=True, exist_ok=True)

worker_paths = [
    PKG / "local-worker-client_windows_v1" / "local_worker_client.py",
    PKG / "local-worker-client_v1" / "local_worker_client.py",
    PKG / "local-worker-client_v1_1" / "local_worker_client.py",
]
watcher = SCRIPTS / "fee_sensitivity_research_watcher.py"
manifest_path = PKG / "local-worker-client_windows_v1_manifest.json"
zip_path = PKG / "local-worker-client_windows_v1.zip"
schema29 = PKG / "handler_schemas" / "freqtrade_fee_sensitivity_v1123_29.schema.json"
state_path = LEDGERS / "fee_sensitivity_research_state.json"


def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def backup_preimage():
    files = worker_paths + [watcher, manifest_path, zip_path, schema29, state_path]
    pre_shas = {}
    for p in files:
        if not p.exists():
            continue
        rel = p.relative_to(ROOT)
        dest = pre / str(rel).replace("/", "__")
        shutil.copy2(str(p), str(dest))
        pre_shas[str(p)] = {"sha256": sha(p), "size": p.stat().st_size}
    (pre / "SHA256SUMS.before.json").write_text(
        json.dumps(pre_shas, indent=2, sort_keys=True), encoding="utf-8"
    )
    return pre_shas


NEW_CLASSIFIER = '''    def _classify_process_failure_text(self, stdout="", stderr="", rc=None):
        text = f"{stdout or ''}\\n{stderr or ''}".lower()
        if "untrusted" in text and ("mount" in text or "装入点" in text):
            return "worker_path_junction_untrusted_mount"
        if "winerror 448" in text or "不受信任的装入点" in text:
            return "worker_path_junction_untrusted_mount"
        if (
            "exchangeinfo" in text
            or "fetch_markets" in text
            or "load_markets" in text
            or "could not load markets" in text
            or "exchangenotavailable" in text
        ):
            if "testnet.binancefuture.com" in text:
                return "exchange_testnet_market_metadata_unreachable"
            if "fapi.binance.com" in text or "binanceusdm" in text:
                return "exchange_market_metadata_unreachable"
            return "exchange_market_metadata_unreachable"
        # Freqtrade prints benign timeout-shaped labels such as unfilledtimeout
        # and Entry/Exit Timeouts in successful reports. Treat only process or
        # transport timeout evidence as process_timeout.
        hard_timeout_markers = (
            "process_timeout",
            "subprocess.timeout",
            "subprocess timed out",
            "timeout expired",
            "timed out after",
            "command timed out",
            "read timed out",
            "connection timed out",
            "request timed out",
            "operation timed out",
        )
        benign_timeout_markers = (
            "unfilledtimeout",
            "entry/exit timeouts",
            "entry timeouts",
            "exit timeouts",
            "timeout_count",
            "exit_timeout_count",
            "entry_timeout_count",
        )
        if rc == 124:
            return "process_timeout"
        if any(marker in text for marker in hard_timeout_markers):
            if not any(marker in text for marker in benign_timeout_markers):
                return "process_timeout"
        if "jwt_secret_key" in text or "ws_token" in text or (
            "api_server" in text and "too short" in text
        ):
            return "config_schema_error"
        if "no data found" in text or "no history for" in text or "no pair data" in text:
            return "no_data_found"
        if "configuration" in text or "invalid" in text or "operationalexception" in text:
            return "config_error"
        if rc not in (0, None):
            return "returncode_nonzero"
        return ""
'''


def replace_indented_function(text, name, new_src):
    marker = "    def " + name + "("
    start = text.find(marker)
    if start < 0:
        raise RuntimeError("missing function " + name)
    end = text.find("\n    def ", start + 1)
    if end < 0:
        raise RuntimeError("missing next function after " + name)
    return text[:start] + new_src + text[end + 1 :]


def patch_worker(path):
    old = path.read_text(encoding="utf-8")
    text = old
    text = text.replace('VERSION = "1.1.23.29"', 'VERSION = "1.1.23.30"')
    if (
        '"fee_sensitivity_cache_control_v1123_29",' in text
        and '"freqtrade_fee_sensitivity_v1123_30",' not in text
    ):
        text = text.replace(
            '"fee_sensitivity_cache_control_v1123_29",',
            '"fee_sensitivity_cache_control_v1123_29",\n'
            '    "freqtrade_fee_sensitivity_v1123_30",\n'
            '    "fee_sensitivity_false_timeout_guard_v1123_30",\n'
            '    "fee_sensitivity_cross_sample_trade_count_guard_v1123_30",\n'
            '    "fee_sensitivity_baseline_drift_warning_v1123_30",',
        )
    text = replace_indented_function(text, "_classify_process_failure_text", NEW_CLASSIFIER)

    anchor = '''            export_ok = bool(
                sub.get("backtest_result_file")
'''
    repl = '''            baseline_trade_count_drift = bool(expected_trades > 0 and not trade_count_match)
            export_ok = bool(
                sub.get("backtest_result_file")
'''
    if anchor not in text:
        raise RuntimeError("missing export_ok anchor in " + str(path))
    text = text.replace(anchor, repl, 1)

    old_block = '''            sample_ok = bool(
                (handler_status_ok or completion_salvage_reason)
                and safety_checks_ok
                and export_ok
                and fee_injected
                and trade_count_match
                and structured_complete
            )
            results.append({
'''
    new_block = '''            sample_ok = bool(
                (handler_status_ok or completion_salvage_reason)
                and safety_checks_ok
                and export_ok
                and fee_injected
                and structured_complete
            )
            sample_failure_reason = ""
            if not sample_ok:
                sample_failure_reason = classified_failure or "fee_sensitivity_sample_incomplete"
                if not export_ok:
                    sample_failure_reason = sample_failure_reason or "export_missing"
                elif not structured_complete:
                    sample_failure_reason = sample_failure_reason or "structured_fields_incomplete"
                elif not fee_injected:
                    sample_failure_reason = sample_failure_reason or "fee_argument_missing"
            results.append({
'''
    if old_block not in text:
        raise RuntimeError("missing sample_ok block in " + str(path))
    text = text.replace(old_block, new_block, 1)

    text = text.replace(
        '''                "baseline_trade_count_match": trade_count_match,
                "failure_reason": "" if sample_ok else classified_failure,
''',
        '''                "baseline_trade_count_match": trade_count_match,
                "baseline_trade_count_drift": baseline_trade_count_drift,
                "failure_reason": sample_failure_reason,
''',
        1,
    )

    old_block2 = '''        failure_summary = self._fee_sensitivity_failure_summary(
            [row for row in results if not row.get("status_ok")]
        )
        result_status = (
            "success"
            if results and all(row.get("status_ok") for row in results)
            else "partial"
            if any((row.get("structured_backtest_result") or {}) for row in results)
            else "failed"
        )
        evidence = {
            "status_ok": bool(results) and all(row.get("status_ok") for row in results),
'''
    new_block2 = '''        sample_trade_counts = [
            int((row.get("structured_backtest_result") or {}).get("total_trades") or 0)
            for row in results
            if (row.get("structured_backtest_result") or {}).get("total_trades") is not None
        ]
        cross_sample_trade_counts_match = bool(sample_trade_counts) and len(set(sample_trade_counts)) == 1
        all_baseline_trade_counts_match = (
            bool(results) and all(row.get("baseline_trade_count_match") for row in results)
        )
        fee_sensitivity_comparable = bool(results) and all(
            row.get("status_ok") for row in results
        ) and cross_sample_trade_counts_match
        non_ok_rows = [row for row in results if not row.get("status_ok")]
        failure_summary = self._fee_sensitivity_failure_summary(non_ok_rows)
        if results and all(row.get("status_ok") for row in results) and not cross_sample_trade_counts_match:
            failure_summary = {
                "failure_class": "cross_sample_trade_count_mismatch",
                "failure_counts": {"cross_sample_trade_count_mismatch": 1},
                "retryable": False,
                "retry_after_seconds": 0,
                "blocked_by": [],
                "next_action": "inspect_fee_sensitivity_sample_lineage",
            }
        result_status = (
            "success"
            if fee_sensitivity_comparable
            else "partial"
            if any((row.get("structured_backtest_result") or {}) for row in results)
            else "failed"
        )
        evidence = {
            "status_ok": fee_sensitivity_comparable,
'''
    if old_block2 not in text:
        raise RuntimeError("missing failure_summary block in " + str(path))
    text = text.replace(old_block2, new_block2, 1)

    text = text.replace(
        '''            "capability": "freqtrade_fee_sensitivity_v1123_29",
            "capability_version": "freqtrade_fee_sensitivity_v1123_29",
''',
        '''            "capability": "freqtrade_fee_sensitivity_v1123_30",
            "capability_version": "freqtrade_fee_sensitivity_v1123_30",
''',
        1,
    )
    text = text.replace(
        '''            "handler_schema": "freqtrade_fee_sensitivity_v1123_29",
            "wall_clock_success_decoupled": True,
''',
        '''            "handler_schema": "freqtrade_fee_sensitivity_v1123_29",
            "wall_clock_success_decoupled": True,
            "false_process_timeout_guard": True,
            "sample_trade_counts": sample_trade_counts,
            "cross_sample_trade_counts_match": cross_sample_trade_counts_match,
            "all_cross_sample_trade_counts_match": cross_sample_trade_counts_match,
            "all_baseline_trade_counts_match": all_baseline_trade_counts_match,
            "baseline_trade_count_warning": "" if all_baseline_trade_counts_match else "baseline_trade_count_drift_not_fee_sample_failure",
            "fee_sensitivity_comparable": fee_sensitivity_comparable,
''',
        1,
    )
    text = text.replace(
        '''            "all_trade_counts_match": all(
                row.get("baseline_trade_count_match") for row in results
            ),
''',
        '''            "all_trade_counts_match": cross_sample_trade_counts_match,
            "all_baseline_trade_counts_match": all_baseline_trade_counts_match,
''',
        1,
    )
    if text == old:
        raise RuntimeError("no change in " + str(path))
    path.write_text(text, encoding="utf-8")
    diff_path = diffs / (path.parent.name + "__" + path.name + ".diff")
    diff_path.write_text(
        "".join(
            difflib.unified_diff(
                old.splitlines(True),
                text.splitlines(True),
                fromfile=str(path) + ".before",
                tofile=str(path) + ".after",
            )
        ),
        encoding="utf-8",
    )


WATCHER_CLASSIFY = '''def classify_text(text, rc=None):
    blob = str(text or "").lower()
    if "untrusted" in blob and ("mount" in blob or "装入点" in blob):
        return "worker_path_junction_untrusted_mount"
    if "winerror 448" in blob or "不受信任的装入点" in blob:
        return "worker_path_junction_untrusted_mount"
    if (
        "exchangeinfo" in blob
        or "fetch_markets" in blob
        or "load_markets" in blob
        or "could not load markets" in blob
        or "exchangenotavailable" in blob
    ):
        if "testnet.binancefuture.com" in blob:
            return "exchange_testnet_market_metadata_unreachable"
        return "exchange_market_metadata_unreachable"
    hard_timeout_markers = (
        "process_timeout",
        "subprocess.timeout",
        "subprocess timed out",
        "timeout expired",
        "timed out after",
        "command timed out",
        "read timed out",
        "connection timed out",
        "request timed out",
        "operation timed out",
    )
    benign_timeout_markers = (
        "unfilledtimeout",
        "entry/exit timeouts",
        "entry timeouts",
        "exit timeouts",
        "timeout_count",
        "exit_timeout_count",
        "entry_timeout_count",
    )
    if rc == 124:
        return "process_timeout"
    if any(marker in blob for marker in hard_timeout_markers):
        if not any(marker in blob for marker in benign_timeout_markers):
            return "process_timeout"
    if "jwt_secret_key" in blob or "ws_token" in blob:
        return "config_schema_error"
    if "configuration" in blob or "operationalexception" in blob:
        return "config_error"
    if "no_backtest_export_file_found" in blob:
        return "export_missing"
    return ""
'''


def patch_watcher():
    old = watcher.read_text(encoding="utf-8")
    text = old.replace(
        'SOURCE = "fee_sensitivity_research_watcher_v2"',
        'SOURCE = "fee_sensitivity_research_watcher_v3"',
    )
    start = text.find("def classify_text(")
    end = text.find("\n\ndef classify_attempt", start)
    if start < 0 or end < 0:
        raise RuntimeError("watcher classify_text anchors missing")
    text = text[:start] + WATCHER_CLASSIFY + text[end + 2 :]
    old_attempt = '''def classify_attempt(doc):
    samples = [row for row in doc.get("samples") or [] if isinstance(row, dict)]
    counts = {}
    sample_status = []
    any_structured = False
    for sample in samples:
        structured = sample.get("structured_backtest_result") or {}
        any_structured = any_structured or bool(structured)
        classified = classify_text(
            "\\n".join(
                str(sample.get(key) or "")
                for key in ("stdout_tail", "stderr_tail", "parse_error")
            )
        )
        reason = (
            classified
            or sample.get("failure_reason")
            or "unknown"
        )
        if sample.get("status_ok"):
            reason = ""
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
        sample_status.append({
            "sample_id": sample.get("sample_id") or sample.get("label"),
            "fee": sample.get("fee"),
            "status_ok": bool(sample.get("status_ok")),
            "returncode": sample.get("returncode"),
            "failure_reason": reason,
            "has_structured": bool(structured),
        })
'''
    new_attempt = '''def classify_attempt(doc):
    samples = [row for row in doc.get("samples") or [] if isinstance(row, dict)]
    counts = {}
    sample_status = []
    any_structured = False
    for sample in samples:
        structured = sample.get("structured_backtest_result") or {}
        any_structured = any_structured or bool(structured)
        returncode = sample.get("returncode")
        classified = classify_text(
            "\\n".join(
                str(sample.get(key) or "")
                for key in ("stdout_tail", "stderr_tail", "parse_error")
            ),
            returncode,
        )
        field_completeness = sample.get("field_completeness") or {}
        fields_complete = (
            all(field_completeness.values())
            if isinstance(field_completeness, dict) and field_completeness
            else bool(structured)
        )
        complete_export = bool(
            structured
            and sample.get("export_ok") is True
            and returncode == 0
            and fields_complete
        )
        raw_reason = sample.get("failure_reason") or ""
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
    if old_attempt not in text:
        raise RuntimeError("watcher classify_attempt anchor missing")
    text = text.replace(old_attempt, new_attempt, 1)
    text = text.replace(
        '''        "sample_count": len(samples),
        "samples": sample_status,
''',
        '''        "sample_count": len(samples),
        "samples": sample_status,
        "false_process_timeout_guard": True,
        "baseline_trade_count_drift_count": counts.get("baseline_trade_count_drift", 0),
''',
        1,
    )
    if text == old:
        raise RuntimeError("no watcher change")
    watcher.write_text(text, encoding="utf-8")
    (diffs / "fee_sensitivity_research_watcher.py.diff").write_text(
        "".join(
            difflib.unified_diff(
                old.splitlines(True),
                text.splitlines(True),
                fromfile=str(watcher) + ".before",
                tofile=str(watcher) + ".after",
            )
        ),
        encoding="utf-8",
    )


def update_manifest_and_zip():
    schema30 = PKG / "handler_schemas" / "freqtrade_fee_sensitivity_v1123_30.schema.json"
    if schema29.exists():
        shutil.copy2(str(schema29), str(schema30))

    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    cap = list(man.get("capabilities") or [])
    for c in [
        "freqtrade_fee_sensitivity_v1123_30",
        "fee_sensitivity_false_timeout_guard_v1123_30",
        "fee_sensitivity_cross_sample_trade_count_guard_v1123_30",
        "fee_sensitivity_baseline_drift_warning_v1123_30",
    ]:
        if c not in cap:
            cap.append(c)
    man["capabilities"] = cap
    man["worker_version"] = "V1.1.23.30"
    man["current_worker_version"] = "V1.1.23.30"
    man["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    man["codex_patch"] = {
        "id": "codex_grand_leap_rework_b14_false_process_timeout_20260710",
        "summary": "Separate real process timeout from successful fee-sensitivity exports with baseline trade-count drift; require cross-sample trade-count equality for fee-only comparability.",
        "capability": "fee_sensitivity_false_timeout_guard_v1123_30",
        "backup": str(backup),
    }
    man["rollback"] = {
        "path": str(backup / "rollback_v112330.sh"),
        "preimage": str(pre),
        "restores_worker_version": "V1.1.23.29",
    }
    src_hash = sha(worker_paths[0])
    man["source_hash"] = src_hash
    manifest_path.write_text(
        json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    if zip_path.exists():
        shutil.copy2(str(zip_path), str(pre / "local-worker-client_windows_v1.zip.before"))
    base = PKG / "local-worker-client_windows_v1"
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(base.rglob("*")):
            if file.is_file() and "__pycache__" not in file.parts:
                zf.write(str(file), str(file.relative_to(base)))
    zip_hash = sha(zip_path)
    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    man["package_hash"] = zip_hash
    man["zip_sha256"] = zip_hash
    man["source_hash"] = src_hash
    manifest_path.write_text(
        json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return src_hash, zip_hash, schema30


def write_reports(pre_shas, src_hash, zip_hash, schema30):
    rollback = backup / "rollback_v112330.sh"
    rollback.write_text(
        f'''#!/usr/bin/env bash
set -euo pipefail
ROOT=/opt/quant-fabric
PRE={pre}
restore() {{ local src="$1"; local dst="$2"; if [ -f "$src" ]; then cp -a "$src" "$dst"; fi; }}
restore "$PRE/11_packages__local-worker-client_windows_v1__local_worker_client.py" "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
restore "$PRE/11_packages__local-worker-client_v1__local_worker_client.py" "$ROOT/11_packages/local-worker-client_v1/local_worker_client.py"
restore "$PRE/11_packages__local-worker-client_v1_1__local_worker_client.py" "$ROOT/11_packages/local-worker-client_v1_1/local_worker_client.py"
restore "$PRE/10_scripts__fee_sensitivity_research_watcher.py" "$ROOT/10_scripts/fee_sensitivity_research_watcher.py"
restore "$PRE/11_packages__local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
restore "$PRE/11_packages__local-worker-client_windows_v1.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
restore "$PRE/11_packages__handler_schemas__freqtrade_fee_sensitivity_v1123_29.schema.json" "$ROOT/11_packages/handler_schemas/freqtrade_fee_sensitivity_v1123_29.schema.json"
rm -f "$ROOT/11_packages/handler_schemas/freqtrade_fee_sensitivity_v1123_30.schema.json"
echo rollback_v112330_complete
''',
        encoding="utf-8",
    )
    rollback.chmod(
        rollback.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    )
    post_files = worker_paths + [watcher, manifest_path, zip_path, schema30]
    post_shas = {
        str(p): {"sha256": sha(p), "size": p.stat().st_size}
        for p in post_files
        if p.exists()
    }
    (post / "SHA256SUMS.after.json").write_text(
        json.dumps(post_shas, indent=2, sort_keys=True), encoding="utf-8"
    )
    sha_report = REPORTS / "codex_grand_leap_rework_b14_SHA256SUMS_20260710.json"
    sha_report.write_text(
        json.dumps(
            {"preimage": pre_shas, "postimage": post_shas, "backup": str(backup)},
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    report = REPORTS / "codex_grand_leap_rework_b14_report_20260710.md"
    report.write_text(
        f"""# Codex Grand Leap Rework B14 - false process_timeout closure

- timestamp_utc: {TS}
- worker_version: V1.1.23.30
- source_hash: {src_hash}
- package_hash: {zip_hash}
- backup: `{backup}`
- rollback: `{rollback}`

## Root cause
Fee-sensitivity evidence with returncode=0, export_ok=true, and complete structured result was classified as process_timeout because baseline_trade_count_match=false was treated as sample failure and timeout-shaped report/config text was not separated from real process timeout semantics.

## Fix
- strict process timeout classifier: rc=124 or hard timeout phrases only; benign Freqtrade timeout labels are ignored.
- baseline trade-count drift is a warning, not a sample failure.
- fee-only comparability is guarded by cross-sample trade-count equality.
- watcher v3 reclassifies historical complete-export false process_timeout as baseline_trade_count_drift.

## Boundaries
No forward dry-run, no live_small, no real trading, no direct L01/L02 Windows operation.
""",
        encoding="utf-8",
    )
    eng_manifest = REPORTS / "codex_grand_leap_rework_b14_manifest_20260710.json"
    eng_manifest.write_text(
        json.dumps(
            {
                "event": "codex_grand_leap_rework_b14_false_process_timeout",
                "timestamp_utc": TS,
                "worker_version": "V1.1.23.30",
                "source_hash": src_hash,
                "package_hash": zip_hash,
                "backup": str(backup),
                "rollback": str(rollback),
                "changed_files": [str(p) for p in post_files if p.exists()],
                "capabilities": [
                    "freqtrade_fee_sensitivity_v1123_30",
                    "fee_sensitivity_false_timeout_guard_v1123_30",
                    "fee_sensitivity_cross_sample_trade_count_guard_v1123_30",
                    "fee_sensitivity_baseline_drift_warning_v1123_30",
                ],
                "hard_gates_unchanged": True,
            },
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return report, eng_manifest, sha_report, post_shas


pre_shas = backup_preimage()
for p in worker_paths:
    patch_worker(p)
patch_watcher()
src_hash, zip_hash, schema30 = update_manifest_and_zip()
report, eng_manifest, sha_report, post_shas = write_reports(pre_shas, src_hash, zip_hash, schema30)
print(
    json.dumps(
        {
            "backup": str(backup),
            "source_hash": src_hash,
            "package_hash": zip_hash,
            "manifest": str(manifest_path),
            "report": str(report),
            "engineering_manifest": str(eng_manifest),
            "sha_report": str(sha_report),
        },
        indent=2,
    )
)
