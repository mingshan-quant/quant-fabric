"""Hash local review evidence and the precise read-only inputs used."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = HERE.parent


def identity(path, base):
    raw = path.read_bytes()
    return {"path": str(path.relative_to(base)), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest()}


if __name__ == "__main__":
    inputs = sorted((C / "supply-frozen-r2").glob("*.py"))
    inputs += [C / "supply-frozen-r2/manifest.json"]
    inputs += sorted((C / "supply-tests").glob("*.py"))
    inputs += [C / p for p in (
        "supply-materializer/fixture_inputs.py", "source/10_scripts/deterministic_hypothesis_dsl.py",
        "worker128-diagnostic/deepseek_harness_canary.py", "supply-inputs/template.json",
        "supply-inputs/policy.json", "repair_allocation128.py", "test_repair_allocation128.py",
        "activate_repaired_supply128.py")]
    payload = {"schema": "bounded_supply_code_challenge_v1", "critical": 0, "high": 2,
               "production_actions": False, "formal_acceptance": False,
               "inputs": [identity(p, C) for p in inputs],
               "files": [identity(p, HERE) for p in sorted(HERE.rglob("*")) if p.is_file()
                         and p.name != "MANIFEST.json" and "__pycache__" not in p.parts]}
    raw = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode()
    target = HERE / "MANIFEST.json"
    if target.exists():
        if target.read_bytes() != raw:
            raise ValueError("review_manifest_already_frozen_different")
    else:
        with target.open("xb") as stream:
            stream.write(raw)
    print(json.dumps({"manifest": str(target), "sha256": hashlib.sha256(raw).hexdigest(),
                      "evidence_files": len(payload["files"]), "input_files": len(payload["inputs"])}))
