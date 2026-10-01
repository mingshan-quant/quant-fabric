#!/usr/bin/env python3
"""Archive old healthy QQ no-op evidence after full hash verification."""

import hashlib
import json
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path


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
            candidates.append(
                {
                    "path": str(path),
                    "arcname": path.name,
                    "size": path.stat().st_size,
                    "sha256": digest(path),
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

    with tarfile.open(str(archive), "w:gz") as bundle:
        for item in candidates:
            bundle.add(item["path"], arcname=item["arcname"], recursive=False)

    observed = {}
    with tarfile.open(str(archive), "r:gz") as bundle:
        for member in bundle.getmembers():
            handle = bundle.extractfile(member)
            if handle is None:
                raise RuntimeError("missing archived payload: " + member.name)
            observed[member.name] = hashlib.sha256(handle.read()).hexdigest()
    expected = {item["arcname"]: item["sha256"] for item in candidates}
    if observed != expected:
        archive.unlink()
        raise RuntimeError("archive verification failed")

    for item in candidates:
        Path(item["path"]).unlink()

    manifest = {
        "event": "cold_archive_redundant_qq_health_success",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_glob": str(INBOX / "*qq_soul_healthcheck_*.json"),
        "selection": "healthy noop older than 24h",
        "archive": str(archive),
        "archive_sha256": digest(archive),
        "archived_count": len(candidates),
        "released_source_bytes": sum(item["size"] for item in candidates),
        "archive_bytes": archive.stat().st_size,
        "protected_count": len(protected),
        "entries": candidates,
        "restore": "tar -xzf %s -C %s" % (archive, INBOX),
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
