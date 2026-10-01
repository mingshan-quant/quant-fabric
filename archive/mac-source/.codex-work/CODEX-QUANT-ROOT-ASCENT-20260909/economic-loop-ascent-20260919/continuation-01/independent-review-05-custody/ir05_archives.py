"""ir05 part 3: archive-level authenticity of staged official tarballs (npm dist integrity / declared sha512)."""
import base64, hashlib, json, os

CONT = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
CCR2 = CONT + "/completion-closure-r2"
RPR = CONT + "/runtime-pin-review"
OUT = CONT + "/independent-review-05"

def hashes(p):
    h256, h512 = hashlib.sha256(), hashlib.sha512()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h256.update(c); h512.update(c)
    return h256.hexdigest(), base64.b64encode(h512.digest()).decode()

blobs = {}
for nm in ("cached-official-verification.json", "actual-official-verification.json", "official-cli-rc1.json", "cached-runtime.json"):
    blobs[nm] = open(RPR + "/" + nm, encoding="utf-8", errors="replace").read()

R = {"archives": [], "at_note": "model-free archive identity"}
off = RPR + "/official"
rows = []
for d in sorted(os.listdir(off)):
    vdir = os.path.join(off, d)
    if not os.path.isdir(vdir):
        continue
    for v in sorted(os.listdir(vdir)):
        tg = os.path.join(vdir, v, "package.tgz")
        if os.path.exists(tg):
            s256, s512b64 = hashes(tg)
            where = [k for k, t in blobs.items() if s512b64 in t or s256 in t]
            rows.append({"pkg": d, "version": v, "bytes": os.path.getsize(tg), "sha256": s256,
                         "integrity_sha512_b64": "sha512-" + s512b64, "integrity_found_in": where})
ext = CCR2 + "/official-source/extension-rc2.tgz"
s256, s512b64 = hashes(ext)
ext_row = {"pkg": "dsh-deepseek-llm-api-extensions", "version": "0.1.5-rc.2", "bytes": os.path.getsize(ext),
           "sha256": s256, "integrity_sha512_b64": "sha512-" + s512b64,
           "declared_in_extension_review": "sha512-zue4FWkj7Srg8mAwA6XNqT560NkraILiYtAwIcpT4mmt1Nlim+m55x7ACNkwA5Es0uCkEFAU1H6wHSnR7l2EfQ==",
           "integrity_match": ("sha512-" + s512b64) == "sha512-zue4FWkj7Srg8mAwA6XNqT560NkraILiYtAwIcpT4mmt1Nlim+m55x7ACNkwA5Es0uCkEFAU1H6wHSnR7l2EfQ=="}
R["archives"] = rows
R["extension_archive"] = ext_row
ok = sum(1 for r in rows if r["integrity_found_in"])
non_ext = sum(1 for r in rows if "extensions" not in r["pkg"])
print("staged tarballs=%d (non-extension=%d); integrity corroborated in frozen records: %d" % (len(rows), non_ext, ok))
for r in rows:
    print("  %-46s v%-12s %7d %s %s" % (r["pkg"], r["version"], r["bytes"], r["sha256"][:16], r["integrity_found_in"]))
print("extension:", json.dumps(ext_row, ensure_ascii=False))
R["summary"] = {"staged": len(rows), "integrity_corroborated": ok, "extension_archive_integrity_match": ext_row["integrity_match"]}

# --- delivered subject record + native-side identity reconciliation ---
deliv = json.load(open(CCR2 + "/DELIVERY.json"))
R["delivery_status"] = {k: deliv.get(k) for k in ("status", "dispatch", "independent_acceptance", "paid_model_calls", "production_writes",
                                                  "optimized_repeat_tests", "unique_tests", "next_receiver", "published_by_helper")}
R["delivery_qualification"] = deliv.get("production_artifact_qualification")
R["delivery_comp_policy"] = {"completion_policy": deliv.get("completion_policy"), "sha256": deliv.get("completion_policy_sha256")}
R["delivery_preparation"] = deliv.get("preparation")
# manifest_identity_hash derivation probes (bounded, read-only)
pins = json.load(open(CCR2 + "/candidate/qf_research_profile_pins.json"))
cands = {
    "sha256(zip_manifest_member)": hashlib.sha256(open(CCR2 + "/release130/local-worker-client_windows_v1_v130_manifest.json", "rb").read()).hexdigest(),
    "sha256(staged_zip)": hashlib.sha256(open(CCR2 + "/release130/local-worker-client_windows_v1_v130.zip", "rb").read()).hexdigest(),
    "sha256(canonical_json_files_section)": hashlib.sha256(json.dumps(json.load(open(CCR2 + "/MANIFEST.json"))["files"], sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
}
R["manifest_identity_derivation_probes"] = cands
R["manifest_identity_declared"] = deliv.get("preparation", {}).get("manifest_identity_sha256")
# native-side: does the authenticated130 preflight / real raw carry the 86 file hashes or at least the pins/guard identities?
all86 = [h for p in pins["packages"] for h in p["files"].values()]
for nm, p in (("preflight130-raw-inspection.json", CONT + "/preflight130-raw-inspection.json"),
              ("chain-evidence/20260920T014635921094Z.json", CONT + "/chain-evidence/20260920T014635921094Z.json"),
              ("grammar-r6/actual130.json", CCR2 + "/../grammar-r6/actual130.json")):
    if not os.path.exists(p):
        continue
    t = open(p, encoding="utf-8", errors="replace").read()
    R.setdefault("native_side_reconciliation", {})[nm] = {
        "bytes": os.path.getsize(p), "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest(),
        "pins_sha256_present": "3fe6ffe67239d2c17f9f83e0c8f3826621321285738e54be3be8ffb78439e3a7" in t,
        "guard_sha256_present": "e37d0a1dc7c8eb0ab147d531dfabb6e9d2d25d744187e5a8c1fb262f04602e2e" in t,
        "per_file_hashes_present_of_86": sum(1 for h in set(all86) if h in t),
    }
print("native-side reconciliation:", json.dumps(R.get("native_side_reconciliation", {}), ensure_ascii=False)[:700])
print("delivery status:", json.dumps(R["delivery_status"], ensure_ascii=False))
json.dump(R, open(OUT + "/ir05-archive-identity.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("SUMMARY", R["summary"])
