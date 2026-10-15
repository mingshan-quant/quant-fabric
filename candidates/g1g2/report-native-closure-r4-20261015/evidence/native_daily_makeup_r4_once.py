"""One persisted invocation of the original, idempotent no-agent daily job."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess


BASE = Path(__file__).resolve().parent
SOURCE = BASE / "hermes0221-upgrade-r1/candidate-linux-r1/source"
PYTHON = SOURCE.parent / "synthetic-home/tools/python-3.14.7+20260901-linux-x64/bin/python3.14"
HOME = Path("/opt/quant-fabric/09_configs/hermes")
DAY = Path("/opt/quant-fabric/04_reports/operating_daily/qf-daily-20261015-bj0600")
OUT = BASE / "daily-native-makeup-r4"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def persist(name, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(OUT / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    assert str(BASE).startswith("/opt/quant-fabric/04_reports/")
    assert sha((SOURCE / "hermes_cli/cron.py").read_bytes()) == "ccbfca93948ea67c267ec2dd0abeed9f70eaaa99c35935b63da74d1be2ac9aea"
    assert sha((DAY / "seal.json").read_bytes()) == "c100e01289f9b0124d7bf5f504ee9ddc5ef682b929a11f0c898ff9168cec158d"
    assert sha((DAY / "current.json").read_bytes()) == "35ea1ac4adb67962a4fb0995385c88e718a8806f711f1ea55411f3f9d7a4c55b"
    assert not (DAY / "delivery.json").exists(), "RECONCILE_EXISTING_DELIVERY_NO_NEW_NATIVE_RUN"
    jobs = json.loads((HOME / "cron/jobs.json").read_bytes())
    job = next(row for row in jobs["jobs"] if row.get("id") == "fa3182fe5911")
    assert job["enabled"] is True and job["no_agent"] is True
    assert job["script"] == "daily_report_deliver_existing.sh"
    assert job["schedule"]["expr"] == "5 6 * * *"
    OUT.mkdir(mode=0o700)
    command = [str(PYTHON), "-B", str(SOURCE / "hermes"), "cron", "run", "fa3182fe5911"]
    persist("intent.json", {"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            "job_id": job["id"], "command": command,
                            "no_agent": True, "automatic_retry": False,
                            "report_regeneration": False, "schedule_change": False,
                            "unknown_outcome_requires_reconciliation": True})
    env = os.environ.copy()
    env.update(HERMES_HOME=str(HOME), TZ="Asia/Shanghai", PYTHONDONTWRITEBYTECODE="1")
    log_fd = os.open(OUT / "native-private.log", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(log_fd, "wb") as log:
        child = subprocess.Popen(command, cwd=SOURCE, env=env, stdout=log, stderr=subprocess.STDOUT)
        persist("started.json", {"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "pid": child.pid})
        rc = child.wait()
    persist("exit.json", {"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                          "native_exit_code": rc, "automatic_retry": False,
                          "exit_is_not_delivery_acceptance": True,
                          "private_log_not_exported": True})
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
