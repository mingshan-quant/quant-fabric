#!/usr/bin/env python3
"""Audit shell/cron scripts for silent stderr / false-success risk."""
import json
import hashlib
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
AUDIT = LEDGERS / "cron_stderr_audit.jsonl"

SCAN_ROOTS = [
    ROOT / "10_scripts",
    ROOT / "09_configs/hermes/scripts",
    ROOT / "06_services/cloud-hub-api",
]

EXCLUDED_PARTS = {
    ".git",
    "__pycache__",
    "node_modules",
    "site-packages",
    "venv",
    ".venv",
    "state-snapshots",
    "sessions",
    "08_backups",
}

HIGH_RISK_PATTERNS = [
    (re.compile(r">\s*/dev/null\s+2>&1"), "stdout_and_stderr_discarded"),
    (re.compile(r"2>\s*/dev/null"), "stderr_discarded"),
    (re.compile(r"stderr\s*=\s*subprocess\.DEVNULL"), "python_stderr_devnull"),
    (re.compile(r"except\s*:\s*pass"), "bare_except_pass"),
]

LOW_RISK_HINTS = [
    "|| true",
    "|| echo",
    "grep -q",
    "command -v",
    "kill -0",
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def iter_files():
    seen = set()
    for root in SCAN_ROOTS:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path in seen or not path.is_file():
                continue
            if any(part in EXCLUDED_PARTS for part in path.parts):
                continue
            if ".bak." in path.name or path.name.endswith(".bak"):
                continue
            if path.suffix not in {".sh", ".py", ".service", ".timer"} and "crontab" not in path.name:
                continue
            if "/08_backups/" in str(path):
                continue
            seen.add(path)
            yield path


def finding_id(path, line_no, patterns, line):
    raw = f"{path}|{line_no}|{','.join(patterns)}|{line.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def existing_finding_ids():
    found = set()
    if not AUDIT.exists():
        return found
    with AUDIT.open("r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                item = json.loads(line)
            except Exception:
                continue
            value = item.get("finding_id")
            if value:
                found.add(value)
    return found


def active_cron_targets():
    targets = set()
    proc = subprocess.run(
        ["crontab", "-l"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    for line in proc.stdout.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        for match in re.findall(r"(/opt/quant-fabric/[^\s]+?\.(?:py|sh))", line):
            targets.add(str(Path(match)))
    return targets


def classify(line):
    matches = []
    for pattern, label in HIGH_RISK_PATTERNS:
        if pattern.search(line):
            matches.append(label)
    if not matches:
        return None
    lower = line.lower()
    low_risk = any(hint in lower for hint in LOW_RISK_HINTS)
    return {
        "risk": "medium" if low_risk else "high",
        "patterns": matches,
        "line": line.strip()[:500],
    }


def main():
    ts = now_iso()
    findings = []
    cron_targets = active_cron_targets()
    scanned_files = list(iter_files())
    for path in scanned_files:
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        for idx, line in enumerate(lines, 1):
            item = classify(line)
            if not item:
                continue
            item.update({
                "event": "cron_stderr_visibility_risk",
                "timestamp": ts,
                "path": str(path),
                "line_no": idx,
                "log_required": item["risk"] == "high",
                "recommendation": "route stderr to a named log or capture stderr_tail in evidence",
            })
            item["direct_cron_target"] = str(path) in cron_targets
            if item["risk"] == "high" and not item["direct_cron_target"]:
                item["risk"] = "medium"
                item["scope_reason"] = "not_a_direct_cron_entrypoint"
            item["finding_id"] = finding_id(path, idx, item["patterns"], line)
            findings.append(item)

    known = existing_finding_ids()
    new_findings = [item for item in findings if item["finding_id"] not in known]
    for item in new_findings:
        append_jsonl(AUDIT, item)
    high = [x for x in findings if x["risk"] == "high"]
    report = {
        "event": "cron_stderr_audit",
        "timestamp": ts,
        "files_scanned": len(scanned_files),
        "findings": len(findings),
        "high_risk": len(high),
        "new_findings": len(new_findings),
        "scan_scope": [str(path) for path in SCAN_ROOTS],
        "active_cron_targets": sorted(cron_targets),
        "excluded_parts": sorted(EXCLUDED_PARTS),
        "audit_ledger": str(AUDIT),
        "top_high_risk": high[:20],
        "status": "needs_patch" if high else "ok",
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS / "cron_stderr_audit_latest.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    evidence_path = INBOX / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_cloud-hub-01_cron_stderr_audit.json")
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {**report, "ledger_event": "cron_stderr_audit", "evidence_path": str(evidence_path)})
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if high else 0


if __name__ == "__main__":
    raise SystemExit(main())
