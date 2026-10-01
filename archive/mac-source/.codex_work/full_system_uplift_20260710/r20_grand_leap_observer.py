#!/usr/bin/env python3
"""r20 Grand Leap observer — read-only no_agent watchdog (B14-rework / V1.1.23.30).

Responsibilities (deterministic, no LLM):
 1) N3: independently recompute sha256 of grand-leap artifacts vs the
    codex_grand_leap_rework_b14_SHA256SUMS_20260710.json "after" block; live-mutating
    ledgers are flagged (expected drift), immutable engineering artifacts must MATCH.
 2) r20: detect the first post-V1.1.23.30 fee-sensitivity attempt
    (evidence.capability contains 'v1123_30') and render the B14 verdict:
    does a COMPLETE structured export still get a false process_timeout at the WORKER?
 3) Silent-watchdog discipline: emit to stdout ONLY when the (N3, r20) signature
    changes; otherwise print nothing (no_agent silent = nothing delivered).

Writes only its own artifacts:
 - 04_reports/r20_grand_leap_verdict_latest.json  (snapshot, every run)
 - 14_ledgers/r20_grand_leap_observation_state.json (signature, on news)
 - 14_ledgers/self_audit_actions.jsonl (single line, on news)
Never mutates append-only core ledgers, never injects tasks, never changes gates.
"""
# LEDGER_READER_MODE: legacy_cold_disabled
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
SHASUMS = REPORTS / "codex_grand_leap_rework_b14_SHA256SUMS_20260710.json"
STATE = LEDGERS / "r20_grand_leap_observation_state.json"
VERDICT = REPORTS / "r20_grand_leap_verdict_latest.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"

# target handler tag that proves an attempt ran under the NEW (.30) worker
TARGET_TAG = "v1123_30"

# artifacts that legitimately mutate after the Codex snapshot (drift expected)
LIVE_SUFFIXES = ("tasks_quarantine_index.json", "fee_sensitivity_research_state.json")


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return default if default is not None else {}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_tail(path, max_bytes=16 * 1024 * 1024):
    if not os.path.exists(path):
        return
    size = os.path.getsize(path)
    start = max(0, size - max_bytes)
    with open(path, "rb") as f:
        f.seek(start)
        if start:
            f.readline()
        for raw in f.read().splitlines():
            try:
                yield json.loads(raw)
            except Exception:
                continue


# ---- N3: SHA recompute (new file: {"after": {abs_path: {sha256, size}}}) ----
sha_rows = []
sha_immutable_all_match = True
after = read_json(SHASUMS, {}).get("after", {})
for p, meta in after.items():
    want = (meta or {}).get("sha256") or ""
    live = bool(p) and p.endswith(LIVE_SUFFIXES)
    if not p or not os.path.exists(p):
        sha_rows.append({"path": p, "status": "MISSING", "live_mutating": live})
        if not live:
            sha_immutable_all_match = False
        continue
    got = sha256_file(p)
    match = got == want
    if not match and not live:
        sha_immutable_all_match = False
    sha_rows.append({
        "path": p, "match": match, "live_mutating": live,
        "got": got[:16], "want": want[:16],
    })

# ---- r20: post-.30 fee-sensitivity attempt ----
latest = None
for rec in iter_tail(LEDGERS / "evidence_index.jsonl"):
    fn = str(rec.get("filename") or rec.get("stored_as") or "")
    if rec.get("evidence_type") != "freqtrade_fee_sensitivity" and "freqtrade_fee_sensitivity" not in fn:
        continue
    ts = str(rec.get("timestamp") or "")
    if not latest or ts >= str(latest.get("timestamp") or ""):
        latest = rec

r20_status = "WAIT_NO_ATTEMPT"
capability = ""
verdict = {}
if latest:
    stored = latest.get("stored_as") or latest.get("filename")
    doc = read_json(INBOX / stored, {})
    capability = str(doc.get("capability") or "") + "|" + str(doc.get("capability_version") or "")
    samples = [s for s in (doc.get("samples") or []) if isinstance(s, dict)]
    ran_30 = TARGET_TAG in capability

    def complete(s):
        fc = s.get("field_completeness") or {}
        return bool(
            s.get("export_ok")
            and s.get("returncode") == 0
            and fc and all(fc.values())
            and (s.get("structured_backtest_result") or {})
        )

    comp = [s for s in samples if complete(s)]
    # B14 fails if a COMPLETE export still carries a worker-emitted process_timeout
    proc_to = [s for s in comp if s.get("failure_reason") == "process_timeout"]
    if not ran_30:
        r20_status = "WAIT_PRE_30_ONLY"
    elif proc_to:
        r20_status = "FAIL_B14_FALSE_PROCESS_TIMEOUT_PERSISTS"
    elif comp:
        r20_status = "PASS_B14_FALSE_PROCESS_TIMEOUT_ELIMINATED"
    else:
        r20_status = "INCONCLUSIVE_30_NO_COMPLETE_SAMPLE"
    verdict = {
        "task_id": latest.get("task_id"),
        "node_id": doc.get("node_id"),
        "evidence_ref": f"03_evidence/inbox/{stored}",
        "content_sha256": latest.get("content_sha256"),
        "capability": capability,
        "ran_under_v1123_30": ran_30,
        "samples": [
            {
                "sample_id": s.get("sample_id"), "fee": s.get("fee"),
                "status_ok": s.get("status_ok"), "failure_reason": s.get("failure_reason"),
                "raw_failure_reason": s.get("raw_failure_reason"),
                "export_ok": s.get("export_ok"), "returncode": s.get("returncode"),
                "baseline_trade_count_match": s.get("baseline_trade_count_match"),
                "net_pnl": (s.get("structured_backtest_result") or {}).get("profit_total_abs"),
                "fee_ratio": (s.get("structured_backtest_result") or {}).get("fee_ratio"),
            }
            for s in samples
        ],
    }

payload = {
    "event": "r20_grand_leap_observation",
    "grand_leap_round": "b14_rework_v1123_30",
    "updated_at": now(),
    "n3_sha_immutable_all_match": sha_immutable_all_match,
    "sha_rows": sha_rows,
    "r20_status": r20_status,
    "capability": capability,
    "verdict": verdict,
    "hard_gates_note": "observer is read-only; verified_positive/forward_candidate/live_small unchanged; PASS validates ENGINEERING only, not trading profitability",
}
Path(VERDICT).write_text(
    json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
)

# dedupe: emit + persist only on news
sig = hashlib.sha256(
    json.dumps({"n3": sha_immutable_all_match, "r20": r20_status}, sort_keys=True).encode()
).hexdigest()
prev = read_json(STATE, {})
if sig != prev.get("signature"):
    Path(STATE).write_text(
        json.dumps({"signature": sig, "updated_at": now(), "r20_status": r20_status,
                    "n3_sha_immutable_all_match": sha_immutable_all_match}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    try:
        with open(SELF_AUDIT, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "event": "self_audit_action", "timestamp": now(),
                "source": "r20_grand_leap_observer", "action": "observe",
                "grand_leap_round": "b14_rework_v1123_30",
                "r20_status": r20_status, "n3_sha_immutable_all_match": sha_immutable_all_match,
            }, ensure_ascii=False, sort_keys=True) + "\n")
    except Exception:
        pass
    drift = [r for r in sha_rows if not r.get("live_mutating") and not r.get("match", True)]
    lines = [
        "【r20 大跃迁观察 · B14返工/V1.1.23.30 · %s】" % now(),
        "N3 SHA 独立重算(不可变工件): %s" % ("全一致 ✓" if sha_immutable_all_match else "发现漂移 ✗"),
    ]
    for r in drift:
        lines.append("  DRIFT %s: got %s want %s" % (r.get("path"), r.get("got"), r.get("want")))
    lines.append("r20 状态: %s" % r20_status)
    if verdict:
        lines.append("  task=%s node=%s cap=%s under_30=%s" % (
            verdict.get("task_id"), verdict.get("node_id"),
            verdict.get("capability"), verdict.get("ran_under_v1123_30")))
        for s in verdict.get("samples", []):
            lines.append(
                "  sample %s fee=%s status_ok=%s fail=%s raw=%s export_ok=%s rc=%s net=%s fee_ratio=%s" % (
                    s.get("sample_id"), s.get("fee"), s.get("status_ok"), s.get("failure_reason"),
                    s.get("raw_failure_reason"), s.get("export_ok"), s.get("returncode"),
                    s.get("net_pnl"), s.get("fee_ratio")))
    if r20_status.startswith("PASS"):
        lines.append("裁决: B14 worker-side runtime 证明有效(.30 complete export 不再 false process_timeout)。fee 后净值仍按30天硬门,verified_positive 不因此变动。")
    elif r20_status.startswith("FAIL"):
        lines.append("裁决: B14 未闭合,.30 complete export 仍被 process_timeout。单点上浮 Codex 返工(handler wall-clock 解耦未生效)。")
    elif r20_status == "INCONCLUSIVE_30_NO_COMPLETE_SAMPLE":
        lines.append("裁决: .30 已跑但无 complete export 样本(疑 exchange_metadata/download),非 B14 问题;查 B15 cache/prefetch。")
    elif r20_status == "WAIT_PRE_30_ONLY":
        lines.append("裁决: 最新 fee-sensitivity 仍为升级前(.29)证据;等待 L01/.30 自然 canary 触发后再判 B14 worker-side runtime。")
    print("\n".join(lines))
# else: silent (empty stdout -> no_agent delivers nothing)
