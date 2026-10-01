#!/usr/bin/env python3
"""Guard that verifies reader-facing ranking outputs passed ranking_post_gate.

Hub-only. It may run ranking_post_gate when a ranking copy is missing the current
post_gate_version. It does not touch live trading, authorization scope, or
worker hosts.
"""
import ast
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
PYTHON = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
POST_GATE = ROOT / "10_scripts" / "ranking_post_gate.py"
RANKING_PATHS = [
    LEDGERS / "strategy_pool_ranking.json",
    LEDGERS / "pools" / "strategy_pool_ranking.json",
    ROOT / "pools" / "strategy_pool_ranking.json",
]
FALLBACK_REQUIRED_VERSION = "unified_v2_20260621"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"_read_error": repr(exc)}


def sha(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return ""


def required_version():
    """Read the producer's version so the guard cannot lag a newer gate."""
    try:
        tree = ast.parse(POST_GATE.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            targets = (
                node.targets if isinstance(node, ast.Assign) else [node.target]
            )
            if any(
                isinstance(target, ast.Name)
                and target.id == "POST_GATE_VERSION"
                for target in targets
            ):
                value = ast.literal_eval(node.value)
                if isinstance(value, str) and value:
                    return value
    except Exception:
        pass
    return FALLBACK_REQUIRED_VERSION


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def run_post_gate():
    env = os.environ.copy()
    env["QF_RANKING_PATH"] = str(LEDGERS / "strategy_pool_ranking.json")
    env["QF_MIRROR_RANKING_PATH"] = str(LEDGERS / "pools" / "strategy_pool_ranking.json")
    env["QF_PUBLIC_RANKING_PATH"] = str(ROOT / "pools" / "strategy_pool_ranking.json")
    result = subprocess.run(
        [PYTHON, str(POST_GATE)],
        env=env,
        universal_newlines=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
    )
    return {
        "returncode": result.returncode,
        "stdout_tail": (result.stdout or "")[-2000:],
        "stderr_tail": (result.stderr or "")[-2000:],
    }


def main():
    expected_version = required_version()
    before = []
    needs_gate = False
    for path in RANKING_PATHS:
        doc = read_json(path)
        version = doc.get("post_gate_version") if isinstance(doc, dict) else None
        entry = {
            "path": str(path),
            "exists": path.exists(),
            "sha256_before": sha(path),
            "post_gate_version": version,
            "needs_gate": version != expected_version,
            "read_error": doc.get("_read_error") if isinstance(doc, dict) else None,
        }
        before.append(entry)
        if entry["needs_gate"]:
            needs_gate = True

    post_gate = None
    if needs_gate:
        post_gate = run_post_gate()

    after = []
    for path in RANKING_PATHS:
        doc = read_json(path)
        version = doc.get("post_gate_version") if isinstance(doc, dict) else None
        after.append({
            "path": str(path),
            "exists": path.exists(),
            "sha256_after": sha(path),
            "post_gate_version": version,
            "ok": version == expected_version,
        })

    report = {
        "event": "ranking_post_gate_guard",
        "timestamp": now_iso(),
        "required_version": expected_version,
        "needs_gate": needs_gate,
        "post_gate": post_gate,
        "before": before,
        "after": after,
        "ok": all(x.get("ok") for x in after if x.get("exists")),
        "live_forbidden": True,
        "authorization_scope_unchanged": True,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS / "ranking_post_gate_guard_latest.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    evidence_path = INBOX / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_cloud-hub-01_ranking_post_gate_guard.json")
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report_path"] = str(report_path)
    report["evidence_path"] = str(evidence_path)
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {**report, "ledger_event": "ranking_post_gate_guard"})
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
