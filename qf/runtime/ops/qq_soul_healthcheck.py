#!/usr/bin/env python3
"""Lightweight QQ soul healthcheck for cloud-hub-01 Hermes gateway.

This script intentionally checks only Hub-local gateway state. It does not
touch worker nodes, trading processes, API keys, or authorization scopes.
"""

import argparse
import calendar
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
STATE_PATH = ROOT / "09_configs/hermes/gateway_state.json"
SERVICE = "hermes-gateway-cloud-hub.service"
LOG_DIR = ROOT / "05_logs/hermes"
EVIDENCE_DIR = ROOT / "03_evidence/inbox"
SELF_AUDIT = ROOT / "14_ledgers/self_audit_actions.jsonl"
FAILURE_PATTERNS = ROOT / "14_ledgers/failure_patterns.jsonl"
HEALTH_STATE = ROOT / "09_configs/hermes/qq_soul_healthcheck_state.json"
LOCK_PATH = Path("/tmp/quant_fabric_qq_soul_healthcheck.lock")


def now_iso():
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def atomic_json(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(str(temporary), str(path))


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def run(cmd, timeout=20):
    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        universal_newlines=True,
    )
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def parse_utc(ts):
    if not ts:
        return None
    s = str(ts).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    if "." in s:
        base, rest = s.split(".", 1)
        frac = rest
        tz = ""
        for sign in ["+", "-"]:
            if sign in rest:
                frac, tz = rest.split(sign, 1)
                tz = sign + tz
                break
        frac = (frac + "000000")[:6]
        s = base + "." + frac + tz
        fmt = "%Y-%m-%dT%H:%M:%S.%f%z" if tz else "%Y-%m-%dT%H:%M:%S.%f"
    else:
        fmt = "%Y-%m-%dT%H:%M:%S%z" if ("+" in s[10:] or "-" in s[10:]) else "%Y-%m-%dT%H:%M:%S"
    try:
        if s[-3:-2] == ":" and (s[-6:-5] in ["+", "-"]):
            s = s[:-3] + s[-2:]
        tm = time.strptime(s, fmt)
        # timegm reads the wall clock as UTC; take the parsed offset back out.
        return calendar.timegm(tm) - (tm.tm_gmtoff or 0)
    except Exception:
        return None


def read_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"read_error": type(exc).__name__ + ": " + str(exc)}


def service_active():
    rc, out, err = run(["systemctl", "is-active", SERVICE], timeout=10)
    return rc == 0 and out == "active", out or err


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--min-disconnected-seconds", type=int, default=180)
    parser.add_argument("--max-silent-seconds", type=int, default=86400)
    parser.add_argument("--force-evidence", action="store_true")
    args = parser.parse_args()

    if LOCK_PATH.exists():
        age = time.time() - LOCK_PATH.stat().st_mtime
        if age < 240:
            print("skip: lock active")
            return 0
    LOCK_PATH.write_text(str(os.getpid()), encoding="utf-8")
    try:
        active, active_detail = service_active()
        state = read_state()
        qq = ((state.get("platforms") or {}).get("qqbot") or {})
        qq_state = qq.get("state")
        updated_at = qq.get("updated_at")
        ts = parse_utc(updated_at)
        age = None if ts is None else max(0, int(time.time() - ts))

        reason = None
        if not active:
            reason = "gateway_service_not_active"
        elif state.get("read_error"):
            reason = "gateway_state_unreadable"
        elif qq_state != "connected" and (age is None or age >= args.min_disconnected_seconds):
            reason = "qqbot_disconnected_stale"

        event = {
            "ts": now_iso(),
            "event": "qq_soul_healthcheck",
            "host": socket.gethostname(),
            "service_active": active,
            "service_state": active_detail,
            "gateway_pid": state.get("pid"),
            "qqbot_state": qq_state,
            "qqbot_updated_at": updated_at,
            "qqbot_state_age_seconds": age,
            "action": "noop",
            "reason": reason,
            "dry_run": args.dry_run,
        }
        previous = read_json(HEALTH_STATE)
        fingerprint = {
            "service_active": active,
            "service_state": active_detail,
            "qqbot_state": qq_state,
            "reason": reason,
        }
        previous_fingerprint = previous.get("fingerprint") or {}
        state_changed = fingerprint != previous_fingerprint
        last_evidence_epoch = float(previous.get("last_evidence_epoch") or 0)
        heartbeat_due = time.time() - last_evidence_epoch >= args.max_silent_seconds

        if reason and not args.dry_run:
            before_pid = state.get("pid")
            run(["systemctl", "restart", SERVICE], timeout=260)
            time.sleep(8)
            post = read_state()
            post_qq = ((post.get("platforms") or {}).get("qqbot") or {})
            event.update(
                {
                    "action": "restart_gateway",
                    "before_pid": before_pid,
                    "after_pid": post.get("pid"),
                    "after_qqbot_state": post_qq.get("state"),
                    "after_qqbot_updated_at": post_qq.get("updated_at"),
                }
            )
            append_jsonl(
                FAILURE_PATTERNS,
                {
                    "ts": event["ts"],
                    "pattern_id": "qqbot_gateway_pid_alive_platform_disconnected",
                    "source": "qq_soul_healthcheck",
                    "status": "absorbed",
                    "symptom": "gateway process active but QQBot platform state disconnected/stale",
                    "immunity": "restart gateway only after stale disconnected threshold",
                    "evidence": "gateway_state.json + systemd active state",
                },
            )

        durable_evidence = bool(
            args.dry_run
            or args.force_evidence
            or reason
            or state_changed
            or heartbeat_due
        )
        event.update(
            {
                "durable_evidence": durable_evidence,
                "state_changed": state_changed,
                "heartbeat_due": heartbeat_due,
            }
        )
        if durable_evidence:
            EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
            unique_ts = datetime.utcnow().strftime("%Y%m%dT%H%M%S%fZ")
            mode = "dry_run" if args.dry_run else "live"
            ev_path = EVIDENCE_DIR / (
                unique_ts + f"_cloud-hub-01_qq_soul_healthcheck_{mode}.json"
            )
            ev_path.write_text(
                json.dumps(event, ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )
            event["evidence_path"] = str(ev_path)
            append_jsonl(SELF_AUDIT, event)
            last_evidence_epoch = time.time()
        if not args.dry_run:
            atomic_json(
                HEALTH_STATE,
                {
                    "fingerprint": fingerprint,
                    "last_check_at": event["ts"],
                    "last_evidence_epoch": last_evidence_epoch,
                    "last_evidence_path": event.get("evidence_path")
                    or previous.get("last_evidence_path"),
                },
            )
        print(json.dumps(event, ensure_ascii=False, sort_keys=True))
        return 0 if not reason or args.dry_run else 0
    finally:
        try:
            LOCK_PATH.unlink()
        except FileNotFoundError:
            pass


if __name__ == "__main__":
    sys.exit(main())
