#!/usr/bin/env python3
"""Resolve harness flags + compute run03 window + old07 preservation + pre-state."""
import hashlib, json, os, re

ROOT = "/opt/quant-fabric"
INT = f"{ROOT}/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/installed-finite-intake-r1"
CORR = (f"{ROOT}/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/"
        "installed-finite-correction-r1/capture/b653a13d67e687b87ad939970411d24963c814a3401b8c91692eb41eb882a233/"
        "95c305be06278e23305a173518104eb6bcbf278dcdd9bf392ebb000d2b436b4e")
LINE = f"{ROOT}/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/r9-lineage-627f0bac-20260929-03"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


out = {}
nd = f"{INT}/native"

# --- A. window field comparison, field by field -----------------------------
ch, dec, pol, res = (load(f"{INT}/choices.contract-correction-r1.native.json"),
                     load(f"{nd}/decision.json"), load(f"{nd}/policy.json"), load(f"{nd}/resource.json"))
out["A_windows"] = {
    "choices": [ch["at_utc"], ch["not_before"], ch["expires_at"]],
    "decision_top_at_utc": dec["at_utc"],
    "decision_policy_not_before": dec["policy"]["not_before"],
    "decision_policy_expires_at": dec["policy"]["expires_at"],
    "policy_not_before": pol["not_before"],
    "policy_expires_at": pol["expires_at"],
    "resource_not_before": res["not_before"],
    "resource_expires_at": res["expires_at"],
}
vals = {str(v) for v in [ch["at_utc"], ch["not_before"], ch["expires_at"], dec["at_utc"],
                         dec["policy"]["not_before"], dec["policy"]["expires_at"], pol["not_before"],
                         pol["expires_at"], res["not_before"], res["expires_at"]]}
out["A_distinct_window_values"] = sorted(vals)

# --- B. what exactly is every "600" occurrence ------------------------------
targets = [f"{nd}/decision.json", f"{nd}/policy.json", f"{nd}/packing-receipt.json",
           f"{INT}/material_contract.json", f"{INT}/consumer_version.json", f"{INT}/intake.json",
           f"{INT}/choices.native.json", f"{ROOT}/11_packages/research_supply/economic-loop-c01-governed-successor-07/policy.json"]
hits = []
for p in targets:
    txt = open(p, encoding="utf-8").read()
    for m in re.finditer("600", txt):
        ctx = txt[max(0, m.start() - 60):m.end() + 20].replace("\n", " ")
        hits.append({"path": os.path.basename(p), "context": ctx})
out["B_600_contexts"] = hits

# --- C. result slice vs stdout ---------------------------------------------
raw = open(f"{CORR}/stdout.raw", "rb").read()
rc = load(f"{CORR}/receipt.json")
s, e = rc["result_slice"]["stdout_byte_range"]
sl = raw[s:e]
txt = load(f"{CORR}/result.jsonl")["text"]
out["C_slice"] = {"stdout_bytes": len(raw), "range": [s, e], "slice_bytes": len(sl),
                  "slice_equals_text": sl.decode() == txt,
                  "slice_equals_text_stripped": sl.decode().rstrip("\n") == txt.rstrip("\n"),
                  "text_json_equal": json.loads(sl.decode()) == json.loads(txt),
                  "slice_tail_repr": repr(sl[-3:].decode()),
                  "choices_file_bytes": os.path.getsize(f"{INT}/choices.contract-correction-r1.native.json"),
                  "choices_json_equal_capture": json.loads(sl.decode()) == ch}

# --- D. run03 lineage window + service counts ------------------------------
names = ["before", "old-before-probe", "drained", "new-drill-probe", "old-rollback-probe",
         "new-final-probe", "restoration", "summary"]
lin = {}
for n in names:
    p = f"{LINE}/{n}.json"
    d = load(p)
    rec = {"at_ns": d.get("at_ns"), "code": d.get("code"), "status": d.get("status")}
    for key in ("exit_code", "exit", "services", "active_tasks", "all_local_mirror_bytes_equal"):
        if key in d:
            v = d[key]
            rec[key] = len(v) if isinstance(v, (list, dict)) else v
    lin[n] = rec
    lin[n]["sha256"] = sha(p)
out["D_lineage"] = lin
ns = {n: lin[n]["at_ns"] for n in names if lin[n]["at_ns"]}
if len(ns) > 1:
    lo, hi = min(ns.values()), max(ns.values())
    out["D_window_seconds_all_probes"] = round((hi - lo) / 1e9, 3)
    ordered = sorted(ns.items(), key=lambda kv: kv[1])
    out["D_order"] = [(k, round((v - lo) / 1e9, 3)) for k, v in ordered]
    drained = ns.get("drained")
    restored = ns.get("restoration")
    if drained and restored:
        out["D_drain_to_restore_seconds"] = round((restored - drained) / 1e9, 3)

# --- E. old07 + history preservation, currently ---------------------------
bj = load(f"{LINE}/before.json")
hist = bj.get("history", {})
badh = {p: {"expected": h, "now": sha(p)} for p, h in hist.items()
        if not os.path.isfile(p) or sha(p) != h}
out["E_history_entries"] = len(hist)
out["E_history_mismatches_now"] = badh
out["E_database_copied"] = bj.get("database_copied")
old07 = f"{ROOT}/11_packages/research_supply/economic-loop-c01-governed-successor-07/policy.json"
out["E_old07_policy"] = {"sha256": sha(old07), "mtime_ns": os.stat(old07).st_mtime_ns,
                         "in_history": hist.get(old07)}

# --- F. signature / registry pre-state ------------------------------------
REG = f"{ROOT}/04_reports/canonical_delivery_registry_latest.json"
man_p = (f"{ROOT}/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/"
         "deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json")
man = load(man_p)
m_sha = sha(man_p)
root_sha = man["active_root_sha256"]
ident = hashlib.sha256(json.dumps({"manifest_id": man["manifest_id"], "manifest_sha256": m_sha,
                                   "active_root_sha256": root_sha}, ensure_ascii=False,
                                  sort_keys=True, separators=(",", ":")).encode()).hexdigest()
out["F_delivery_identity"] = ident
out["F_acceptance_dir"] = {"exists": os.path.isdir(f"{ROOT}/15_hub_acceptance"),
                           "existing_records_for_identity": sorted(
                               f for f in os.listdir(f"{ROOT}/15_hub_acceptance")
                               if f.startswith(ident)) if os.path.isdir(f"{ROOT}/15_hub_acceptance") else None}
if os.path.isfile(REG):
    rt = open(REG, encoding="utf-8").read()
    out["F_registry"] = {"sha256": sha(REG), "bytes": os.path.getsize(REG),
                         "mentions_manifest_sha": rt.count(m_sha),
                         "mentions_manifest_id": rt.count(man["manifest_id"]),
                         "mentions_delivery_identity": rt.count(ident)}
    try:
        rj = json.loads(rt)
        out["F_registry_keys"] = sorted(rj)[:20] if isinstance(rj, dict) else f"list[{len(rj)}]"
    except ValueError as exc:
        out["F_registry_parse_error"] = str(exc)
print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
