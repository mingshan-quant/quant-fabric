"""Run frozen, gold-free semantic requests; one shared bounded transport ledger."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


BASE = Path(__file__).resolve().parent
STATE = BASE / "paid-state-v1"
KEY = Path("/opt/quant-fabric/09_configs/typesafe/api.key")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def frozen_write(path, value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode() + b"\n"
    with path.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("calibration", "heldout"), required=True)
    parser.add_argument("--limit", type=int, default=18)
    args = parser.parse_args()
    require(socket.gethostname() == "cloud-hub-01", "wrong_host")
    require(1 <= args.limit <= 18, "invalid_limit")
    manifest = json.loads((BASE / "requests" / args.split / "manifest.json").read_bytes())
    require(manifest["model"] == "jev-1.13.0", "wrong_model")
    require(len(manifest["requests"]) <= 18, "request_count")
    for item in manifest["requests"]:
        require(Path(item["file"]).name == item["file"], "request_path")
        raw = (BASE / "requests" / args.split / item["file"]).read_bytes()
        require(digest(raw) == item["sha256"] and len(raw) == item["bytes"], "request_identity")
    destination = BASE / "execution-records"
    destination.mkdir(exist_ok=True, mode=0o700)
    for saved in destination.glob("*.json"):
        old = json.loads(saved.read_bytes())
        if old["transport_receipt"].get("status") not in ("success", "cached"):
            print(json.dumps({"status": "blocked", "code": "prior_non_success_requires_review"}))
            return 2
    count = 0
    for item in manifest["requests"]:
        request = BASE / "requests" / args.split / item["file"]
        raw = request.read_bytes()
        require(digest(raw) == item["sha256"] and len(raw) == item["bytes"], "request_identity")
        record_path = destination / (item["qid"] + ".json")
        if record_path.exists():
            old = json.loads(record_path.read_bytes())
            require(old["request_file_sha256"] == item["sha256"], "saved_request_identity")
            print(json.dumps({"qid": item["qid"], "status": "saved_record_reused"}), flush=True)
            continue
        started = datetime.now(timezone.utc).isoformat()
        clock = time.monotonic()
        command = [sys.executable, "-B", str(BASE / "jev_transport.py"),
                   "--request", str(request), "--state-dir", str(STATE),
                   "--key-file", str(KEY), "--budget-usd", "0.10"]
        # A subprocess deadline covers DNS/headers too. Ambiguous calls remain spent.
        try:
            proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=55, check=False)
            receipt = json.loads(proc.stdout)
            require(isinstance(receipt, dict), "invalid_child_receipt")
            exit_code = proc.returncode
            require(exit_code == 0 or receipt.get("status") not in ("success", "cached"),
                    "child_exit_mismatch")
        except subprocess.TimeoutExpired:
            receipt, exit_code = {"status": "uncertain", "code": "outer_deadline"}, None
        except (ValueError, UnicodeError, OSError):
            receipt, exit_code = {"status": "uncertain", "code": "child_output_or_start_failure"}, None
        record = {"qid": item["qid"], "request_file_sha256": item["sha256"],
                  "started_at_utc": started, "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                  "latency_ms": round((time.monotonic() - clock) * 1000, 3),
                  "exit_code": exit_code, "transport_receipt": receipt}
        if receipt.get("status") in ("success", "cached"):
            try:
                response_path = STATE / receipt["response_file"]
                require(response_path.resolve().is_relative_to(STATE.resolve()), "response_path")
                response_raw = response_path.read_bytes()
                response = json.loads(response_raw)
                require(type(response["usage"]["input_tokens"]) is int
                        and 0 <= response["usage"]["input_tokens"] <= 64000
                        and type(response["usage"]["output_tokens"]) is int
                        and response["usage"]["output_tokens"] >= 0, "invalid_usage")
                record.update(response=response, response_sha256=digest(response_raw),
                              input_tokens=response["usage"]["input_tokens"],
                              output_tokens=response["usage"]["output_tokens"],
                              cost_usd=str(Decimal(response["usage"]["input_tokens"]) * Decimal("0.000000042")),
                              cost_basis="server_reported_input_tokens_x_frozen_official_price_not_invoice")
            except (ValueError, KeyError, TypeError, OSError):
                record["original_transport_receipt"] = receipt
                receipt = {"status": "uncertain", "code": "response_collection_failed"}
                record.update(transport_receipt=receipt, error=receipt["code"], response={})
        else:
            record.update(error=receipt.get("code", "transport_error"), response={})
        frozen_write(record_path, record)
        print(json.dumps({"qid": item["qid"], "status": receipt.get("status"),
                          "latency_ms": record["latency_ms"], "cost_usd": record.get("cost_usd")}), flush=True)
        count += 1
        if receipt.get("status") not in ("success", "cached"):
            return 2
        if count >= args.limit:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
