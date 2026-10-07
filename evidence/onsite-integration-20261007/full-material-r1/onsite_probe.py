"""One-shot real data engineering check, never a Worker or admission action."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import time
import types


def emit(value):
    print(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--host-netns", required=True)
    a = p.parse_args()
    started = time.monotonic()
    observed = {"utc": datetime.now(timezone.utc).isoformat(), "pid": os.getpid(),
                "uid": os.getuid(), "python": sys.executable,
                "netns": os.readlink("/proc/self/ns/net"), "host_netns": a.host_netns}
    flags = {"nonroot": os.getuid() != 0,
             "separate_network_namespace": observed["netns"] != a.host_netns}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.close()
        flags["inet_socket_denied"] = False
    except OSError as e:
        flags["inet_socket_denied"] = True
        observed["socket_errno"] = e.errno
    try:
        with open("/opt/quant-fabric/QF_FULL_MATERIAL_WRITE_PROBE", "xb"):
            pass
        flags["project_write_denied"] = False
    except OSError as e:
        flags["project_write_denied"] = True
        observed["write_errno"] = e.errno
    for label, path in (("configs_hidden", "/opt/quant-fabric/09_configs"),
                        ("ledgers_hidden", "/opt/quant-fabric/14_ledgers"),
                        ("root_home_hidden", "/root/.hermes")):
        try:
            os.listdir(path)
            flags[label] = False
        except OSError:
            flags[label] = True
    flags["no_new_privileges"] = "NoNewPrivs:\t1" in Path("/proc/self/status").read_text()
    observed["checks"] = flags
    emit({"record": "actual_isolation", **observed})
    if not all(flags.values()):
        return 3
    manifest_raw = (a.candidate / "delivery-manifest.json").read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != "d2979f63a5697a58b23bd4c7cbfea44e6fa80d4c1e205dd8e48c02a876ad7a07":
        raise ValueError("MANIFEST_PIN")
    manifest = json.loads(manifest_raw)
    prefix = Path("evidence/g1-full-material-consumer-r1-20261007")
    for row in manifest["files"]:
        path = a.candidate / Path(row["path"]).relative_to(prefix)
        b = path.read_bytes()
        if len(b) != row["size_bytes"] or hashlib.sha256(b).hexdigest() != row["sha256"]:
            raise ValueError("PAYLOAD_PIN:" + path.name)
    path = a.candidate / "consume_full_material.py"
    m = types.ModuleType("_original_cloud_full_consumer")
    m.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), m.__dict__)
    result = m.consume("/opt/quant-fabric", m.parse((a.candidate / "input-job.json").read_bytes()))
    emit({"record": "actual_candidate_result", "elapsed_seconds": time.monotonic() - started,
          "result": result})
    return 0 if result["outcome"] == "FULL_FIXED_MATERIAL_ENGINEERING_CONSUMED_NOT_ADMITTED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
