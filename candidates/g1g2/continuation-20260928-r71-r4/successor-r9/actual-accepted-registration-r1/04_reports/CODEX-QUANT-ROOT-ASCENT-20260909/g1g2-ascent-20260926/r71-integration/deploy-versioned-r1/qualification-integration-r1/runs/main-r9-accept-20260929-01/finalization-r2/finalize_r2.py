#!/usr/bin/env python3
"""Scoped finalization-r2 driver (Hermes independent acceptor).

Uses ONLY the unchanged ORIGINAL signer (hub_canonical_accept.py) and the
unchanged ORIGINAL registry tool (canonical_delivery_registry.py --refresh).

Writes only:
  - finalization-r2/* (own OUTPUT)
  - the ORIGINAL signer's established outputs under 15_hub_acceptance
    (review_snapshots/<identity>.pN.json and <identity>.<review_id>.json) [O_EXCL]
  - the ORIGINAL registry tool's established output
    (04_reports/canonical_delivery_registry_latest.json + its ledger append)
No keys are read or printed. No recursive library scan: the readback parses the
single registry report file and a bounded ledger tail.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration"
RUN = BASE / "deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01"
OUT = RUN / "finalization-r2"
ACCEPT_DIR = ROOT / "15_hub_acceptance"
SNAP_DIR = ACCEPT_DIR / "review_snapshots"
REPORT = ROOT / "04_reports/canonical_delivery_registry_latest.json"
LEDGER = ROOT / "14_ledgers/canonical_delivery_registry.jsonl"
PY = str(ROOT / "06_services/cloud-hub-api/venv/bin/python")
SIGNER = str(ROOT / "10_scripts/hub_canonical_accept.py")
REGISTRAR = str(ROOT / "10_scripts/canonical_delivery_registry.py")

MANIFEST = RUN / "manifest.json"
P0 = RUN / "acceptor/independent-acceptance-r1/p0.json"
P1 = RUN / "acceptor/independent-acceptance-r1/p1.json"
P2 = RUN / "acceptor/independent-acceptance-r1/p2.json"
CHOICES = BASE / "installed-finite-intake-r1/choices.contract-correction-r1.native.json"
CORR_RESULT = BASE / ("installed-finite-correction-r1/capture/"
                      "b653a13d67e687b87ad939970411d24963c814a3401b8c91692eb41eb882a233/"
                      "95c305be06278e23305a173518104eb6bcbf278dcdd9bf392ebb000d2b436b4e/result.jsonl")
R1_LINE73 = RUN / ("acceptor/capture/728ba29416e02850981ba125be8a5fb2dc263d99417bc673ef1d0c0cfdd12cd9/"
                   "1dbe222a2af9b73c944e245e43fefb69c88a5f071ce1e89d266c1051cc992d71/result.jsonl")
PROBE_OUT = ROOT / "09_configs/hermes/cache/scratch/probe_p0_identity.out.json"

EXPECT = {
    str(MANIFEST): "a8b68443c117d7156176ab04125b38e4475b767b62a637bc0777e9f6c73c85b2",
    str(P0): "a99f4f7d122fc4ed2a96487fc8b2238bb8417a5f60e47eb83dbd7feb54576619",
    str(P1): "ae51211d3e78e75a189c9c813ffe22d78947098a0d193913fed72f53afde48e7",
    str(P2): "085063f05c92ad7f38e51ada0136c597a9aa9d80bc8b3af74eca0619c9f8cde7",
    str(SIGNER): "b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d",
}
IDENTITY_CLAIM = "208abcc2f33042d7611c7ae2674afd183d9d7d52318e947f7d3d128de5494f3a"
DECISION = "ACCEPTED_WITH_NOTES"

summary = {"driver": "finalize_r2.py", "steps": {}, "aborted": False}
FACTS = {}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def save(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    (OUT / name).write_bytes(raw)
    return str(OUT / name), hashlib.sha256(raw).hexdigest()


def abort(reason):
    summary["aborted"] = True
    summary["abort_reason"] = reason
    summary["facts"] = FACTS
    p, h = save("step-summary.json", summary)
    print(json.dumps({"status": "ABORTED", "abort_reason": reason,
                      "summary_path": p, "summary_sha256": h}, ensure_ascii=False, sort_keys=True))
    raise SystemExit(5)


OUT.mkdir(parents=True, exist_ok=True)

# ---- step 1: pins ----
pin = {"mismatches": []}
for path, expected in EXPECT.items():
    actual = sha(path)
    pin[path] = actual
    if actual != expected:
        pin["mismatches"].append({"path": path, "expected": expected, "actual": actual})
FACTS["pins"] = pin
if pin["mismatches"]:
    abort("PIN_MISMATCH")

# ---- step 2: independent re-verification of the factual correction (read-only) ----
ch = CHOICES.read_bytes()
cr = json.loads(CORR_RESULT.read_bytes())
tb = cr["text"].encode("utf-8")
rr = json.loads(R1_LINE73.read_bytes())
FACTS["correction_reverified"] = {
    "p0_declares_raw_capture_session": "20260929_083921_99eddb",
    "corrected_result_path": str(CORR_RESULT),
    "corrected_result_sha256": sha(CORR_RESULT),
    "corrected_result_session_id": cr.get("session_id"),
    "corrected_result_exit_code": cr.get("exit_code"),
    "corrected_result_text_utf8_bytes": len(tb),
    "choices_path": str(CHOICES),
    "choices_bytes": len(ch),
    "choices_sha256": sha(CHOICES),
    "text_equals_choices_bytes": tb == ch,
    "text_json_equals_choices": json.loads(cr["text"]) == json.loads(ch),
    "line73_target_path": str(R1_LINE73),
    "line73_target_sha256": sha(R1_LINE73),
    "line73_target_session_id": rr.get("session_id"),
    "line73_target_text_utf8_bytes": len(rr["text"].encode("utf-8")),
    "line73_target_is_same_file_as_corrected_result": R1_LINE73.resolve() == CORR_RESULT.resolve(),
    "wrong_request_result_identity": R1_LINE73.resolve() != CORR_RESULT.resolve(),
}
F = FACTS["correction_reverified"]
ok = (
    F["corrected_result_sha256"] == "b396a5e8893a46add0f351df15e07eb5aa568b03b3270e7b2c06afa751fe14b6"
    and F["corrected_result_session_id"] == "20260929_083921_99eddb"
    and F["corrected_result_text_utf8_bytes"] == 641
    and F["choices_bytes"] == 641
    and F["choices_sha256"] == "697f145e246ce7769455fa8ae67eb44da28983ebfbe01fb1f68949da8ee0d5c5"
    and F["text_equals_choices_bytes"] is True
    and F["text_json_equals_choices"] is True
    and F["line73_target_session_id"] != "20260929_083921_99eddb"
    and F["wrong_request_result_identity"] is True
)
# explicit shape check on the distinct review capture
F["line73_target_text_equals_choices_bytes"] = rr["text"].encode("utf-8") == ch
ok = ok and (F["line73_target_text_equals_choices_bytes"] is False)
F["line73_target_is_review_session_20260929_084919_1b795c"] = rr.get("session_id") == "20260929_084919_1b795c"
FACTS["correction_verified"] = bool(ok)
if not ok:
    abort("CORRECTION_NOT_REPRODUCED")

# ---- step 3: existing genuine signature? (bounded exact-identity check) ----
existing = sorted(str(p) for p in ACCEPT_DIR.glob(f"{IDENTITY_CLAIM}.*.json") if p.is_file())
existing += sorted(str(p) for p in SNAP_DIR.glob(f"{IDENTITY_CLAIM}.*.json") if p.is_file())
FACTS["existing_acceptance_files"] = existing
reuse = bool(existing)
FACTS["reused_existing_signature"] = reuse

# ---- step 4: ORIGINAL signer --validate-only ----
argv_base = [PY, "-B", SIGNER, "--manifest", str(MANIFEST), "--p0", str(P0),
             "--p1", str(P1), "--p2", str(P2), "--decision", DECISION]
env = dict(os.environ, PYTHONPATH=str(ROOT / "10_scripts"))
v = subprocess.run(argv_base + ["--validate-only"], capture_output=True, text=True, env=env)
(OUT / "validate-only-r2.out.json").write_text(v.stdout)
(OUT / "validate-only-r2.err.txt").write_text(v.stderr)
vol = {}
try:
    vol = json.loads(v.stdout.strip().splitlines()[-1])
except Exception:
    pass
FACTS["validate_only"] = {
    "argv": argv_base + ["--validate-only"], "exit_code": v.returncode,
    "status": vol.get("status"), "delivery_identity": vol.get("delivery_identity"),
    "identity_matches_claim": vol.get("delivery_identity") == IDENTITY_CLAIM,
    "canonical_acceptance_granted": vol.get("canonical_acceptance_granted"),
    "review_independence_state": (vol.get("review_controls") or {}).get("review_independence_state"),
    "stdout_sha256": hashlib.sha256(v.stdout.encode()).hexdigest(),
    "stderr_sha256": hashlib.sha256(v.stderr.encode()).hexdigest(),
}
if v.returncode != 0 or vol.get("status") != "ACCEPTANCE_VALIDATION_PASSED" or not FACTS["validate_only"]["identity_matches_claim"]:
    abort("VALIDATE_ONLY_DID_NOT_PASS")

# ---- step 5: actual signing (skipped only if an identical genuine record already exists) ----
sign = {}
acceptance_path = ""
if reuse:
    sign["skipped"] = "existing_genuine_signature_reused"
    acceptance_path = existing[0] if existing else ""
else:
    s = subprocess.run(argv_base, capture_output=True, text=True, env=env)
    (OUT / "signer-r2.out.json").write_text(s.stdout)
    (OUT / "signer-r2.err.txt").write_text(s.stderr)
    sol = {}
    try:
        sol = json.loads(s.stdout.strip().splitlines()[-1])
    except Exception:
        pass
    acceptance_path = sol.get("acceptance_path", "")
    sign = {
        "argv": argv_base, "exit_code": s.returncode, "status": sol.get("status"),
        "acceptance_path": acceptance_path,
        "stdout_sha256": hashlib.sha256(s.stdout.encode()).hexdigest(),
        "stderr_sha256": hashlib.sha256(s.stderr.encode()).hexdigest(),
        "stderr_tail": s.stderr.strip()[-400:],
    }
    if s.returncode != 0 or sol.get("status") != "HUB_ACCEPTANCE_RECORDED" or not Path(acceptance_path).is_file():
        FACTS["signature"] = sign
        abort("NO_GENUINE_SIGNATURE_RECORD")

rec = json.loads(Path(acceptance_path).read_bytes())
sig_hex = str(rec.get("signature", ""))
sign.update({
    "reused_or_new": "REUSED" if reuse else "NEW",
    "acceptance_bytes": Path(acceptance_path).stat().st_size,
    "acceptance_sha256": sha(acceptance_path),
    "schema_version": rec.get("schema_version"),
    "decision": rec.get("decision"),
    "delivery_id": rec.get("delivery_id"),
    "delivery_identity": rec.get("delivery_identity"),
    "manifest_sha256_in_record": rec.get("manifest_sha256"),
    "manifest_sha256_matches_pinned": rec.get("manifest_sha256") == EXPECT[str(MANIFEST)],
    "active_root_sha256_in_record": rec.get("active_root_sha256"),
    "reviewed_by": rec.get("reviewed_by"),
    "reviewed_at": rec.get("reviewed_at"),
    "review_id": rec.get("review_id"),
    "signature_algorithm": rec.get("signature_algorithm"),
    "signature_hex_len": len(sig_hex),
    "signature_is_hex64": bool(len(sig_hex) == 64 and all(c in "0123456789abcdef" for c in sig_hex)),
    "notes": rec.get("notes"),
    "review_independence_state": rec.get("review_independence_state"),
    "snapshots": {
        layer: {
            "path": rec.get(f"{layer}_snapshot_path"),
            "sha256_in_record": rec.get(f"{layer}_snapshot_sha256"),
            "file_exists": Path(str(rec.get(f"{layer}_snapshot_path", ""))).is_file(),
            "matches_pinned_input": rec.get(f"{layer}_snapshot_sha256") == EXPECT[str({"p0": P0, "p1": P1, "p2": P2}[layer])],
        }
        for layer in ("p0", "p1", "p2")
    },
    "key_never_read_or_printed_by_driver": True,
})
sign["genuine_signature_present"] = bool(sign["signature_is_hex64"] and sign["delivery_identity"] == IDENTITY_CLAIM
                                         and sign["manifest_sha256_matches_pinned"]
                                         and all(v["matches_pinned_input"] and v["file_exists"] for v in sign["snapshots"].values()))
FACTS["signature"] = sign
if not sign["genuine_signature_present"]:
    abort("SIGNATURE_NOT_GENUINE_OR_BINDING_MISMATCH")

# preserve the immutable acceptance event itself (exact bytes) in OUTPUT
(OUT / "acceptance-event-r2.json").write_bytes(Path(acceptance_path).read_bytes())

# ---- step 6: ORIGINAL registry --refresh exactly once ----
reg_before = sha(REPORT) if REPORT.is_file() else None
reg_bytes_before = REPORT.stat().st_size if REPORT.is_file() else None
g = subprocess.run([PY, "-B", REGISTRAR, "--refresh"], capture_output=True, text=True, env=env)
(OUT / "registry-refresh-r2.out.json").write_text(g.stdout)
(OUT / "registry-refresh-r2.err.txt").write_text(g.stderr)
FACTS["registry_refresh"] = {
    "argv": [PY, "-B", REGISTRAR, "--refresh"], "invocations": 1,
    "exit_code": g.returncode,
    "stdout_len": len(g.stdout), "stdout_sha256": hashlib.sha256(g.stdout.encode()).hexdigest(),
    "stdout_tail": g.stdout.strip()[-1200:],
    "stderr_len": len(g.stderr), "stderr_tail": g.stderr.strip()[-400:],
    "report_sha256_before": reg_before, "report_bytes_before": reg_bytes_before,
    "report_sha256_after": sha(REPORT) if REPORT.is_file() else None,
    "report_bytes_after": REPORT.stat().st_size if REPORT.is_file() else None,
}

# ---- step 7: bounded readback of the matching row + bounded ledger tail ----
rb = {"search_mode": "single registry report file parse + exact delivery_identity match; bounded ledger tail; no recursive library search"}
if REPORT.is_file():
    data = json.loads(REPORT.read_bytes())
    for key in ("schema_version", "generated_at", "event", "changed_this_refresh", "delivery_count",
                "canonical_accepted_count", "new_unreviewed_count", "accepted_count", "active_root_sha256"):
        if key in data:
            rb[key] = data[key]
    rows = data.get("deliveries") or data.get("rows") or []
    rb["total_rows"] = len(rows)
    hits = [r for r in rows if r.get("delivery_identity") == IDENTITY_CLAIM]
    rb["matching_rows"] = len(hits)
    rb["matching_row"] = hits[0] if len(hits) == 1 else hits[:3]
    rb["registry_top_level_keys"] = sorted(data.keys())
    rb["registry_report_path"] = str(REPORT)
    rb["registry_report_sha256_at_readback"] = sha(REPORT)
led = {"path": str(LEDGER), "exists": LEDGER.is_file()}
if LEDGER.is_file():
    led["bytes"] = LEDGER.stat().st_size
    with LEDGER.open("rb") as fh:
        size = led["bytes"]
        fh.seek(max(0, size - 65536))
        tail = fh.read().decode("utf-8", "replace").splitlines()
    ev = []
    for line in tail[-4:]:
        line = line.strip()
        if not line:
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        if o.get("delivery_identity") == IDENTITY_CLAIM:
            ev.append(o)
    led["bounded_tail_lines_considered"] = len(tail[-4:])
    led["matching_events_in_tail"] = len(ev)
    led["matching_event"] = ev[-1] if ev else None
    led["matching_event_sha256"] = hashlib.sha256(json.dumps(ev[-1], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest() if ev else None
rb["ledger_bound_readback"] = led
FACTS["registry_readback"] = rb

FACTS["scope_and_limits"] = {
    "research_registration": "NOT_DONE_HERE",
    "economic_execution": "NOT_DONE_HERE",
    "economic_result_claimed": False,
    "full_mission_acceptance": "NOT_CLAIMED",
    "future_autonomy_gaps": "RETAINED",
    "economic_gaps": "RETAINED",
    "prior_failure_preserved": "finalization-r1 PRECHECK_FAILED_NO_SIGNATURE (wrong request/result identity at finalize_r1.py:73) left untouched",
    "engineering_tests_rerun": False,
    "evaluator_or_helper_built": False,
    "originals_edited": False,
}
summary["facts"] = FACTS
summary["acceptance_identity"] = IDENTITY_CLAIM
summary["decision"] = DECISION
summary["independent_disposition"] = "ACCEPTED_WITH_NOTES (stands; the finalization-r1 blocking precheck was a wrong-identity precheck, not a contradiction of P0)"
summary["probe_evidence_raw"] = {"path": str(PROBE_OUT), "sha256": sha(PROBE_OUT) if PROBE_OUT.is_file() else None}

p, h = save("step-summary.json", summary)
print(json.dumps({
    "status": "SIGNED_AND_REGISTRY_REFRESHED" if not summary["aborted"] else "ABORTED",
    "summary_path": p, "summary_sha256": h,
    "acceptance_path": acceptance_path, "acceptance_sha256": sign.get("acceptance_sha256"),
    "signature_hex64": sign.get("signature_is_hex64"),
    "decision": DECISION,
    "registry_refresh_exit": FACTS["registry_refresh"]["exit_code"],
    "registry_event": rb.get("event"),
    "matching_row": rb.get("matching_row"),
    "ledger_matching_event": led.get("matching_event"),
}, ensure_ascii=False, sort_keys=True, indent=2))
