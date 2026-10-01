"""Hash only owned delivery/evidence files after successful final verification."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
NEW = BASE / "worker-v109"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    final = json.loads((HERE / "review-verification.json").read_bytes())
    packaged = json.loads((HERE / "package-verification.json").read_bytes())
    assert final["passed"] and final["total_tests"] == 149
    assert packaged["passed"] and packaged["tests"] == 5
    assert final["python"].startswith("3.11.") and packaged["python"].startswith("3.11.")
    pins = json.loads((HERE / "BASE_PINS.json").read_bytes())
    for name, expected in pins.items():
        assert sha(BASE / name) == expected, name
    output = HERE / "FILE_SHA256.json"
    files = {str(path.relative_to(BASE)): sha(path) for root in (NEW, HERE)
             for path in sorted(root.rglob("*")) if path.is_file() and path != output}
    receipt = json.loads((NEW / "CAS_RECEIPT.json").read_bytes())
    assert receipt["source_sha256"] == final["sources"]["local_worker_client.py"]
    result = dict(status="LOCAL_FROZEN_VERIFIED_NOT_PUBLISHED", files=files,
                  tests=149, package_checks=5, source_sha256=receipt["source_sha256"],
                  original108_unchanged=True, windows_target_tested=False, independent_acceptance=False)
    output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"inventory_files": len(files), "inventory_sha256": sha(output),
                      "tests":149, "package_checks":5, "original108_unchanged":True}, sort_keys=True))


if __name__ == "__main__":
    main()
