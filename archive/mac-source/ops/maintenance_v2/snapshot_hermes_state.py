#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Create a verified online SQLite pre-image before Hermes storage compaction."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{args.source}?mode=ro", uri=True)
    destination = sqlite3.connect(args.destination)
    try:
        source.backup(destination, pages=256, sleep=0.01)
        integrity = destination.execute("PRAGMA quick_check").fetchone()[0]
        sessions = destination.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        messages = destination.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        page_count = destination.execute("PRAGMA page_count").fetchone()[0]
        page_size = destination.execute("PRAGMA page_size").fetchone()[0]
    finally:
        destination.close()
        source.close()
    result = {
        "source": str(args.source),
        "destination": str(args.destination),
        "destination_sha256": sha256(args.destination),
        "destination_bytes": args.destination.stat().st_size,
        "quick_check": integrity,
        "sessions": sessions,
        "messages": messages,
        "page_count": page_count,
        "page_size": page_size,
    }
    print(json.dumps(result, sort_keys=True))
    return 0 if integrity == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
