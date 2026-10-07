"""Verify the small checked-in evidence set without importing production code."""
import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[3]
    manifest = root / "evidence/freqtrade-onsite-closeout-20261008/source-manifest.json"
    value = json.loads(manifest.read_bytes())
    assert value["schema"] == "qf_ft_onsite_closeout_custody_v1"
    for row in value["files"]:
        path = root / row["path"]
        assert path.resolve().is_relative_to(root) and path.is_file() and not path.is_symlink()
        raw = path.read_bytes()
        assert len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"], row["path"]
    for name, field in (("runtime/api/main.py", "api_source_sha256"),
                        ("runtime/worker/local_worker_client.py", "worker_source_sha256")):
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == value[field], name
    print(json.dumps({"status": "CUSTODY_MATCH_NOT_FORMAL_ACCEPTANCE", "files": len(value["files"]),
                      "new_economic_results": value["new_economic_results"]}))


if __name__ == "__main__":
    main()
