"""Check the frozen 148 source/evidence identity; never run Worker or an engine."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[4])
    args = parser.parse_args()
    root = args.repo.resolve()
    evidence = root / "evidence/freqtrade-worker148-closeout-20261008"
    count = 0
    for name in ("SOURCE_INDEX.json", "ADDENDUM_INDEX.json"):
        value = json.loads((evidence / name).read_bytes())
        if name == "SOURCE_INDEX.json":
            for path, expected in value["source_pins"].items():
                raw = (root / path).read_bytes()
                assert hashlib.sha256(raw).hexdigest() == expected, path
                count += 1
        for row in value["files"]:
            path = root / row["path"]
            assert path.is_file() and not path.is_symlink() and root in path.resolve().parents
            assert path.stat().st_size <= 524288
            raw = path.read_bytes()
            assert len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"], row["path"]
            count += 1
    terminal = json.loads((evidence / "originals/core-maintenance-004-terminal-safe.json").read_bytes())
    details = terminal["details"]
    assert terminal["status"] == "success" and terminal["producer_attestation_status"] == "VERIFIED"
    assert terminal["_v8_commit_seq"] == 6304
    assert details["comparison_compatible"] and details["tree_exit_confirmed"] and details["original_transfer_confirmed"]
    for key, expected, size in (
        ("archive_upload", "3a48bcbebd517c421d2bb607ac75642b6e247b53886625554e0646f15db410a9", 5861812),
        ("evidence_upload", "35bc7854cb3d57636da002d9a9b0925c9fbbe936dfafaf52d34e7a2e0e631ba7", 7033),
    ):
        ack = details[key]
        assert ack["status"] == "stored" and ack["content_sha256"] == expected and ack["size_bytes"] == size
    assert details["runtime_qualified"] is False and details["economic_evidence"] is False
    assert details["financial_gate_passed"] is False
    print(json.dumps({"verified_source_and_evidence_files": count, "canonical_commit_seq": 6304,
                      "formal_runtime_approval": False, "new_economic_evidence": 0}))


if __name__ == "__main__":
    main()
