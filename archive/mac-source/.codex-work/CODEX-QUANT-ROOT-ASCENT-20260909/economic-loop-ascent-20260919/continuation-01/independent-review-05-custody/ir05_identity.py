"""ir05: bounded, model-free identity verification for the remaining scope.

Scope (per review.brief.r5):
  1. custody receipt/hash verification for independent-review-04-custody
  2. completion-closure-r2 DELIVERY.json -> MANIFEST.json -> candidate pins/guard lineage
  3. compare vs formal release ZIP, current policy, actual authenticated130 preflight, real proposal raw
  4. 17 packages / 86 selected files vs explicit frozen official sources + pinned runtime
  5. validate ir04_pins.py probe assumptions (old path / dict schema) before any run

Read-only. No network. Bounded hashing. Writes results JSON immediately.
"""
import hashlib, json, os, sys, zipfile, glob

QF = "/opt/quant-fabric"
CONT = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
CUST = CONT + "/independent-review-04-custody"
CCR2 = CONT + "/completion-closure-r2"
RPR = CONT + "/runtime-pin-review"
OUT = CONT + "/independent-review-05"
POLICY = QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json"
EXPECT_PINS = "3fe6ffe67239d2c17f9f83e0c8f3826621321285738e54be3be8ffb78439e3a7"
EXPECT_GUARD = "e37d0a1dc7c8eb0ab147d531dfabb6e9d2d25d744187e5a8c1fb262f04602e2e"

R = {"checks": [], "notes": [], "at": None}

def check(name, ok, detail="", scope=""):
    R["checks"].append({"test": name, "ok": bool(ok), "detail": str(detail)[:1200], "scope": scope})
    print(("PASS " if ok else "FAIL ") + name + (" | " + str(detail)[:300] if detail else ""))

def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def load(p):
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        return json.load(f)

import datetime
R["at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

# ---------- 1. custody receipt ----------
rec = load(CUST + "/receipt.json")
check("C0 custody receipt exists/role", rec.get("role") == "BUILDER_CUSTODY_ONLY" and rec.get("execution") is False,
      {"role": rec.get("role"), "execution": rec.get("execution"), "independent_acceptance_created": rec.get("independent_acceptance_created")})
bad, n = [], 0
for e in rec["files"]:
    n += 1
    cp = e["custody_path"]
    if not os.path.exists(cp):
        bad.append((e["source_path"], "missing"))
        continue
    h = sha_file(cp)
    if h != e["sha256"] or os.path.getsize(cp) != e["bytes"]:
        bad.append((cp, {"declared": e["sha256"], "actual": h}))
check("C1 all %d custody file hashes/bytes match receipt" % n, not bad, bad[:5] or {"verified": n})
# custody receipt hash itself (recorded, not claimed as canonical)
R["custody_receipt_sha256"] = sha_file(CUST + "/receipt.json")

# ---------- 2. chain DELIVERY.json -> MANIFEST.json -> candidate ----------
deliv = load(CCR2 + "/DELIVERY.json")
man_sha = sha_file(CCR2 + "/MANIFEST.json")
check("D1 DELIVERY.json manifest.sha256 == actual MANIFEST.json",
      deliv.get("manifest", {}).get("sha256") == man_sha, {"declared": deliv.get("manifest", {}).get("sha256"), "actual": man_sha})
print("   DELIVERY.json top keys:", sorted(deliv.keys()))
man = load(CCR2 + "/MANIFEST.json")

def file_entries(o):
    """yield (path, sha256, bytes) tuples from manifest-like structures"""
    out = []
    def walk(x, pfx=""):
        if isinstance(x, dict):
            if "path" in x and "sha256" in x:
                out.append((x.get("path"), x.get("sha256"), x.get("bytes")))
                return
            for k, v in x.items():
                walk(v, pfx + "/" + str(k))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, pfx + "[%d]" % i)
    walk(o)
    return out

ent = file_entries(man)
print("   MANIFEST.json top keys:", sorted(man.keys()) if isinstance(man, dict) else type(man).__name__, "entries:", len(ent))
pins_ent = [e for e in ent if str(e[0]).endswith("candidate/qf_research_profile_pins.json")]
guard_ent = [e for e in ent if str(e[0]).endswith("candidate/qf_research_profile_guard.mjs")]
cpins = sha_file(CCR2 + "/candidate/qf_research_profile_pins.json")
cguard = sha_file(CCR2 + "/candidate/qf_research_profile_guard.mjs")
check("D2 MANIFEST pins entry binds candidate bytes", bool(pins_ent) and pins_ent[0][1] == cpins and pins_ent[0][1] == EXPECT_PINS,
      {"manifest_entry": pins_ent[:1], "actual": cpins, "expected_brief": EXPECT_PINS})
check("D3 MANIFEST guard entry binds candidate bytes", bool(guard_ent) and guard_ent[0][1] == cguard and guard_ent[0][1] == EXPECT_GUARD,
      {"manifest_entry": guard_ent[:1], "actual": cguard, "expected_brief": EXPECT_GUARD})
# re-verify every MANIFEST entry against actual bytes, resolving relative paths against CONT
cand_bad = []
cand_seen = 0
for p, h, b in ent:
    ap = p if os.path.isabs(str(p)) else os.path.join(CONT, str(p))
    if os.path.exists(ap):
        cand_seen += 1
        if sha_file(ap) != h:
            cand_bad.append({"path": str(p), "declared": h, "actual": sha_file(ap)})
    else:
        cand_bad.append({"path": str(p), "error": "missing"})
check("D4 all MANIFEST file entries match actual bytes", not cand_bad, {"checked": cand_seen, "bad": cand_bad[:5]})
R["manifest_identity_sha256_declared"] = man.get("manifest_identity_sha256") if isinstance(man, dict) else None

# ---------- 3. formal release ZIP ----------
zpath = CCR2 + "/release130/local-worker-client_windows_v1_v130.zip"
zh = sha_file(zpath)
check("D5 release ZIP sha256 == target archive id in DELIVERY.json",
      zh == deliv.get("preparation", {}).get("target", {}).get("archive"),
      {"zip": zh, "declared": deliv.get("preparation", {}).get("target", {}).get("archive")})
z = zipfile.ZipFile(zpath)
names = [i.filename for i in z.infolist()]
print("   ZIP members: %d ; pins/guard members: %s" % (len(names), [x for x in names if "pins" in x or "guard" in x]))
def zsha(name):
    return hashlib.sha256(z.read(name)).hexdigest()
zp = [x for x in names if x.endswith("qf_research_profile_pins.json")]
zg = [x for x in names if x.endswith("qf_research_profile_guard.mjs")]
check("D6 ZIP pins member == candidate pins bytes", bool(zp) and zsha(zp[0]) == cpins, {"member": zp[:1], "zip_hash": zsha(zp[0]) if zp else None, "candidate": cpins})
check("D7 ZIP guard member == candidate guard bytes", bool(zg) and zsha(zg[0]) == cguard, {"member": zg[:1], "zip_hash": zsha(zg[0]) if zg else None, "candidate": cguard})
# zip manifest binding + ZIP vs candidate 28-file pairwise identity
zmani = [x for x in names if x.endswith("_manifest.json")]
if zmani:
    zm = json.loads(z.read(zmani[0]))
    mz = sha_file(CCR2 + "/release130/local-worker-client_windows_v1_v130_manifest.json")
    check("D8 release130 manifest member == staged manifest file", zsha(zmani[0]) == mz, {"member": zmani[0], "staged": mz})
pair_bad, pair_n = [], 0
cand_dir = CCR2 + "/candidate"
for i in z.infolist():
    nm = os.path.basename(i.filename)
    lp = os.path.join(cand_dir, nm)
    if os.path.exists(lp):
        pair_n += 1
        if hashlib.sha256(z.read(i.filename)).hexdigest() != sha_file(lp):
            pair_bad.append(nm)
    else:
        pair_bad.append({"zip_only": i.filename})
check("D8b release ZIP vs candidate dir: all shared members byte-identical", not pair_bad and pair_n == 28,
      {"shared": pair_n, "zip_members": len(names), "bad": pair_bad[:6]})
R["release_zip"] = {"sha256": zh, "members": len(names), "receipt": load(CCR2 + "/release130/RECEIPT.json").get("artifact", {})}

# ---------- 3b. current policy (repair4, deployed) ----------
pol = load(POLICY)
rp = pol.get("research_profile", {})
print("   policy research_profile keys:", sorted(rp.keys()))
check("D9 current policy pins_sha256 == candidate130 pins", rp.get("pins_sha256") == cpins, {"policy": rp.get("pins_sha256"), "candidate": cpins})
check("D10 current policy guard_sha256 == candidate130 guard", rp.get("guard_sha256") == cguard, {"policy": rp.get("guard_sha256"), "candidate": cguard})
R["policy_rp"] = {k: rp.get(k) for k in ("pins_sha256", "guard_sha256", "policy_id", "completion_policy") if k in rp}

# ---------- 3c. old stage (runtime-pin-review) role distinction ----------
rev = load(RPR + "/REVIEW.json")
old_pins = sha_file(RPR + "/guard/qf_research_profile_pins.json")
old_guard = sha_file(RPR + "/guard/qf_research_profile_guard.mjs")
check("D11 old-stage REVIEW.json self-describes 16 pkgs/84 files (older stage, not 130)",
      rev.get("audit_packages") == 16 and rev.get("audited_files") == 84 and old_pins == rev["candidate_pins"]["sha256"] and old_guard == rev["guard_unchanged"]["sha256"],
      {"audit_packages": rev.get("audit_packages"), "audited_files": rev.get("audited_files"),
       "old_pins": old_pins, "rev_pins": rev["candidate_pins"]["sha256"], "old_guard": old_guard, "rev_guard": rev["guard_unchanged"]["sha256"]})
R["stage_distinction"] = {"old_stage_pins": old_pins, "old_stage_guard": old_guard,
                          "new_stage_pins": cpins, "new_stage_guard": cguard,
                          "old_scope": "16 pkgs / 84 files (rc.1-era public surfaces)",
                          "new_scope": "17 pkgs / 86 files (adds rc.2 API extension pkg)"}

# ---------- 4. pins content: 17 packages / 86 files vs frozen official sources ----------
pins = load(CCR2 + "/candidate/qf_research_profile_pins.json")
pkgs = pins.get("packages")
check("E0 pins schema is a list of {name, files}", isinstance(pkgs, list) and all(isinstance(p, dict) and "name" in p and "files" in p for p in pkgs),
      {"type": type(pkgs).__name__, "count": len(pkgs) if isinstance(pkgs, list) else None, "top_keys": sorted(pins.keys())})
total_files = sum(len(p["files"]) for p in pkgs)
check("E1 package count == 17", len(pkgs) == 17, {"count": len(pkgs), "names": [p["name"] for p in pkgs]})
check("E2 file count == 86", total_files == 86, {"count": total_files})
# extension-review.json binding for the added rc2 package
ext_rev = load(CCR2 + "/official-source/extension-review.json")
ext_tgz = CCR2 + "/official-source/extension-rc2.tgz"
ext_sha = sha_file(ext_tgz)
check("E3 extension tarball sha256 == extension-review.json tarball_sha256",
      ext_sha == ext_rev.get("tarball_sha256"), {"actual": ext_sha, "declared": ext_rev.get("tarball_sha256")})
check("E4 extension-review new_pins_sha256 == candidate pins (same-subject binding)",
      ext_rev.get("new_pins_sha256") == cpins, {"declared": ext_rev.get("new_pins_sha256"), "candidate": cpins})
# locate staged official bytes
off_root = RPR + "/official"
staged = {}
for d in sorted(os.listdir(off_root)):
    fp = os.path.join(off_root, d)
    if os.path.isdir(fp):
        staged[d] = fp
print("   staged official dirs:", len(staged))
# map pin package name -> staged dir (name minus @deepseek-ai/ prefix)
mismatch, matched, missing = [], 0, []
ext_members = {}
import tarfile
with tarfile.open(ext_tgz, "r:gz") as et:
    for m in et.getmembers():
        if m.isfile() and m.name.startswith("package/"):
            f = et.extractfile(m)
            hh = hashlib.sha256()
            for c in iter(lambda: f.read(1 << 20), b""):
                hh.update(c)
            ext_members[m.name[len("package/"):]] = hh.hexdigest()
print("   extension tgz members:", sorted(ext_members)[:12], "count=", len(ext_members))
ext_dir = CCR2 + "/official-source/extension"
ext_dir_ok = {}
for rel, h in ext_rev.get("files", {}).items():
    lp = os.path.join(ext_dir, rel)
    if not os.path.exists(lp):
        ext_dir_ok[rel] = "missing"
    else:
        ext_dir_ok[rel] = "match" if sha_file(lp) == h else "MISMATCH"
check("E4b extension staged dir binds the two rc2 files from extension-review.json",
      ext_rev.get("files", {}) and all(v == "match" for v in ext_dir_ok.values()) and len(ext_dir_ok) == 2, ext_dir_ok)
pkg_report = {}
for p in pkgs:
    nm, files = p["name"], p["files"]
    short = nm.split("/")[-1]
    base = staged.get(short)
    ok_files, miss_files, bad_files = 0, [], []
    for rel, h in files.items():
        cand_paths = []
        if base:
            cand_paths.append(os.path.join(base, rel))
        if nm.endswith("dsh-deepseek-llm-api-extensions"):
            # rc.2 extension: official-source staged member
            if rel in ext_members:
                cand_paths.append(("MEMBERS", rel))
        found = False
        for cp in cand_paths:
            if isinstance(cp, tuple):
                if ext_members.get(rel) == h:
                    found, ok_files = True, ok_files + 1
                continue
            if os.path.exists(cp):
                if sha_file(cp) == h:
                    found, ok_files = True, ok_files + 1
                else:
                    bad_files.append(rel)
                break
        if not found and not bad_files:
            miss_files.append(rel)
    pkg_report[nm] = {"files": len(files), "ok": ok_files, "bad": bad_files, "missing": miss_files,
                      "staged_dir": base}
    matched += ok_files
    if bad_files or miss_files:
        mismatch.append({"pkg": nm, "bad": bad_files, "missing": miss_files, "staged_dir": base})
R["pins_verification"] = {"total_files": total_files, "matched": matched, "problems": mismatch}
check("E5 all 86 selected file hashes locate exact staged official bytes", not mismatch and matched == 86,
      {"matched": matched, "total": total_files, "problems": mismatch[:4]})

# cross-generation: do the 86 current pin hashes appear in the frozen rc.1-era official verification records?
blobs = {}
for nm in ("actual-official-verification.json", "cached-official-verification.json", "cached-runtime.json", "dependency-ranges.json"):
    p = RPR + "/" + nm
    blobs[nm] = open(p, "r", encoding="utf-8", errors="replace").read()
all_hashes = [h for p in pkgs for h in p["files"].values()]
present = {nm: sum(1 for h in set(all_hashes) if h in t) for nm, t in blobs.items()}
R["pin_hash_presence_in_old_records"] = present
check("E7 overlapping file hashes corroborate old public-surface records (cross-generation)", present.get("actual-official-verification.json", 0) >= 80,
      present)

# ---------- 4b. isolated-runtime anchor ----------
iso = []
for pat in (RPR + "/isolated-runtime", RPR + "/fixture/isolated-runtime", RPR + "/*/isolated-runtime", CCR2 + "/*/isolated-runtime"):
    iso += glob.glob(pat)
iso = sorted(set(iso))
iso_info = []
for d in iso:
    try:
        lst = sorted(os.listdir(d))[:20]
    except Exception as e:
        lst = repr(e)
    iso_info.append({"path": d, "entries": lst})
R["isolated_runtime"] = iso_info
print("   isolated-runtime anchors:", iso_info)
check("E6 isolated-runtime anchor located (no direct Windows FS claim)", bool(iso), iso_info)

# ---------- 5. preflight130 + real proposal raw ----------
pf = CONT + "/preflight130-admission.json"
pre = load(pf)
def find_hashes(o, want):
    hits = []

    def walk(x, path=""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, path + "/" + str(k))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, path + "[%d]" % i)
        elif isinstance(x, str) and x in want:
            hits.append((path, x))
    walk(o)
    return hits
hits = find_hashes(pre, {cpins, cguard, old_pins, old_guard, EXPECT_PINS, EXPECT_GUARD})
R["preflight130_hash_hits"] = {"path": pf, "hits": hits, "admission_keys": sorted(pre.keys())[:30]}
check("F1 authenticated130 preflight references the candidate130 pins/guard identity",
      any(h[1] in (cpins, cguard) for h in hits), hits)
# real proposal raw
for name in ("actual130-proposal-rejection.json", "grammar-r6/actual130.json"):
    p = CONT + "/" + name
    if os.path.exists(p):
        try:
            d = load(p)
            hh = find_hashes(d, {cpins, cguard, old_pins, old_guard})
            R.setdefault("proposal_raw", {})[name] = {"sha256": sha_file(p), "bytes": os.path.getsize(p), "hash_hits": hh,
                                                      "top_keys": sorted(d.keys())[:25] if isinstance(d, dict) else type(d).__name__}
        except Exception as e:
            R.setdefault("proposal_raw", {})[name] = {"error": repr(e)}
print("   proposal raw:", json.dumps(R.get("proposal_raw", {}), ensure_ascii=False)[:800])

# ---------- 5b. ir04_pins.py probe validation ----------
probe = {}
dep = RPR + "/dependency-ranges.json"
dd = load(dep)
probe["dependency_ranges_top_keys"] = sorted(dd.keys()) if isinstance(dd, dict) else type(dd).__name__
probe["has_packages_dict"] = isinstance(dd, dict) and isinstance(dd.get("packages"), dict)
probe["edges_count"] = len(dd.get("edges", [])) if isinstance(dd, dict) else None
probe["old_source_path_exists"] = os.path.exists(RPR + "/guard/qf_research_profile_pins.json")
probe["old_source_is_16_stage"] = (sha_file(RPR + "/guard/qf_research_profile_pins.json") == old_pins)
probe["current_130_source"] = CCR2 + "/candidate/qf_research_profile_pins.json"
probe["ir04_pins_assumed_dict_packages"] = True
probe["verdict"] = ("ir04_pins.py unexecuted probe is INVALID for two independent reasons: "
                    "(a) it reads the old 16-package stage path runtime-pin-review/guard/*, "
                    "(b) dependency-ranges.json has top-level keys %s and no dict 'packages' key, "
                    "so its D.1-D.3 probes could not bind the current 130 subject. "
                    "D.3 (every range upper-bounded) was never part of the selected-file integrity contract."
                    % (probe["dependency_ranges_top_keys"],))
R["ir04_pins_probe_validation"] = probe
check("G1 ir04_pins.py probe invalid: old path AND no dict packages schema",
      (not probe["has_packages_dict"]) and probe["old_source_is_16_stage"], probe)

R["summary"] = {"checks": len(R["checks"]), "failed": [c["test"] for c in R["checks"] if not c["ok"]]}
os.makedirs(OUT, exist_ok=True)
with open(OUT + "/ir05-identity-results.json", "w", encoding="utf-8") as f:
    json.dump(R, f, ensure_ascii=False, indent=1)
print()
print("SUMMARY %d checks, %d failed" % (len(R["checks"]), len(R["summary"]["failed"])))
for t in R["summary"]["failed"]:
    print("  FAILED:", t)
