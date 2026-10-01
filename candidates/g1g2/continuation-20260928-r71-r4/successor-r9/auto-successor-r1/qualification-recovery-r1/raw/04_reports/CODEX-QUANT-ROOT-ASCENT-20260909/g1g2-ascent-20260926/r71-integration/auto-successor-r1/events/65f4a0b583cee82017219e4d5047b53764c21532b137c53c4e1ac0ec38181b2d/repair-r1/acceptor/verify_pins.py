#!/usr/bin/env python3
"""Independent pin/binding verification for the frozen manifest. Read-only."""
import hashlib, json, os, sys

ROOT = "/opt/quant-fabric"
MAN = ("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/"
       "r71-integration/auto-successor-r1/events/"
       "65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d/"
       "repair-r1/qualification/manifest.json")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check(rel, want, label):
    p = rel if rel.startswith("/") else os.path.join(ROOT, rel)
    ok = os.path.isfile(p)
    got = sha(p) if ok else None
    status = "OK" if got == want else ("MISSING" if not ok else "MISMATCH")
    print(f"{status:8} {label:58} {rel}")
    if got != want:
        print(f"         want={want} got={got}")
    return status == "OK"


m = json.load(open(MAN))
fails = []

print("=== manifest self-hash ===")
fails.append(not check(MAN, "bd60e2689cd518e7bdede90df2ade91f261c387e259a99c1b9f73045a1cd99ee", "MANIFEST"))

print("\n=== engineering_reuse (accepted R9/A1) ===")
er = m["engineering_reuse"]
check(er["manifest"]["path"], er["manifest"]["sha256"], "eng manifest (reuse)")
check(er["signature"]["path"], er["signature"]["sha256"], "eng signature (reuse)")

print("\n=== 7 qualification_bindings ===")
qb = m["qualification_bindings"]
print("binding keys:", sorted(qb.keys()), "count=", len(qb))
for k in ("a1_qualification", "decision", "predecessor_policy", "proposal_interface", "receiving"):
    check(qb[k]["path"], qb[k]["sha256"], "binding." + k)

mat = qb["material"]
check(mat["projection_reference"]["path"], mat["projection_reference"]["sha256"], "material.projection_reference")
check(mat["specification_reference"]["path"], mat["specification_reference"]["sha256"], "material.specification_reference")
for i, r in enumerate(mat["qualification_references"]):
    check(r["path"], r["sha256"], f"material.qualification_references[{i}]")
for nm, r in mat["source_inputs"].items():
    check(r["path"], r["sha256"], "material.source_inputs." + nm)

print("\n=== source_pins (current) ===")
pins = qb["source_pins"]
pin_ok = 0
for fname, want in sorted(pins.items()):
    if check("10_scripts/" + fname, want, "pin " + fname):
        pin_ok += 1
print(f"pins ok {pin_ok}/{len(pins)}")
fails.append(pin_ok != len(pins))

print("\n=== resource.json refs ===")
res = json.load(open(os.path.join(ROOT, "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/"
    "g1g2-ascent-20260926/r71-integration/auto-successor-r1/events/"
    "65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d/repair-r1/intake/native/resource.json")))
check(res["owner_source"]["path"], res["owner_source"]["sha256"], "resource.owner_source")
for i, r in enumerate(res["source_references"]):
    check(r["path"], r["sha256"], f"resource.source_references[{i}]")

print("\n=== manifest.files[] (subset relevant) ===")
byrel = {}
for f in m["files"]:
    rel = f["path"].replace(ROOT + "/", "")
    wasok = check(rel, f["sha256"], "files")
    if not wasok:
        fails.append(True)

print("\nTOTAL FAILURES:", sum(1 for x in fails if x))
