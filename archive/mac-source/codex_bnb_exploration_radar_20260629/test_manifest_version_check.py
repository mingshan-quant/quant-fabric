#!/usr/bin/env python3
import json
import tempfile
from pathlib import Path

import manifest_version_check as check


def run_case(root, version, worker_hash):
    manifest = root / "manifest.json"
    nodes = root / "nodes.json"
    tasks_14 = root / "tasks14.jsonl"
    tasks_02 = root / "tasks02.jsonl"
    manifest.write_text(
        json.dumps(
            {
                "worker_version": "V1.1.23.25",
                "package_hash": "zip-hash",
                "source_hash": "source-hash",
            }
        ),
        encoding="utf-8",
    )
    nodes.write_text(
        json.dumps(
            {
                "workers": {
                    node: {
                        "worker_version": version,
                        "package_hash": worker_hash,
                        "current_task": "",
                    }
                    for node in check.TARGET_NODES
                }
            }
        ),
        encoding="utf-8",
    )
    tasks_14.write_text("", encoding="utf-8")
    tasks_02.write_text("", encoding="utf-8")
    check.MANIFEST = str(manifest)
    check.NODE_STATE = str(nodes)
    check.TASKS_14 = str(tasks_14)
    check.TASKS_02 = str(tasks_02)
    check.main()
    return tasks_14.read_text(encoding="utf-8")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        assert run_case(root, "1.1.23.25", "source-hash") == ""
        dispatched = run_case(root, "1.1.23.24", "old-source")
        assert dispatched.count('"event": "task_created"') == 2
    print("manifest_version_check: PASS")


if __name__ == "__main__":
    main()
