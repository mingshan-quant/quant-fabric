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
RECEIPT_READ_BYTES = 4 * 1024 * 1024
RECEIPT_READ_ROWS = 10000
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
    with RECEIPTS.open("ab+") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell():
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                handle.write(b"\n")
        handle.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    directory = os.open(RECEIPTS.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def confirmed_identities(target: str, diagnostics: dict) -> set[str]:
    """Use bounded, valid receipt evidence; missing evidence may cause a resend."""
    confirmed = set()
    diagnostics.update(bytes_scanned=0, rows_scanned=0, bounded_tail=False,
                       malformed_rows=0, truncated_final_row=False,
                       dedup_evidence_incomplete=False)
    try:
        handle = RECEIPTS.open("rb")
    except FileNotFoundError:
        return confirmed
    with handle:
        handle.seek(0, os.SEEK_END)
        start = max(0, handle.tell() - RECEIPT_READ_BYTES)
        handle.seek(start)
        data = handle.read(RECEIPT_READ_BYTES)
    diagnostics["bytes_scanned"] = len(data)
    diagnostics["bounded_tail"] = start > 0
    if start:
        data = data.partition(b"\n")[2]
    complete_tail = data.endswith(b"\n")
    lines = data.rsplit(b"\n", RECEIPT_READ_ROWS + 1)
    if lines and lines[-1] == b"":
        lines.pop()
    if len(lines) > RECEIPT_READ_ROWS:
        diagnostics["bounded_tail"] = True
        lines = lines[-RECEIPT_READ_ROWS:]
    for index, line in enumerate(lines):
        diagnostics["rows_scanned"] += 1
        if index == len(lines) - 1 and not complete_tail:
            diagnostics["truncated_final_row"] = True
            continue
        try:
            row = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            diagnostics["malformed_rows"] += 1
            continue
        if not isinstance(row, dict):
            diagnostics["malformed_rows"] += 1
            continue
        if (
            row.get("schema_version") == "canonical_delivery_notification_dispatch_v2"
            and row.get("status") == "DELIVERY_SEND_CONFIRMED"
            and row.get("send_confirmed") is True
            and row.get("target") == target
        ):
            identities = row.get("delivery_identities")
            if not isinstance(identities, list) or not all(
                isinstance(value, str) and len(value) == 64
                and all(char in "0123456789abcdef" for char in value)
                for value in identities
            ):
                diagnostics["malformed_rows"] += 1
                continue
            confirmed.update(identities)
    diagnostics["dedup_evidence_incomplete"] = bool(
        diagnostics["bounded_tail"] or diagnostics["malformed_rows"]
        or diagnostics["truncated_final_row"]
    )
    return confirmed


def send_confirmed(send) -> bool:
    try:
        payload = json.loads(send.stdout or "")
    except (TypeError, ValueError):
        return False
    return (
        send.returncode == 0
        and isinstance(payload, dict)
        and payload.get("success") is True
        and not payload.get("skipped")
        and not payload.get("error")
    )


def message_for(pending: list[dict]) -> str:
    lines = [
        "阿里云中枢 cloud-hub-01 / Hermes 检测到新的工程交付候选（实际来源以工件记录为准，不预设为 Codex）。",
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
    # Versioned engineering sidecar; no new scheduler or canonical registry.
    try:
        from engineering_review_receiver import tick
        intake = tick()
        if intake:
            print(json.dumps({"engineering_review_intake": intake}, sort_keys=True))
    except (ValueError, OSError, KeyError, TypeError, ImportError) as exc:
        print(json.dumps({"engineering_review_intake": "REFUSED_NO_DISPATCH", "error": type(exc).__name__}))
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = refresh()
        pending = list(before.get("pending_notifications") or [])
        if any(not isinstance(row.get("delivery_identity"), str)
               or len(row["delivery_identity"]) != 64
               or any(char not in "0123456789abcdef" for char in row["delivery_identity"])
               for row in pending):
            raise ValueError("invalid_pending_identity")
        pending = list({row["delivery_identity"]: row for row in pending}.values())
        target = os.environ.get(
            "QUANT_FABRIC_DELIVERY_NOTIFICATION_TARGET", DEFAULT_TARGET
        )
        base = {
            "schema_version": "canonical_delivery_notification_dispatch_v2",
            "event": "canonical_delivery_notification_dispatch",
            "timestamp": now_iso(),
            "target": target,
            "pending_count_before": len(pending),
            "delivery_identities": [
                str(row.get("delivery_identity") or "") for row in pending
            ],
            "notification_ack_grants_acceptance": False,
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

        # No new queue: pending identities still come only from the registry.
        receipt_history = {}
        confirmed = confirmed_identities(target, receipt_history)
        base["receipt_history"] = receipt_history
        to_send = [row for row in pending if row["delivery_identity"] not in confirmed]
        recovered = [row["delivery_identity"] for row in pending
                     if row["delivery_identity"] in confirmed]
        message = message_for(to_send)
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
        send = None
        send_error = None
        try:
            if to_send:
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
        except (subprocess.TimeoutExpired, OSError) as exc:
            send_error = type(exc).__name__
        finally:
            message_path.unlink(missing_ok=True)

        if to_send and (send_error or not send_confirmed(send)):
            report = {
                **base,
                "status": "DELIVERY_SEND_UNCONFIRMED",
                "notification_sent": None,
                "send_confirmed": False,
                "ack_count": 0,
                "send_returncode": send.returncode if send is not None else None,
                "send_error_type": send_error,
            }
            append_receipt(report)
            atomic_json(REPORT, report)
            print(json.dumps(report, ensure_ascii=False))
            return 1

        if to_send:
            # Persist transport evidence before any registry ACK. The network-to-
            # fsync gap remains ambiguous; this is not an exactly-once protocol.
            append_receipt({
                **base,
                "status": "DELIVERY_SEND_CONFIRMED",
                "delivery_identities": [row["delivery_identity"] for row in to_send],
                "notification_sent": True,
                "send_confirmed": True,
                "send_returncode": 0,
                "ack_count": 0,
            })

        acked = []
        ack_error = None
        after = {}
        try:
            for row in pending:
                identity = row["delivery_identity"]
                acknowledge_notification(identity)
                acked.append(identity)
            after = refresh()
        except Exception as exc:
            ack_error = type(exc).__name__
        notified = set(after.get("notified_delivery_identities") or [])
        verification_passed = not ack_error and all(
            row["delivery_identity"] in notified for row in pending
        )
        report = {
            **base,
            "status": (
                ("NOTIFICATION_SENT_AND_ACK_VERIFIED" if to_send
                 else "NOTIFICATION_ACK_RECOVERED_AND_VERIFIED")
                if verification_passed
                else "DELIVERY_NOTIFICATION_ACK_FAILED"
            ),
            "notification_sent": bool(to_send),
            "recovered_delivery_identities": recovered,
            "ack_error_type": ack_error,
            "ack_count": len(acked),
            "acked_delivery_identities": acked,
            "verification_passed": verification_passed,
            "pending_count_after": int(
                after.get("pending_notification_count") or 0
            ) if after else None,
            "send_returncode": send.returncode if send is not None else None,
            "canonical_accepted_count_after": int(
                after.get("canonical_accepted_count") or 0
            ) if after else None,
        }
        append_receipt(report)
        atomic_json(REPORT, report)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if verification_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
