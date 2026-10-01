"""ir05 part 2: 17 pkgs / 86 selected files vs staged frozen official tarballs (bounded, read-only)."""
import hashlib, json, os, tarfile

QF = "/opt/quant-fabric"
CONT = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
CCR2 = CONT + "/completion-closure-r2"
RPR = CONT + "/runtime-pin-review"
OUT = CONT + "/independent-review-05"
R = {"packages": {}, "deltas": []}

def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()

def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def tgz_members(p):
    m = {}
    with tarfile.open(p, "r:gz") as t:
        for e in t.getmembers():
            if e.isfile():
                f = t.extractfile(e)
                hh = hashlib.sha256()
                for c in iter(lambda: f.read(1 << 20), b""):
                    hh.update(c)
                nm = e.name[len("package/"):] if e.name.startswith("package/") else e.name
                m[nm] = hh.hexdigest()
    return m

pins = json.load(open(CCR2 + "/candidate/qf_research_profile_pins.json"))
off = RPR + "/official"
# stage map: official/<short>/<version>/{package.tgz,package.json,version.json}
stage = {}
for d in sorted(os.listdir(off)):
    vdir = os.path.join(off, d)
    if not os.path.isdir(vdir):
        continue
    for v in sorted(os.listdir(vdir)):
        inner = os.path.join(vdir, v)
        tg = os.path.join(inner, "package.tgz")
        if os.path.exists(tg):
            stage[d] = {"version": v, "tgz": tg, "dir": inner}

EXT = CCR2 + "/official-source/extension-rc2.tgz"
ext_members = tgz_members(EXT)
new_hashes, old_hashes = [], []
for p in pins["packages"]:
    nm, files = p["name"], p["files"]
    short = nm.split("/")[-1]
    rec = {"name": nm, "files": len(files)}
    if nm == "@deepseek-ai/dsh-deepseek-llm-api-extensions":
        src = "official-source/extension-rc2.tgz (rc.2)"
        members = ext_members
        rec["source"] = src
        rec["staged_version"] = "0.1.5-rc.2"
    elif short in stage:
        members = tgz_members(stage[short]["tgz"])
        rec["source"] = stage[short]["tgz"]
        rec["staged_version"] = stage[short]["version"]
    else:
        rec["source"] = None
        members = {}
    ok, bad, miss = [], [], []
    for rel, h in files.items():
        if rel in members and members[rel] == h:
            ok.append(rel)
        elif rel in members:
            bad.append({"f": rel, "pin": h, "staged": members[rel]})
        else:
            miss.append(rel)
    rec.update({"ok": len(ok), "bad": bad, "missing": miss})
    R["packages"][nm] = rec

tot_ok = sum(v["ok"] for v in R["packages"].values())
tot = sum(v["files"] for v in R["packages"].values())
R["totals"] = {"ok": tot_ok, "files": tot, "packages": len(R["packages"])}
print("packages=%d files=%d matched=%d" % (len(R["packages"]), tot, tot_ok))
for nm, v in R["packages"].items():
    status = "OK" if v["ok"] == v["files"] else ("BAD" if v["bad"] else "MISS")
    print("  %-46s %2d/%2d %s %s" % (nm, v["ok"], v["files"], status, v.get("staged_version")))

# delta vs rc.1-era record (which of the 86 are NOT in actual-official-verification.json)
blob = open(RPR + "/actual-official-verification.json", encoding="utf-8", errors="replace").read()
absent = []
for p in pins["packages"]:
    for rel, h in p["files"].items():
        if h not in blob:
            absent.append({"pkg": p["name"], "file": rel, "sha256": h})
R["hashes_absent_from_rc1_era_record"] = absent
print("hashes absent from rc.1-era official record:", absent)

# isolated-runtime anchor status
fx = RPR + "/fixture-preparation.json"
R["fixture_preparation"] = json.load(open(fx)) if os.path.exists(fx) else None
iso_paths = []
for cand in ("isolated-runtime", "fixture/isolated-runtime", "remote-isolated"):
    p = os.path.join(RPR, cand)
    iso_paths.append({"path": p, "exists": os.path.exists(p)})
R["isolated_runtime_path_check"] = iso_paths
R["fixture_dir"] = sorted(os.listdir(RPR + "/fixture"))
print("fixture-preparation:", json.dumps(R["fixture_preparation"], ensure_ascii=False)[:900])
print("isolated path check:", iso_paths)

json.dump(R, open(OUT + "/ir05-pins-stage-results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("SUMMARY matched=%d/%d bad_pkgs=%d" % (tot_ok, tot, sum(1 for v in R["packages"].values() if v["bad"])))
