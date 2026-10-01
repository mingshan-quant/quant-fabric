#!/usr/bin/env python3
"""Successor adapter: pinned native scheduling policy; frozen v1 is unchanged."""
import argparse
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE_PATH = Path(__file__).resolve().parent.parent / "enable_v7.py"
BASE_SHA = "13699807b120713695fe8c7979b46cb021c44a70e22778c3aa0c870071353c84"
import hashlib
if hashlib.sha256(BASE_PATH.read_bytes()).hexdigest() != BASE_SHA:
    raise ValueError("frozen_activation_v1_CAS")
spec = importlib.util.spec_from_file_location("activation_frozen_v1", BASE_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
POLICY = "10_scripts/task_lifecycle_closure_audit.py"
original_recount = base.recount


def __getattr__(name):
    return getattr(base, name)


def policy(root, expected):
    base.read(BASE_PATH, BASE_SHA)
    raw = base.read(root / POLICY, expected)
    values = {}
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"TERMINAL", "ACTIVE"}:
                    base.require(target.id not in values, "ambiguous_native_policy")
                    values[target.id] = ast.literal_eval(node.value)
    base.require(set(values) == {"TERMINAL", "ACTIVE"}, "native_policy_missing")
    for statuses in values.values():
        base.require(type(statuses) is set and statuses and all(type(s) is str and s == s.lower() for s in statuses), "native_policy_invalid")
    base.require(not values["TERMINAL"] & values["ACTIVE"], "native_policy_conflict")
    return values


def canonical_rows(root):
    """One SQLite snapshot, narrow task metadata plus lease expiry; no outcomes."""
    db = root / "14_ledgers/v8_canonical_core.sqlite3"
    connection = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)
    deadline = time.monotonic() + 8
    connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
    try:
        columns = ("task_id", "task_type", "status", "claim_id", "params.research_program_id",
                   "params.research_semantic_sha256", "params.strategy_file_sha256",
                   "params.parameter_set.mode", "lease_expires_at")
        query = "SELECT commit_seq," + ",".join("json_extract(payload_json,'$." + key + "')" for key in columns)
        query += " FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal LIMIT 20001"
        rows = connection.execute(query, (str(root / "14_ledgers/tasks.jsonl"),)).fetchall()
        base.require(len(rows) <= 20000, "canonical_task_history_bound")
        keys = ("seq", "id", "type", "status", "claim", "program", "semantic", "strategy_sha", "mode", "lease_expires_at")
        return [dict(zip(keys, row)) for row in rows]
    finally:
        connection.close()


def recount(rows, semantic, classify, native, observed_at):
    latest = {row["id"]: row for row in rows}
    economic = {row["id"] for row in rows if classify(row.get("type"), {}) == "RESEARCH_EXECUTION"}
    expired = []
    for tid in sorted(economic):
        row = latest[tid]
        status = str(row.get("status") or "").lower()
        if status == "stale_claim" and status in native["TERMINAL"]:
            try:
                expiry = datetime.fromisoformat(str(row.get("lease_expires_at")).replace("Z", "+00:00"))
                valid = expiry.tzinfo is not None and expiry <= observed_at
            except (ValueError, TypeError):
                valid = False
            base.require(valid, "stale_claim_expiry_unproven:" + tid)
            expired.append({"task_id": tid, "commit_seq": row["seq"], "status": status,
                            "lease_expires_at": row["lease_expires_at"],
                            "classification": "TERMINAL_CURRENT_NOT_ECONOMIC_VERDICT"})
    # Native current-state policy only. Unknown names still fail in the v1 guard.
    with patch.object(base, "TERMINAL", native["TERMINAL"]):
        result = original_recount(rows, semantic, classify)
    result.update(expired_claims=expired, retry_authorized=False,
                  scheduling_terminality_is_economic_rejection=False)
    return result


@contextmanager
def integration(root, expected):
    native = policy(root, expected)
    def fresh_rows(selected_root):
        base.require(selected_root == root, "lifecycle_root_mismatch")
        policy(root, expected)
        return canonical_rows(root)
    def fresh_recount(rows, semantic, classify):
        base.require(policy(root, expected) == native, "native_policy_changed")
        result = recount(rows, semantic, classify, native, datetime.now(timezone.utc))
        result["lifecycle_policy"] = {"path": POLICY, "sha256": expected,
                                      "terminal": sorted(native["TERMINAL"]), "active": sorted(native["ACTIVE"])}
        return result
    with patch.object(base, "canonical_rows", fresh_rows), patch.object(base, "recount", fresh_recount):
        yield


def run(root, old_registry_sha, new_sha, api, report_dir, lock_path, enable=False):
    with integration(root, api.lifecycle_policy_sha256):
        return base.run(root, old_registry_sha, new_sha, api, report_dir, lock_path, enable)


def restore(root, receipt_path, api, lock_path, expected_before_sha=None):
    with integration(root, api.lifecycle_policy_sha256):
        return base.restore(root, receipt_path, api, lock_path, expected_before_sha)


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--lifecycle-policy-sha256", required=True)
    options, remainder = parser.parse_known_args()
    # The frozen CLI independently enforces the exact Hub root and report scope.
    with integration(Path("/opt/quant-fabric"), options.lifecycle_policy_sha256), patch.object(sys, "argv", [sys.argv[0]] + remainder):
        base.main()


if __name__ == "__main__":
    main()
