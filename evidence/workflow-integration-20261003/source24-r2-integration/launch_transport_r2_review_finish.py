#!/usr/bin/env python3
"""Dispatch exactly one scoped original native review; never sign or deploy."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path("/opt/quant-fabric")
BASE = Path("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/workflow-integration-20261003-r1")
CAPTURE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/native-capture-r4/native_run.py"
UNIT = "qf-native-transport-r2-finish-20261003"
PIN = "7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975"

def main():
    if hashlib.sha256(CAPTURE.read_bytes()).hexdigest() != PIN:
        raise ValueError("original_capture_pin")
    resource_raw = (BASE / "transport-r2-review-continuation-resource.json").read_bytes()
    resource = json.loads(resource_raw)
    if resource["limits"] != dict(native_sessions=1, max_turns=12, run_seconds=240,
        capture_timeout_seconds=270, memory_mib=768, cpu_quota_percent=40,
        parallel=1, automatic_retries=0, economic_runs=0, Worker_runs=0, new_external_paid_services=0):
        raise ValueError("resource_limits")
    request = (BASE / "transport-r2-review-continuation-request.txt").read_text()
    out = BASE / "transport-r2-native-review-continuation-r1"
    out.mkdir(exist_ok=True, mode=0o700)
    key = out / "dispatch-intent.json"
    intent = dict(schema="same-mission-native-engineering-dispatch/1",
        resource_sha256=hashlib.sha256(resource_raw).hexdigest(),
        request_sha256=hashlib.sha256(request.encode()).hexdigest(), unit=UNIT,
        old_native_debits_retained=66, prior_incremental_native_sessions=7,
        new_native_sessions_reserved=1, economic_runs=0, automatic_retry=False)
    try:
        fd = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if json.loads(key.read_text()) != intent:
            raise ValueError("dispatch_identity_conflict")
        print(json.dumps(dict(status="EXISTING_INTENT_NO_RELAUNCH", unit=UNIT)))
        return 0
    with os.fdopen(fd, "w") as stream:
        json.dump(intent, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    installed = (ROOT / "06_services/hermes/hermes-agent").resolve()
    argv = ["systemd-run", "--wait", "--collect", "--unit="+UNIT,
        "--property=CPUQuota=40%", "--property=MemoryMax=768M",
        "--property=RuntimeMaxSec=510", "--property=TimeoutStopSec=20",
        "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
        "--property=ReadWritePaths="+str(out)+" "+str(BASE/"transport-r2-native-review")+" /opt/quant-fabric/15_hub_acceptance /opt/quant-fabric/14_ledgers /opt/quant-fabric/09_configs/hermes",
        "--property=ReadOnlyPaths=/opt/quant-fabric/09_configs/research_settlement_receiver_state",
        "--property=RuntimeDirectory="+UNIT, "--property=WorkingDirectory="+str(installed),
        "--property=EnvironmentFile=/opt/quant-fabric/09_configs/hermes/.env",
        "--property=StandardOutput=append:"+str(out/"wrapper.stdout"),
        "--property=StandardError=append:"+str(out/"wrapper.stderr"),
        "/usr/bin/env", "-u", "HERMES_YOLO", "-u", "HERMES_ACCEPT_HOOKS",
        "HERMES_HOME=/opt/quant-fabric/09_configs/hermes", "PYTHONDONTWRITEBYTECODE=1",
        "TMPDIR=/run/"+UNIT, "SQLITE_TMPDIR=/run/"+UNIT,
        "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python", "-B",
        str(CAPTURE), "run", "--state-dir", str(out/"capture"),
        "--task-id", "CODEX-QUANT-ROOT-ASCENT-20260909",
        "--source-id", "existing-hermes-governance-acceptor",
        "--run-id", "transport-r2-mapping-review-finish-20261003",
        "--attempt-id", "event-bound-first-attempt",
        "--authorization-ref", "engineering-resource-sha256:"+intent["resource_sha256"],
        "--timeout", "270", "--grace", "2", "--memory-mib", "4096",
        "--max-bytes", "8388608", "--max-line", "1048576", "--max-events", "10000", "--",
        str(installed/"venv/bin/hermes"), "chat", "--resume", "20261003_181604_ca1c52", "-Q", "--format", "stream-json",
        "--provider", "deepseek", "--model", "deepseek-flash", "--reasoning", "high",
        "--toolsets", "file,terminal", "--max-turns", "12", "--run-budget", "240",
        "--query", request]
    (out/"invocation.json").write_text(json.dumps(dict(args=argv, authorization=intent),
        ensure_ascii=False, indent=2)+"\n")
    result = subprocess.run(argv, timeout=530, capture_output=True, text=True)
    print(json.dumps(dict(status="DISPATCH_PROCESS_FINISHED_NOT_ACCEPTANCE",
        unit=UNIT, exit_code=result.returncode, stdout=result.stdout[-3000:],
        stderr=result.stderr[-3000:], result_directory=str(out))))
    return result.returncode

if __name__ == "__main__":
    raise SystemExit(main())
