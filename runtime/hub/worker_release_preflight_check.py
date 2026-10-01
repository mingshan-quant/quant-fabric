#!/usr/bin/env python3
"""Worker release preflight check.

Lesson-feedback from the V1.1.23.119 packaging defect (2026-09-16): a package
whose manifest version and code VERSION constant disagreed deployed without
provable identity, so the worker restarted onto it and activation never
completed.  This checker verifies, BEFORE publishing/dispatching a release:

  A) zip <-> manifest integrity: files[] hashes, source_hash, package_hash==zip sha
  B) three-way version consistency: manifest.worker_version == code VERSION
     constant == --target-version (normalized, V-stripped); (== release-manifest
     identity proof precondition `manifest_version == normalize(VERSION)`)
  C) optional: recomputed manifest_identity_hash equals an expected value

Exit codes: 0 PASS; 2 FAIL (precise reasons in JSON); 3 usage/read error.
"""
import argparse, hashlib, json, re, sys, zipfile
from pathlib import Path

def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def norm(v): return str(v or "").strip().lstrip("Vv")

def check(zip_path: Path, manifest_path: Path, expect_identity: str, target_version: str):
    out = {"zip": str(zip_path), "manifest": str(manifest_path), "failures": [], "checks": {}}
    z = zipfile.ZipFile(zip_path)
    names = z.namelist()
    mf = json.loads(manifest_path.read_text(encoding="utf-8"))
    out["checks"]["zip_entries"] = len(names)
    zsha = sha_bytes(zip_path.read_bytes())
    out["checks"]["zip_sha256"] = zsha
    out["checks"]["manifest_identity_hash"] = hashlib.sha256(
        json.dumps(mf, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    # A) integrity
    bad = [f["path"] for f in (mf.get("files") or [])
           if isinstance(f, dict) and sha_bytes(z.read(f["path"])) != str(f.get("sha256", "")).lower()]
    if bad: out["failures"].append({"id": "files_hash_mismatch", "paths": bad[:5]})
    client_name = "local_worker_client.py"
    if client_name not in names:
        out["failures"].append({"id": "missing_client", "detail": client_name})
        return out
    client = z.read(client_name).decode("utf-8", "replace")
    client_sha = sha_bytes(client.encode("utf-8"))
    out["checks"]["client_sha256"] = client_sha
    if str(mf.get("source_hash", "")).lower() not in ("", client_sha):
        out["failures"].append({"id": "source_hash_mismatch", "expected": mf.get("source_hash"), "actual": client_sha})
    if str(mf.get("package_hash", "")).lower() != zsha:
        out["failures"].append({"id": "package_hash_mismatch", "manifest": mf.get("package_hash"), "zip": zsha})
    # B) three-way version consistency
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', client, re.M)
    code_version = norm(m.group(1)) if m else ""
    out["checks"]["code_version"] = code_version
    out["checks"]["manifest_version"] = mf.get("worker_version")
    if not code_version:
        out["failures"].append({"id": "code_version_not_found"})
    if code_version != norm(mf.get("worker_version")):
        out["failures"].append({"id": "manifest_code_version_mismatch",
                                "manifest": mf.get("worker_version"), "code": code_version,
                                "note": "runtime identity proof requires manifest_version == normalize(VERSION)"})
    if target_version and norm(target_version) != code_version:
        out["failures"].append({"id": "target_version_mismatch", "target": target_version, "code": code_version})
    # C) optional identity pin
    if expect_identity and out["checks"]["manifest_identity_hash"].lower() != str(expect_identity).lower():
        out["failures"].append({"id": "manifest_identity_hash_mismatch",
                                "expected": expect_identity, "actual": out["checks"]["manifest_identity_hash"]})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True, dest="zip_path")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--target-version", default="")
    ap.add_argument("--expect-identity", default="")
    a = ap.parse_args()
    try:
        out = check(Path(a.zip_path), Path(a.manifest), a.expect_identity, a.target_version)
    except Exception as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False)); return 3
    out["status"] = "PASS" if not out["failures"] else "FAIL"
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["status"] == "PASS" else 2

if __name__ == "__main__":
    raise SystemExit(main())
