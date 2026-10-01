"""Executed over SSH on stdin. Reads one fixed surface; never writes on Hub."""
import json
import os
from pathlib import Path
import socket
import sys
import urllib.request

from publication_contract import bounded_read, digest, validate_document, ContractError

TARGET = Path("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/latest_handoff.md")
EXPECTED = {"hostname": "cloud-hub-01", "uid": 0, "instance-id": "i-j6c5p1lit9c8w4oq4wlr",
            "region-id": "cn-hongkong", "eipv4": "47.239.19.85"}


def identity():
    actual = {"hostname": socket.gethostname(), "uid": os.getuid()}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for key in ("instance-id", "region-id", "eipv4"):
        with opener.open("http://100.100.100.200/latest/meta-data/" + key, timeout=2) as response:
            actual[key] = response.read(256).decode().strip()
    if actual != EXPECTED:
        raise ContractError("HOST_IDENTITY_CONFLICT")


def read_surface(path, last_sha):
    if not path.exists():
        return {"status": "MISSING", "content_transferred": False}
    content = bounded_read(path)
    meta = validate_document(content)
    sha = digest(content)
    result = {"status": "UNCHANGED" if sha == last_sha else "CONTENT",
              "sha256": sha, "revision": meta["revision"], "size": len(content),
              "content_transferred": sha != last_sha}
    if sha != last_sha:
        result["content"] = content.decode("utf-8")
    return result


def main():
    try:
        identity()
        last_sha = sys.argv[1] if len(sys.argv) >= 2 else ""
        if last_sha and (len(last_sha) != 64 or any(c not in "0123456789abcdef" for c in last_sha)):
            raise ContractError("BAD_CHECKPOINT_HASH")
        result = read_surface(TARGET, last_sha)
        result["host_identity_verified"] = True
        if len(sys.argv) == 3:
            from offline_reconcile import remote_snapshot
            result['reconciliation'] = remote_snapshot(Path('/opt/quant-fabric'), sys.argv[2] or None)
    except ContractError as exc:
        result = {"status": str(exc), "content_transferred": False}
    except Exception:
        result = {"status": "REMOTE_READ_FAILED", "content_transferred": False}
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
