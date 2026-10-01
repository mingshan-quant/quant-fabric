#!/usr/bin/env python3
"""Archive old healthy QQ no-op evidence after full hash verification."""

import hashlib
import json
import os
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path

from pre_mutation_consumer_proof import (  # noqa: E402
    mutation_lock,
    prove_before_mutate,
    revalidate_before_mutate,
)


ROOT = Path("/opt/quant-fabric")
INBOX = ROOT / "03_evidence/inbox"
ARCHIVE_DIR = ROOT / "08_backups/cold_archive"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def main():
    cutoff = time.time() - 86400
    candidates = []
    protected = []
    with mutation_lock(ROOT) as lock_path:
        for path in sorted(INBOX.glob("*qq_soul_healthcheck_*.json")):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                protected.append({"path": str(path), "reason": "invalid_json"})
                continue
            healthy_noop = (
                row.get("service_active") is True
                and row.get("qqbot_state") == "connected"
                and not row.get("reason")
                and row.get("action") == "noop"
            )
            if healthy_noop and path.stat().st_mtime < cutoff:
                proof = prove_before_mutate(
                    path,
                    operation="cold_archive",
                    root=ROOT,
                    classification="DUPLICATE_REGENERABLE",
                    declared_role="archive_redundant_qq_health",
                )
                if not proof["safe"]:
                    protected.append({
                        "path": str(path),
                        "reason": proof["status"],
                        "proof_id": proof["proof_id"],
                        "proof_reasons": proof["reasons"],
                    })
                    continue
                candidates.append(
                    {
                        "path": str(path),
                        "arcname": path.name,
                        "size": path.stat().st_size,
                        "sha256": digest(path),
                        "consumer_proof": proof,
                    }
                )
            else:
                protected.append({"path": str(path), "reason": "recent_or_non_noop"})

        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        archive = ARCHIVE_DIR / ("qq_soul_health_success_" + STAMP + ".tar.gz")
        manifest_path = ARCHIVE_DIR / (
            "qq_soul_health_success_" + STAMP + ".manifest.json"
        )
        if archive.exists() or manifest_path.exists():
            raise RuntimeError("archive target already exists")

        temporary = archive.with_name("." + archive.name + ".tmp")
        try:
            with tarfile.open(str(temporary), "w:gz") as bundle:
                for item in candidates:
                    bundle.add(item["path"], arcname=item["arcname"], recursive=False)

            observed = {}
            with tarfile.open(str(temporary), "r:gz") as bundle:
                for member in bundle.getmembers():
                    handle = bundle.extractfile(member)
                    if handle is None:
                        raise RuntimeError("missing archived payload: " + member.name)
                    observed[member.name] = hashlib.sha256(handle.read()).hexdigest()
            expected = {item["arcname"]: item["sha256"] for item in candidates}
            if observed != expected:
                raise RuntimeError("archive verification failed")
            os.replace(str(temporary), str(archive))
        finally:
            if temporary.exists():
                temporary.unlink()

        for item in candidates:
            revalidation = revalidate_before_mutate(item["consumer_proof"], root=ROOT)
            item["revalidation"] = revalidation
            if not revalidation["safe"]:
                raise RuntimeError("consumer proof changed before archive source removal: " + item["path"])
            Path(item["path"]).unlink()

        entries = []
        for item in candidates:
            entries.append({
                key: value
                for key, value in item.items()
                if key != "consumer_proof"
            })
        manifest = {
            "event": "cold_archive_redundant_qq_health_success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source_glob": str(INBOX / "*qq_soul_healthcheck_*.json"),
            "selection": "healthy noop older than 24h",
            "mutation_lock": lock_path,
            "archive": str(archive),
            "archive_sha256": digest(archive),
            "archived_count": len(candidates),
            "released_source_bytes": sum(item["size"] for item in candidates),
            "archive_bytes": archive.stat().st_size,
            "protected_count": len(protected),
            "entries": entries,
            "protected": protected,
            "restore": "tar -xzf %s -C %s" % (archive, INBOX),
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
