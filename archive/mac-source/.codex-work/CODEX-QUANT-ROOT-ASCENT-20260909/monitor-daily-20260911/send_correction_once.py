"""One-shot, no-retry correction delivery through the reserved daily-report origin."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path("/opt/quant-fabric")
HERE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/monitor-daily-20260911"
sys.path.insert(0, str(ROOT / "10_scripts"))
from operating_report import atomic_write, json_bytes, native_sender


def main():
    message = HERE / "daily-report-correction-message.md"
    intent = HERE / "correction_delivery_intent.json"
    receipt = HERE / "correction_delivery_receipt.json"
    with (HERE / "correction_delivery.lock").open("a+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if intent.exists() or receipt.exists():
            raise SystemExit("CORRECTION_ALREADY_ATTEMPTED_NO_RETRY")
        sender = native_sender(ROOT)
        message_sha = hashlib.sha256(message.read_bytes()).hexdigest()
        atomic_write(intent, json_bytes({
            "schema_version": "daily_report_correction_delivery_intent_v1",
            "report_id": "qf-daily-20260911-bj0600", "revision": 2,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "message_path": str(message), "message_sha256": message_sha,
            "destination_identity": sender.destination_identity,
            "automatic_retry_allowed": False,
        }))
        try:
            outcome = sender(message, 30)
            status = "SENT" if outcome.get("success") and outcome.get("message_id") else "UNKNOWN_OR_FAILED"
        except Exception as exc:
            outcome = {"success": False, "error_class": type(exc).__name__}
            status = "UNKNOWN_OR_FAILED"
        safe = {key: outcome.get(key) for key in
                ["success", "message_id", "delivered", "verified", "skipped", "error"]}
        atomic_write(receipt, json_bytes({
            "schema_version": "daily_report_correction_delivery_receipt_v1",
            "status": status, "report_id": "qf-daily-20260911-bj0600", "revision": 2,
            "attempted_at": datetime.now(timezone.utc).isoformat(),
            "message_sha256": message_sha, "destination_identity": sender.destination_identity,
            "transport_receipt": safe, "automatic_retry_allowed": False,
            "end_delivery_independently_verified": bool(outcome.get("verified")),
        }))
        print(json.dumps({"status": status, "receipt": str(receipt),
                          "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
