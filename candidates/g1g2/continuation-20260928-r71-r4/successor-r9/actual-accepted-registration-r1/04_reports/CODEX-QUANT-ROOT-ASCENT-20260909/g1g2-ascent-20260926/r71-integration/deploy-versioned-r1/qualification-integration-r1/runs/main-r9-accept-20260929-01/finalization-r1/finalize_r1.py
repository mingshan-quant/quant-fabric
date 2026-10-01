#!/usr/bin/env python3
"""Scoped finalization-r1 driver: precheck -> ORIGINAL signer (unchanged entrypoint) -> Registry --refresh once -> bounded readback.

Writes only: finalization-r1/* (own outputs), the ORIGINAL signer's established outputs
(review_snapshots/<identity>.pN.json and <identity>.<review_id>.json under 15_hub_acceptance),
and the Registry's own established output (canonical_delivery_registry_latest.json).
No keys are read or printed by this driver (the signer reads its own key internally).
No recursive library search is performed.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
RUN = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01"
OUT = RUN / "finalization-r1"
ACCEPT_DIR = ROOT / "15_hub_acceptance"
SNAP_DIR = ACCEPT_DIR / "review_snapshots"
REGISTRY = ROOT / "04_reports/canonical_delivery_registry_latest.json"
PY = str(ROOT / "06_services/cloud-hub-api/venv/bin/python")
SIGNER = str(ROOT / "10_scripts/hub_canonical_accept.py")
REGISTRAR = str(ROOT / "10_scripts/canonical_delivery_registry.py")

MANIFEST = RUN / "manifest.json"
P0 = RUN / "acceptor/independent-acceptance-r1/p0.json"
P1 = RUN / "acceptor/independent-acceptance-r1/p1.json"
P2 = RUN / "acceptor/independent-acceptance-r1/p2.json"
IDENTITY = "208abcc2f33042d7611c7ae2674afd183d9d7d52318e947f7d3d128de5494f3a"
EXPECT = {
    str(MANIFEST): "a8b68443c117d7156176ab04125b38e4475b767b62a637bc0777e9f6c73c85b2",
    str(P0): "a99f4f7d122fc4ed2a96487fc8b2238bb8417a5f60e47eb83dbd7feb54576619",
    str(P1): "ae51211d3e78e75a189c9c813ffe22d78947098a0d193913fed72f53afde48e7",
    str(P2): "085063f05c92ad7f38e51ada0136c597a9aa9d80bc8b3af74eca0619c9f8cde7",
    str(SIGNER): "b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d",
}
summary = {"steps": {}, "aborted": False}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    path = OUT / name
    path.write_bytes(raw)
    return str(path), hashlib.sha256(raw).hexdigest()


# ---- step 1: precheck (bounded, no writes to foreign paths) ----
pre = {"pin_mismatches": [], "checks": {}}
for path, expected in EXPECT.items():
    actual = sha(path)
    if actual != expected:
        pre["pin_mismatches"].append({"path": path, "expected": expected, "actual": actual})
pre["checks"]["pins_match"] = not pre["pin_mismatches"]

manifest = json.loads(MANIFEST.read_bytes())
m_delivery = str(manifest.get("manifest_id") or manifest.get("delivery_id") or MANIFEST.stem)
pre["checks"]["manifest_delivery_id"] = m_delivery
pre["checks"]["engineering_value_gate_required"] = manifest.get("engineering_value_gate_required")
pre["checks"]["no_value_gate"] = manifest.get("engineering_value_gate_required") is not True

# p0 records this reference relative to the r71-integration base, not to this run dir
BASE = RUN.parents[3]
choice = BASE / "installed-finite-intake-r1/choices.contract-correction-r1.native.json"
pre["checks"]["corrected_choice_path"] = str(choice)
pre["checks"]["corrected_choice_exists"] = choice.is_file()
res = json.loads((RUN / "acceptor/capture/728ba29416e02850981ba125be8a5fb2dc263d99417bc673ef1d0c0cfdd12cd9/1dbe222a2af9b73c944e245e43fefb69c88a5f071ce1e89d266c1051cc992d71/result.jsonl").read_bytes())
pre["checks"]["corrected_choice_sha256"] = sha(choice) if choice.is_file() else None
pre["checks"]["corrected_choice_matches_p0"] = (
    pre["checks"]["corrected_choice_sha256"]
    == "697f145e246ce7769455fa8ae67eb44da28983ebfbe01fb1f68949da8ee0d5c5"
)
pre["checks"]["result_text_is_corrected_choice_bytes"] = bool(
    choice.is_file() and res["text"].encode() == choice.read_bytes()
)

existing = sorted(glob.glob(str(ACCEPT_DIR / f"{IDENTITY}.*.json")))
existing_snaps = sorted(glob.glob(str(SNAP_DIR / f"{IDENTITY}.*.json")))
pre["checks"]["existing_acceptance_files"] = existing
pre["checks"]["existing_snapshot_files"] = existing_snaps
pre["checks"]["no_existing_acceptance"] = not existing and not existing_snaps
pre["registry_sha256_before"] = sha(REGISTRY)
pre["registry_bytes_before"] = REGISTRY.stat().st_size
summary["steps"]["precheck"] = pre

blocking = pre["pin_mismatches"] or not pre["checks"]["no_value_gate"] or not pre["checks"]["corrected_choice_matches_p0"] or not pre["checks"]["result_text_is_corrected_choice_bytes"] or not pre["checks"]["no_existing_acceptance"]
if blocking:
    summary["aborted"] = True
    summary["abort_reason"] = "PRECHECK_FAILED_NO_SIGNATURE"
    summary["steps"]["precheck"]["blocking"] = True
    p, h = save("step-summary.json", summary)
    print(json.dumps({"status": "ABORTED_PRECHECK", "summary": p, "sha256": h}, sort_keys=True))
    raise SystemExit(3)

# ---- step 2: ORIGINAL unchanged entrypoint, genuine signing (no fabricated signature) ----
argv = [
    PY, "-B", SIGNER,
    "--manifest", str(MANIFEST),
    "--p0", str(P0),
    "--p1", str(P1),
    "--p2", str(P2),
    "--decision", "ACCEPTED_WITH_NOTES",
]
env = dict(os.environ, PYTHONPATH=str(ROOT / "10_scripts"))
run = subprocess.run(argv, capture_output=True, text=True, env=env)
(OUT / "signer-r1.stdout.json").write_text(run.stdout)
(OUT / "signer-r1.stderr.txt").write_text(run.stderr)
sign = {"argv": argv, "exit_code": run.returncode, "stdout": run.stdout.strip(), "stderr": run.stderr.strip()}
try:
    payload_out = json.loads(run.stdout.strip().splitlines()[-1])
except Exception:
    payload_out = {}
sign["reported_status"] = payload_out.get("status")
acceptance_path = payload_out.get("acceptance_path", "")
sign["acceptance_path"] = acceptance_path
rec = {}
if run.returncode == 0 and acceptance_path and Path(acceptance_path).is_file():
    rec = json.loads(Path(acceptance_path).read_bytes())
    sign["acceptance_sha256"] = sha(acceptance_path)
    sign["acceptance_bytes"] = Path(acceptance_path).stat().st_size
    sign["schema_version"] = rec.get("schema_version")
    sign["decision"] = rec.get("decision")
    sign["delivery_identity"] = rec.get("delivery_identity")
    sign["manifest_sha256_in_record"] = rec.get("manifest_sha256")
    sign["active_root_sha256_in_record"] = rec.get("active_root_sha256")
    sign["signature_alg"] = rec.get("signature_algorithm")
    sign["signature_hex_len"] = len(str(rec.get("signature", "")))
    sign["signature_is_hex64"] = bool(len(str(rec.get("signature", ""))) == 64 and all(c in "0123456789abcdef" for c in str(rec.get("signature", ""))))
    sign["record_paths_not_printed"] = True
    sign["snapshot_bindings"] = {
        layer: {
            "path_exists": Path(str(rec.get(f"{layer}_snapshot_path", ""))).is_file(),
            "sha256_in_record": rec.get(f"{layer}_snapshot_sha256"),
            "matches_pinned_input": rec.get(f"{layer}_snapshot_sha256") == EXPECT[str({ 'p0': P0, 'p1': P1, 'p2': P2 }[layer])],
        }
        for layer in ("p0", "p1", "p2")
    }
    sign["notes_field"] = rec.get("notes")
    sign["review_controls"] = {"criteria_path": rec.get("criteria_path"), "review_independence_state": rec.get("review_independence_state")}
sign["genuine_signature_present"] = bool(sign.get("signature_is_hex64") and run.returncode == 0)
summary["steps"]["signature"] = sign

if not sign["genuine_signature_present"]:
    summary["aborted"] = True
    summary["abort_reason"] = "NO_GENUINE_SIGNATURE_REGISTRY_REFRESH_NOT_RUN"
    p, h = save("step-summary.json", summary)
    print(json.dumps({"status": "ABORTED_SIGNING", "summary": p, "sha256": h}, sort_keys=True))
    raise SystemExit(4)

# ---- step 3: Registry --refresh exactly once (only after a genuine signature) ----
reg = subprocess.run([PY, "-B", REGISTRAR, "--refresh"], capture_output=True, text=True, env=env)
(OUT / "registry-refresh-r1.stdout.json").write_text(reg.stdout)
(OUT / "registry-refresh-r1.stderr.txt").write_text(reg.stderr)
summary["steps"]["registry_refresh"] = {
    "argv": [PY, "-B", REGISTRAR, "--refresh"],
    "invocations": 1,
    "exit_code": reg.returncode,
    "stdout_len": len(reg.stdout),
    "stdout_sha256": hashlib.sha256(reg.stdout.encode()).hexdigest(),
    "stderr_len": len(reg.stderr),
    "registry_sha256_after": sha(REGISTRY),
    "registry_bytes_after": REGISTRY.stat().st_size,
}

# ---- step 4: bounded readback of the matching delivery (single file, no recursion) ----
rb = {}
if REGISTRY.is_file():
    data = json.loads(REGISTRY.read_bytes())
    for key in ("event", "changed_this_refresh", "delivery_count", "canonical_accepted_count", "new_unreviewed_count", "accepted_count", "generated_at", "active_root_sha256"):
        if key in data:
            rb[key] = data[key]
    rows = data.get("deliveries") or data.get("rows") or []
    rb["total_rows"] = len(rows)
    hits = [r for r in rows if r.get("delivery_identity") == IDENTITY or r.get("delivery_id") == m_delivery]
    rb["matching_rows"] = len(hits)
    rb["matching_row"] = hits[0] if len(hits) == 1 else hits[:2]
    rb["search_mode"] = "single-file parse + exact identity match; no recursive library search"
summary["steps"]["registry_readback"] = {
    "registry_path": str(REGISTRY),
    "registry_sha256_after_readback": sha(REGISTRY),
    "content": rb,
}
summary["acceptance_identity"] = IDENTITY
summary["independent_disposition"] = "ACCEPTED_WITH_NOTES (unchanged; retained limitations preserved)"
summary["research_registration"] = "NOT_DONE_HERE"
summary["economic_execution"] = "NOT_DONE_HERE"

p, h = save("step-summary.json", summary)
print(json.dumps({
    "status": "SIGNED_AND_REGISTRY_REFRESHED",
    "summary_path": p,
    "summary_sha256": h,
    "acceptance_path": acceptance_path,
    "acceptance_sha256": sign.get("acceptance_sha256"),
    "registry_event": rb.get("event"),
    "matching_row": {k: rb.get("matching_row", {}).get(k) for k in ("delivery_id", "delivery_identity", "status", "canonical_accepted", "event_type", "event_id", "acceptance_path", "acceptance_sha256") if isinstance(rb.get("matching_row"), dict) and k in rb.get("matching_row", {})},
}, ensure_ascii=False, sort_keys=True))
