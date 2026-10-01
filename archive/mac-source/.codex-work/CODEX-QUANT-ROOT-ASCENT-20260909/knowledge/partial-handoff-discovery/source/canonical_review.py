#!/usr/bin/env python3
"""Independent canonical review: recompute ALL hashes, verify delivery identity."""
import json, os, hashlib

OUT = "/tmp/canonical_review.log"
logs = []
now_iso = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()
logs.append(f"REVIEW_UTC={now_iso}")

def sha256_file(p):
    try:
        return hashlib.sha256(open(p,"rb").read()).hexdigest()
    except Exception as e:
        return f"ERR:{e}"

# 1. Recompute manifest hash (final candidate)
MANIFEST = "/opt/quant-fabric/04_reports/codex_uacless_system_workerhost_closure_v112350_20260817_manifest.json"
manifest_bytes = open(MANIFEST,"rb").read()
manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
logs.append(f"MANIFEST_SHA_RECOMPUTED={manifest_sha}")
logs.append(f"MANIFEST_SHA_EXPECTED_FINAL=7072ac241e08c8f37c09a175c2575a32f908f1a4ab2e4a149be367cde2963827")
logs.append(f"MANIFEST_SHA_EXPECTED_EARLY=b8dd0b4a5549da00ce4d7d8f85a77a7d63507b71b68f62bf23174d569b8a9a87")
logs.append(f"MATCH_FINAL={manifest_sha=='7072ac241e08c8f37c09a175c2575a32f908f1a4ab2e4a149be367cde2963827'}")
logs.append(f"MATCH_EARLY={manifest_sha=='b8dd0b4a5549da00ce4d7d8f85a77a7d63507b71b68f62bf23174d569b8a9a87'}")

# 2. Verify SHA256SUMS file entries against actual files
SUMS = "/opt/quant-fabric/04_reports/codex_uacless_system_workerhost_closure_v112350_20260817_SHA256SUMS.txt"
logs.append("\n=== SHA256SUMS VERIFY ===")
mismatches = 0
verified = 0
for line in open(SUMS):
    line = line.strip()
    if not line: continue
    parts = line.split("  ")
    if len(parts) != 2: continue
    expected, path = parts
    actual = sha256_file(path)
    if actual == expected:
        verified += 1
    else:
        mismatches += 1
        logs.append(f"MISMATCH={path}\n  expected={expected}\n  actual={actual}")
logs.append(f"VERIFIED={verified} MISMATCHES={mismatches}")

# 3. Verify manifest's files[] section matches SHA256SUMS
manifest_json = json.loads(manifest_bytes)
logs.append("\n=== MANIFEST files[] VERIFY ===")
mf_mismatch = 0
for f in manifest_json.get("files",[]):
    p = f.get("path"); e = f.get("sha256")
    a = sha256_file(p)
    if a != e:
        mf_mismatch += 1
        logs.append(f"MF_MISMATCH={p}")
logs.append(f"MANIFEST_FILES_MISMATCH={mf_mismatch}")

# 4. Delivery identity algorithm — try common derivations
logs.append("\n=== DELIVERY IDENTITY ===")
final_di = "0c998e9305196e68281879aefd2799a021d4aeb4a5f2df4fafd0af050fcc1089"
early_di = "226b766d7be59fdcdb5386619df7ced26918fb98bc2154d04ab16ed06461f3a2"
# Try sha256 of manifest content
logs.append(f"di=sha256(manifest)={manifest_sha}")
# Try sha256 of report json
report = "/opt/quant-fabric/04_reports/codex_uacless_system_workerhost_closure_v112350_20260817.json"
report_sha = sha256_file(report)
logs.append(f"di=sha256(report)={report_sha}")
# Try sha256 of manifest + report concat
concat = hashlib.sha256(open(MANIFEST,"rb").read() + open(report,"rb").read()).hexdigest()
logs.append(f"di=sha256(manifest+report)={concat}")
# Try sha256 of delivery_id string
logs.append(f"di=sha256(delivery_id_str)={hashlib.sha256(b'codex_uacless_system_workerhost_closure_v112350_20260817').hexdigest()}")

# 5. Check early candidate file existence (supersede state)
logs.append("\n=== EARLY CANDIDATE SUPERSEDE ===")
# Check if there's a backup/correction of early manifest
for candidate in [
    "/opt/quant-fabric/04_reports/codex_uacless_system_workerhost_closure_v112350_20260817_manifest.json.bak",
    "/opt/quant-fabric/04_reports/codex_uacless_system_workerhost_closure_v112350_20260817_manifest.json.early",
]:
    if os.path.exists(candidate):
        logs.append(f"EARLY_BACKUP_EXISTS={candidate} sha={sha256_file(candidate)}")
    else:
        logs.append(f"EARLY_BACKUP_ABSENT={candidate}")

# 6. Check canonical acceptance dir for unsigned pollution
logs.append("\n=== ACCEPTANCE DIR ===")
for d in ["/opt/quant-fabric/09_configs/canonical_acceptance",
          "/opt/quant-fabric/04_reports/canonical",
          "/opt/quant-fabric/09_configs/cloud-hub-api/canonical"]:
    if os.path.isdir(d):
        files = os.listdir(d)
        logs.append(f"DIR={d} files={files[:10]}")
    else:
        logs.append(f"DIR_ABSENT={d}")

with open(OUT,"w") as f:
    f.write("\n".join(logs))
print("DONE")
