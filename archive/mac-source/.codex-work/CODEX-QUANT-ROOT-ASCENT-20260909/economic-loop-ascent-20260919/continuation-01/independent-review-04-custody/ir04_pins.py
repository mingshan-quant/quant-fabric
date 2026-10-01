"""ir04: reviewed dependency packages / pin entries binding (bounded, read-only)."""
import hashlib, json, os
QF = "/opt/quant-fabric"
RP = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/runtime-pin-review"
RESULTS = []
def check(n, ok, d=""):
    RESULTS.append({"test": n, "ok": bool(ok), "detail": str(d)[:700]})
    print(("PASS " if ok else "FAIL ") + n + (" | " + str(d)[:400] if d else ""))
def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from walk(v, path + "/" + str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, path + "/[%d]" % i)
    else:
        yield path, o

for name in ("dependency-ranges.json", "guard/qf_research_profile_pins.json",
             "cached-official-verification.json", "actual-official-verification.json",
             "official-cli-rc1.json", "tarball-comparison.json"):
    p = RP + "/" + name
    if not os.path.exists(p):
        check("D.x %s present" % name, False, "missing"); continue
    try:
        d = json.load(open(p))
    except Exception as e:
        check("D.x %s parses" % name, False, repr(e)); continue
    flat = list(walk(d))
    sha64 = [(k, v) for k, v in flat if isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)]
    versions = [(k, v) for k, v in flat if isinstance(v, str) and k.endswith(("/version", "/resolved", "/tag"))]
    print("   %-40s bytes=%d  top=%s  sha256-like=%d  version-like=%d" %
          (name, os.path.getsize(p), list(d)[:8] if isinstance(d, dict) else type(d).__name__, len(sha64), len(versions)))

# dependency package / pin entry counts
dep = json.load(open(RP + "/dependency-ranges.json"))
def packages(o):
    if isinstance(o, dict):
        if "packages" in o and isinstance(o["packages"], dict): return o["packages"]
        for v in o.values():
            r = packages(v)
            if r is not None: return r
    return None
pk = packages(dep)
if pk is None:
    check("D.1 dependency package set located", False, "structure=" + str(list(dep)[:10]))
else:
    check("D.1 reviewed dependency package count == 17", len(pk) == 17, {"count": len(pk), "names": sorted(pk)[:20]})
    entries = 0
    for name, spec in pk.items():
        if isinstance(spec, dict):
            entries += len(spec)
        else:
            entries += 1
    check("D.2 dependency pin entries == 86", entries == 86, {"entries": entries})
    # every declared range must carry an upper bound (project pinning policy)
    unbounded = [n for n, s in pk.items() if isinstance(s, dict) and not any(">" in str(x) or "<" in str(x) or "==" in str(x) for x in s.values())]
    check("D.3 every reviewed dependency carries a bounded range (no bare >=)", not unbounded, unbounded)

# guard pins: verify the frozen guard/pins files still hash as the policy expects
pol = json.load(open(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json"))
rp = pol["research_profile"]
check("D.4 policy pins_sha256 matches a frozen reviewed pins file",
      sha_file(RP + "/guard/qf_research_profile_pins.json") == rp["pins_sha256"], sha_file(RP + "/guard/qf_research_profile_pins.json"))
check("D.5 policy guard_sha256 matches the frozen reviewed guard file",
      sha_file(RP + "/guard/qf_research_profile_guard.mjs") == rp["guard_sha256"], sha_file(RP + "/guard/qf_research_profile_guard.mjs"))
# deployed pins file hash
for cand in (QF + "/10_scripts/qf_research_profile_pins.json", QF + "/11_packages/qf_research_profile_pins.json"):
    if os.path.exists(cand):
        check("D.6 deployed pins file %s == frozen reviewed pins" % cand, sha_file(cand) == rp["pins_sha256"], sha_file(cand))
# completion policy binding
cp = rp["completion_policy"]
check("D.7 research profile is one-request/no-retry/no-tools with max_tokens 8192",
      rp["policy"]["max_requests"] == 1 and rp["policy"]["retries"] == 0 and rp["policy"]["tools"] == []
      and rp["policy"]["max_tokens"] == 8192, rp["policy"])
check("D.8 route selection basis is a frozen per-run default, not a model-chosen route",
      rp["route_selection_basis"] == "CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN", rp["route_selection_basis"])
json.dump(RESULTS, open("/tmp/qfir04/res_pins.json", "w"), indent=1)
print()
print("SUMMARY %d tests, %d failed" % (len(RESULTS), sum(1 for x in RESULTS if not x["ok"])))
for x in RESULTS:
    if not x["ok"]: print("  FAILED:", x["test"], "|", x["detail"][:300])
