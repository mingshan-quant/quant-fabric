#!/usr/bin/env python3
"""Independent re-execution of the ORIGINAL frozen controls (read-only, no pack,
no signature, no registration) + exact slice check + Registry pre-state."""
import hashlib, importlib.util, json, os
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
INT = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/installed-finite-intake-r1"
CORR = (ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/"
        "installed-finite-correction-r1/capture/b653a13d67e687b87ad939970411d24963c814a3401b8c91692eb41eb882a233/"
        "95c305be06278e23305a173518104eb6bcbf278dcdd9bf392ebb000d2b436b4e")
REPAIR = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/allocation-integration-r1/native-identity-repair-r1/repair_native_identity.py"
INTAKE_SHA = "42ff9ad158c4192062b8465645a03df1947d22ccb33932635324af0134d718a6"
ORIG_SHA = "59050a9c7474309aa86bd27bd4933f7916c75481a9d4770dfbe178b55d26e65b"
CORR_SHA = "697f145e246ce7769455fa8ae67eb44da28983ebfbe01fb1f68949da8ee0d5c5"
out = {}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


# ---------- 1. exact result-slice identity (correct specification) ----------
raw = open(CORR / "stdout.raw", "rb").read()
rcpt = json.loads((CORR / "receipt.json").read_text())
s, e = rcpt["result_slice"]["stdout_byte_range"]
sl = raw[s:e]
rfile = (CORR / "result.jsonl").read_bytes()
event = json.loads(sl.decode())
text = event["text"]
choices_txt = (INT / "choices.contract-correction-r1.native.json").read_text()
out["slice"] = {
    "slice_equals_retained_result_file_bytes": sl == rfile,
    "stdout_is_exactly_slice_plus_prefix": len(raw) - len(sl) == s,
    "result_text_equals_choices_file_text": text == choices_txt.strip() == choices_txt.rstrip("\n"),
    "result_text_json_equals_corrected_choice": json.loads(text) == json.loads(choices_txt),
    "slice_is_single_complete_event": sl.endswith(b"\n") and event.get("type") == "result",
    "event_exit_code": event.get("exit_code"), "event_session": event.get("session_id"),
    "event_tokens": event.get("tokens"),
}

# ---------- 2. frozen control re-execution, in process, zero writes ----------
files_before = {}
for d, _, fs in os.walk(INT):
    for f in fs:
        p = os.path.join(d, f)
        files_before[p] = (os.stat(p).st_mtime_ns, os.path.getsize(p))
try:
    spec = importlib.util.spec_from_file_location("repair_mod", REPAIR)
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    N = R.N
    intake = N.decode(R.pinned(INT / "intake.json", INTAKE_SHA))
    original = N.decode(R.pinned(INT / "choices.native.json", ORIG_SHA))
    corrected = N.decode(R.pinned(INT / "choices.contract-correction-r1.native.json", CORR_SHA))
    root = Path(intake["root"])
    F, pins = N.installed(root, Path(intake["release"]["path"]), R.RELEASE_SHA)
    ctl = {
        "pins_match_intake_source_pins": pins == intake["source_pins"],
        "intake_helper_and_release_pinned": intake["helper_sha256"] == R.HELPER_SHA and intake["release"]["sha256"] == R.RELEASE_SHA,
        "intake_source_identity_status": intake.get("source_identity_status"),
        "original_preflight_errors": R.inspect_choices(F, intake, original),
        "corrected_preflight_errors": R.inspect_choices(F, intake, corrected),
    }
    scope, ready = R.correction_scope(F, intake, original)
    ctl["correction_scope_status"] = scope["status"]
    ctl["correction_scope_ready"] = ready
    ctl["permitted_changes"] = scope["permitted_changes"]
    ctl["allowed_model_seconds_range"] = scope["max_model_seconds_choice_range"]
    try:
        R.validate_revision(F, intake, original, corrected)
        ctl["validate_revision_on_corrected"] = "PASS"
    except Exception as exc:
        ctl["validate_revision_on_corrected"] = "FAIL:" + str(exc)
    # recompute packed bodies from the corrected choice with the frozen builder
    filled = N.fill(F, intake, corrected)
    disk = {n: json.loads((INT / "native" / n).read_text())
            for n in ("decision.json", "policy.json", "resource.json", "receiving.json")}
    ctl["fill_returns_type"] = type(filled).__name__
    ctl["fill_keys"] = sorted(filled) if isinstance(filled, dict) else None
    if isinstance(filled, dict):
        cmp = {}
        for name, body in disk.items():
            key = name.replace(".json", "")
            cand = filled.get(key)
            cmp[name] = (cand == body) if cand is not None else "no_such_fill_key"
        # receiving.json is a Hub-side wrapper, not a builder body
        ctl["recomputed_body_equals_packed"] = cmp
    out["control"] = ctl
except Exception as exc:  # never fail silently
    out["control"] = {"error": repr(exc)}
files_after = {}
for d, _, fs in os.walk(INT):
    for f in fs:
        p = os.path.join(d, f)
        files_after[p] = (os.stat(p).st_mtime_ns, os.path.getsize(p))
out["control_writes"] = {"changed": {k: [files_before.get(k), files_after.get(k)] for k in
                                     set(files_before) | set(files_after)
                                     if files_before.get(k) != files_after.get(k)},
                         "files_scanned": len(files_after)}

# ---------- 3. Registry pre-state for THIS delivery --------------------------
man_p = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json"
man = json.loads(man_p.read_text())
m_sha = sha(man_p)
ident = hashlib.sha256(json.dumps({"manifest_id": man["manifest_id"], "manifest_sha256": m_sha,
                                   "active_root_sha256": man["active_root_sha256"]},
                                  ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":")).encode()).hexdigest()
reg = json.loads((ROOT / "04_reports/canonical_delivery_registry_latest.json").read_text())
rows = reg.get("deliveries") or []
if isinstance(rows, dict):
    rows = [dict(v, **{"_key": k}) for k, v in rows.items()]
mine = [r for r in rows if m_sha in json.dumps(r) or man["manifest_id"] in json.dumps(r)]
out["registry_prestate"] = {
    "registry_sha256": sha(ROOT / "04_reports/canonical_delivery_registry_latest.json"),
    "delivery_count": reg.get("delivery_count"), "canonical_accepted_count": reg.get("canonical_accepted_count"),
    "new_unreviewed_count": reg.get("new_unreviewed_count"), "event": reg.get("event"),
    "generated_at": reg.get("generated_at"), "rows_for_this_delivery": len(mine),
    "delivery_identity": ident,
    "row": mine[0] if len(mine) == 1 else mine,
}
print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True, default=str))
