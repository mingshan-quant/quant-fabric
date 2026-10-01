"""Seal this bounded review and compare shared source snapshots without mutation."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    targets = [HERE / "source_cas.json", HERE / "FILES_SHA256.json"]
    if any(path.exists() for path in targets):
        raise SystemExit("already_sealed_do_not_rewrite")
    inventory = json.loads((HERE / "source_inventory.json").read_text())
    tests = json.loads((HERE / "test_results.json").read_text())
    assert tests["status"] == "PASS"
    records = {}
    for reference, expected in inventory["local_sources"].items():
        actual = sha(MISSION / reference)
        records[reference] = {"reviewed_sha256": expected, "current_sha256": actual,
            "unchanged": actual == expected}
    cas = {"observed_at": datetime.now(timezone.utc).isoformat(), "sources": records,
        "status": "PASS" if all(v["unchanged"] for v in records.values()) else "SOURCE_MOVED_REVIEW_PINNED_ONLY",
        "shared_writes": False, "hub_writes": False, "outcomes_read": False}
    with targets[0].open("x") as stream:
        json.dump(cas, stream, indent=2, sort_keys=True)
        stream.write("\n")
    entries = []
    for path in sorted(HERE.rglob("*")):
        assert not path.is_symlink()
        if path.is_file() and path.name != "FILES_SHA256.json":
            assert path.stat().st_size < 262144
            entries.append({"path": str(path.relative_to(HERE)), "bytes": path.stat().st_size,
                "sha256": sha(path)})
    with targets[1].open("x") as stream:
        json.dump({"schema": "bounded_builder_review_files_v1", "files": entries,
                   "count": len(entries), "bytes": sum(v["bytes"] for v in entries)}, stream,
                  indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps({"status": cas["status"], "tests": tests["tests_run"],
        "files_in_seal_excluding_self": len(entries), "seal_sha256": sha(targets[1])}))


if __name__ == "__main__":
    main()
