#!/usr/bin/env python3
"""Deliver new canonical delivery identities and ACK only confirmed sends."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
SCRIPT_LIBRARY = ROOT / "10_scripts"
if str(SCRIPT_LIBRARY) not in sys.path:
    sys.path.insert(0, str(SCRIPT_LIBRARY))

from canonical_delivery_registry import (  # noqa: E402
    acknowledge_notification,
    refresh,
)


LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
LOCK = LEDGERS / ".canonical_delivery_notification_dispatch.lock"
RECEIPTS = LEDGERS / "canonical_delivery_notification_receipts.jsonl"
REPORT = REPORTS / "canonical_delivery_notification_latest.json"
HERMES = (
    ROOT
    / "06_services"
    / "hermes"
    / "hermes-agent"
    / "venv"
    / "bin"
    / "hermes"
)
HERMES_HOME = ROOT / "09_configs" / "hermes"
DEFAULT_TARGET = "qqbot:D413397991F47431DAFB1CD67D461DEF"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_receipt(payload: dict) -> None:
    RECEIPTS.parent.mkdir(parents=True, exist_ok=True)
    with RECEIPTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def message_for(pending: list[dict]) -> str:
    lines = [
        "阿里云中枢 cloud-hub-01 / Hermes 检测到新的 OpenAI Codex 工程交付。",
        "",
        "以下仅为通知 ACK 候选，不构成 canonical acceptance：",
    ]
    for row in pending:
        lines.extend(
            [
                f"- delivery_id: {row.get('delivery_id')}",
                f"  delivery_identity: {row.get('delivery_identity')}",
                f"  manifest: {row.get('manifest_path')}",
                f"  manifest_sha256: {row.get('manifest_sha256')}",
                f"  active_root_sha256: {row.get('active_root_sha256')}",
            ]
        )
    lines.extend(
        [
            "",
            "发送成功后系统只记录 NOTIFIED；是否 canonical ACCEPTED 仍由阿里云中枢依据 P0/P1/P2 独立裁决。",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = refresh()
        pending = list(before.get("pending_notifications") or [])
        target = os.environ.get(
            "QUANT_FABRIC_DELIVERY_NOTIFICATION_TARGET", DEFAULT_TARGET
        )
        base = {
            "schema_version": "canonical_delivery_notification_dispatch_v1",
            "event": "canonical_delivery_notification_dispatch",
            "timestamp": now_iso(),
            "target": target,
            "pending_count_before": len(pending),
            "delivery_identities": [
                str(row.get("delivery_identity") or "") for row in pending
            ],
            "canonical_acceptance_changed": False,
        }
        if not pending:
            report = {
                **base,
                "status": "NO_PENDING_NOTIFICATION",
                "notification_sent": False,
                "ack_count": 0,
            }
            atomic_json(REPORT, report)
            print(json.dumps(report, ensure_ascii=False))
            return 0

        message = message_for(pending)
        env = dict(os.environ)
        env["HERMES_HOME"] = str(HERMES_HOME)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix="canonical-delivery-",
            suffix=".txt",
            delete=False,
        ) as handle:
            handle.write(message)
            message_path = Path(handle.name)
        try:
            send = subprocess.run(
                [
                    str(HERMES),
                    "send",
                    "--to",
                    target,
                    "--file",
                    str(message_path),
                    "--json",
                ],
                capture_output=True,
                text=True,
                timeout=120,
                env=env,
            )
        finally:
            message_path.unlink(missing_ok=True)

        if send.returncode != 0:
            report = {
                **base,
                "status": "DELIVERY_SEND_FAILED",
                "notification_sent": False,
                "ack_count": 0,
                "send_returncode": send.returncode,
                "send_stdout": (send.stdout or "")[-2000:],
                "send_stderr": (send.stderr or "")[-2000:],
            }
            append_receipt(report)
            atomic_json(REPORT, report)
            print(json.dumps(report, ensure_ascii=False))
            return 1

        acked = []
        for row in pending:
            identity = str(row.get("delivery_identity") or "")
            if not identity:
                continue
            acknowledge_notification(identity)
            acked.append(identity)
        after = refresh()
        still_pending = {
            str(row.get("delivery_identity") or "")
            for row in after.get("pending_notifications") or []
        }
        verification_passed = all(identity not in still_pending for identity in acked)
        report = {
            **base,
            "status": (
                "NOTIFICATION_SENT_AND_ACK_VERIFIED"
                if verification_passed
                else "DELIVERY_NOTIFICATION_ACK_FAILED"
            ),
            "notification_sent": True,
            "ack_count": len(acked),
            "acked_delivery_identities": acked,
            "verification_passed": verification_passed,
            "pending_count_after": int(
                after.get("pending_notification_count") or 0
            ),
            "send_returncode": send.returncode,
            "send_stdout": (send.stdout or "")[-2000:],
            "send_stderr": (send.stderr or "")[-2000:],
            "canonical_accepted_count_after": int(
                after.get("canonical_accepted_count") or 0
            ),
        }
        append_receipt(report)
        atomic_json(REPORT, report)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if verification_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
