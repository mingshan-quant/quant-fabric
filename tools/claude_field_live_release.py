"""Read the single Hub executor manifest used by the currently selected LIVE service."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import stat
import subprocess


RELEASES = Path("/opt/quant-fabric/06_services/research-executor-v1/releases")
MANIFEST_LIMIT = 262144


def read_output(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=12).stdout


def live_status():
    return json.loads(read_output("/usr/local/sbin/qf-live", "status"))


def live_service(run):
    raw = read_output("/usr/bin/systemctl", "show", "--no-pager", "-p", "MainPID", "-p", "ActiveState",
                      "-p", "ExecStart", f"qf-native-{run}.service")
    return dict(line.split("=", 1) for line in raw.decode().splitlines())


def manifest_for(start, releases):
    release_path = r"(?<![a-zA-Z0-9_./-])" + re.escape(str(releases)) + r"/(r55-[a-z0-9][a-z0-9.-]{0,130})(?=[/\s;:}]|$)"
    tags = set(re.findall(release_path, start))
    if len(tags) != 1:
        raise ValueError("LIVE_RELEASE_EXECSTART_UNBOUND")
    tag = next(iter(tags))
    path = releases / tag / "SOURCE_MANIFEST.json"
    if path.resolve(strict=True) != path:
        raise ValueError("LIVE_RELEASE_MANIFEST_ALIAS")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MANIFEST_LIMIT:
            raise ValueError("LIVE_RELEASE_MANIFEST_SIZE")
        raw = stream.read(MANIFEST_LIMIT + 1)
        after = path.lstat()
        if (len(raw) != before.st_size or (before.st_dev, before.st_ino, before.st_mtime_ns, before.st_size)
                != (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size)):
            raise ValueError("LIVE_RELEASE_MANIFEST_CHANGED")
    manifest = json.loads(raw)
    if manifest.get("tag") != tag:
        raise ValueError("LIVE_RELEASE_MANIFEST_TAG")
    return path, manifest, sha256(raw).hexdigest()


def observe(status=live_status, service=live_service, releases=RELEASES):
    selected = status()
    if selected.get("actual_loaded_live") is not True:
        return {"state": "NO_ACTIVE_LIVE_RELEASE"}
    run = selected["run_id"]
    source = selected["source_commit"]
    if not re.fullmatch(r"live-[a-f0-9]{32}", run) or not re.fullmatch(r"[a-f0-9]{40}", source):
        raise ValueError("LIVE_RELEASE_SELECTION_IDENTITY")
    loaded = service(run)
    pid = int(loaded["MainPID"])
    if loaded["ActiveState"] != "active" or pid < 1:
        raise ValueError("LIVE_RELEASE_SERVICE_INACTIVE")
    path, manifest, manifest_sha = manifest_for(loaded["ExecStart"], releases)
    release_source = manifest["source_commit"]
    execution_source = manifest.get("execution_source_commit", release_source)
    files = manifest["files"]
    if (execution_source != source or not re.fullmatch(r"[a-f0-9]{40}", release_source)
            or not isinstance(files, (dict, list)) or not files):
        raise ValueError("LIVE_RELEASE_SOURCE_MISMATCH")
    last = status()
    if (last.get("actual_loaded_live"), last.get("run_id"), last.get("source_commit")) != (True, run, source):
        raise ValueError("LIVE_RELEASE_SELECTION_CHANGED")
    if service(run) != loaded:
        raise ValueError("LIVE_RELEASE_SERVICE_CHANGED")
    return {
        "state": "ACTIVE_LIVE_RELEASE_READ_ONLY",
        "run_id": run,
        "pid": pid,
        "source_at": last.get("source_at"),
        "source_commit": source,
        "release_source_commit": release_source,
        "tag": manifest["tag"],
        "manifest_path": str(path),
        "manifest_sha256": manifest_sha,
        "manifest_files": len(files),
    }


def main():
    try:
        result = observe()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        result = {"state": "LIVE_RELEASE_INSPECT_REQUIRED"}
    result["observed_at"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
