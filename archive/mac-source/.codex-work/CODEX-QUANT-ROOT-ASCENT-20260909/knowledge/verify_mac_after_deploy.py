#!/usr/bin/env python3
"""Real foreground SSH success/no-op/fault/recovery verification. No Hub writes.

Requires main's designated surface to exist. The fault is an actual local SSH
process with ProxyCommand=/usr/bin/false, not a simulated server-side outage.
"""
import json
from pathlib import Path
import subprocess

import mac_handoff_pull as pull
from publication_contract import ContractError, digest, write_json


def local_ssh_fault(_last_sha):
    result = subprocess.run(["/usr/bin/ssh", "-F", "/dev/null", "-i", pull.KEY,
                             "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                             "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=2",
                             "-o", "ProxyCommand=/usr/bin/false", "root@47.239.19.85", "true"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
    if result.returncode != 255:
        raise ContractError("CONTROLLED_SSH_FAULT_NOT_ESTABLISHED")
    raise ContractError("SSH_UNAVAILABLE")


def main():
    before = digest(pull.ENTRY.read_bytes())
    first = pull.pull_once()
    report = {"first_pull": first, "status": "WAITING_FOR_MAIN_OR_ACCESS", "live_suite_complete": False,
              "agent_auth_is_separate": True, "remote_writes": 0}
    if first.get("status") in {"UPDATED", "UNCHANGED"}:
        good = pull.ENTRY.read_bytes()
        stamp = pull.ENTRY.stat().st_mtime_ns
        repeated = pull.pull_once()
        failed = pull.pull_once(transport=local_ssh_fault, sleep=lambda _: None)
        preserved = pull.ENTRY.read_bytes() == good
        recovered = pull.pull_once()
        unchanged_mtime = pull.ENTRY.stat().st_mtime_ns == stamp
        passed = (repeated.get("status") == "UNCHANGED" and repeated.get("transferred_bytes") == 0
                  and failed.get("status") == "SSH_UNAVAILABLE" and failed.get("attempts") == 2
                  and preserved and recovered.get("status") == "UNCHANGED" and unchanged_mtime)
        report.update(repeated_pull=repeated, controlled_local_ssh_failure=failed, last_good_preserved=preserved,
                      recovery_pull=recovered, unchanged_note_mtime=unchanged_mtime,
                      status="PASS" if passed else "FAIL", live_suite_complete=passed,
                      fault_type="actual SSH subprocess locally disabled by explicit ProxyCommand=false")
    else:
        report["initial_wip_preserved"] = digest(pull.ENTRY.read_bytes()) == before
    write_json(pull.STATE_DIR / "mac-live-verification.json", report)
    print(json.dumps(report, indent=2))
    return 0 if report["live_suite_complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
