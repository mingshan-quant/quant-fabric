#!/usr/bin/env python3
"""Bounded, read-only physical dependency verification for an exact R2 delivery."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone


def digest(path):
    if not path.is_file():
        return {"exists": False}
    if path.stat().st_size > 2097152:
        return {"exists": True, "error": "read_bound", "bytes": path.stat().st_size}
    raw = path.read_bytes()
    return {"exists": True, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "physical": str(path.resolve()) == str(path)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--definition", required=True)
    parser.add_argument("--root", default="/opt/quant-fabric")
    args = parser.parse_args()
    root = Path(args.root)
    raw = Path(args.definition).read_bytes()
    definition = json.loads(raw)
    code = definition["existing_shared_dependencies"]["code"]
    rows = []
    for name, expected in code.items():
        pin = expected if isinstance(expected, str) else expected["sha256"]
        row = {"path": name, "expected_sha256": pin, **digest(root / name)}
        row["matches"] = row.get("sha256") == pin and row.get("physical") is True
        rows.append(row)
    config_path = root / "09_configs/research_settlement_receiver.json"
    config = json.loads(config_path.read_bytes())
    cfg = json.loads((root / "09_configs/github-delivery/receiver.json").read_bytes())
    allowed = ("schema", "enabled", "state_dir", "reports_dir", "control_branch", "request_path",
               "allowed_branch", "allowed_branch_prefix", "minimum_poll_seconds", "production_execution")
    units = subprocess.run(["systemctl", "list-units", "--all", "--plain", "--no-legend",
                            "qf-native-*"], capture_output=True, text=True, check=True).stdout
    active = [line.split()[:4] for line in units.splitlines()
              if len(line.split()) >= 4 and line.split()[2] in ("active", "activating")]
    result = {
        "schema": "quant-fabric/source24-r2-physical-preflight/1",
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "host": subprocess.check_output(["hostname"], text=True).strip(),
        "definition_sha256": hashlib.sha256(raw).hexdigest(),
        "source_commit": definition["commit"], "source_tree": definition["tree"],
        "file_count": definition["file_count"], "total_bytes": definition["total_bytes"],
        "existing_code_dependencies": rows,
        "all_eight_dependencies_match": len(rows) == 8 and all(row["matches"] for row in rows),
        "receiver": {"identity": digest(config_path), "enabled": config.get("enabled"),
                     "policy_id": config.get("policy_id"), "task_id": config.get("task_id")},
        "root": digest(root / "00_root_seed/current_root_package.json"),
        "registry": digest(root / "09_configs/research_programs_v1.json"),
        "github_receiver": {key: cfg.get(key) for key in allowed},
        "active_native_reviews": active,
        "df_bytes": subprocess.check_output(["df", "-B1", str(root)], text=True),
        "production_writes": False, "candidate_executed": False,
        "independent_acceptance": "NOT_IMPLIED",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
