"""Bounded original-data-node execution; persist before starting, never retry."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
HERE = SOURCE / "attempt02-private-view"
HERE.mkdir(exist_ok=True)
REMOTE = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/integration-20261007/full-material-r1"
VENV = "/opt/quant-fabric/06_services/freqtrade/venv-2026.8-20260902T001001+0800"
BASE = "/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205"
UNIT = "qf-g1-material-20261007-r1-view2"


def save(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def remote(argv, timeout=45):
    p = subprocess.run(["ssh", "cloud-hub-01", shlex.join(argv)], capture_output=True,
                       text=True, timeout=timeout)
    return {"returncode": p.returncode, "stdout": p.stdout, "stderr": p.stderr}


def main():
    if (HERE / "ONSITE_RUN.json").exists() or (HERE / "RUN_INTENT.json").exists():
        raise SystemExit("Existing attempt: inspect its receipt instead of rerun")
    index = json.loads((SOURCE / "candidate/runtime-input-index.json").read_text())
    refs = list(index["references"].values())
    # Exact copies are checked at destination; no archive bytes leave Hub.
    program = '''import json,pathlib,hashlib,os,sys
p=pathlib.Path(sys.argv[1]); m=json.loads((p/'delivery-manifest.json').read_text()); rows=[]
for x in m['files']:
 f=p/pathlib.Path(x['path']).relative_to('evidence/g1-full-material-consumer-r1-20261007'); b=f.read_bytes()
 assert len(b)==x['size_bytes'] and hashlib.sha256(b).hexdigest()==x['sha256'],str(f)
for x in json.loads(sys.argv[2]):
 f=pathlib.Path('/opt/quant-fabric')/x['path']; b=f.read_bytes(); assert hashlib.sha256(b).hexdigest()==x['sha256'],str(f)
 rows.append(dict(path=x['path'],bytes=len(b),sha256=x['sha256'],mode=oct(f.stat().st_mode&0o777)))
print(json.dumps(dict(refs=rows,payload_files=len(m['files']),netns=os.readlink('/proc/self/ns/net'),probe_sha256=hashlib.sha256((p/'onsite_probe.py').read_bytes()).hexdigest())))
'''
    check = remote(["/usr/bin/python3", "-c", program, REMOTE + "/candidate", json.dumps(refs)])
    save("REMOTE_PIN_CHECK.json", check)
    if check["returncode"]:
        return check["returncode"]
    pre = json.loads(check["stdout"])
    assert pre["probe_sha256"] == hashlib.sha256((SOURCE / "onsite_probe.py").read_bytes()).hexdigest()
    # Originals stay untouched; only the already-authorized nonsecret pinned
    # inputs unreadable by the unprivileged child get private byte copies.
    view_program = '''import json,pathlib,hashlib,os,pwd,sys
base=pathlib.Path(sys.argv[1]); base.mkdir(mode=0o700); assert base.stat().st_mode&0o777==0o700
uid=pwd.getpwnam('nobody').pw_uid; mapped=[]
for i,x in enumerate(json.loads(sys.argv[2])):
 p=pathlib.Path('/opt/quant-fabric')/x['path']; b=p.read_bytes(); assert hashlib.sha256(b).hexdigest()==x['sha256']
 if p.stat().st_mode&0o004: src=p; copied=False
 else:
  src=base/str(i)
  with src.open('xb') as f: f.write(b)
  os.chown(src,uid,-1); os.chmod(src,0o400); copied=True
 mapped.append(dict(source=str(src),destination=str(p),sha256=x['sha256'],bytes=len(b),copied=copied))
print(json.dumps(dict(user='nobody',uid=uid,view_dir=str(base),maps=mapped)))
'''
    view = remote(["/usr/bin/python3", "-c", view_program, REMOTE + "/private-input-view2", json.dumps(refs)])
    save("PRIVATE_VIEW_PREPARE.json", view)
    if view["returncode"]:
        return view["returncode"]
    mapping = json.loads(view["stdout"])
    binds = [VENV, BASE, REMOTE + "/candidate"] + [x["source"] + ":" + x["destination"] for x in mapping["maps"]]
    properties = {
        "Type": "oneshot", "TimeoutStartSec": "30", "TimeoutStopSec": "5",
        "User": "nobody", "PrivateNetwork": "yes", "PrivateTmp": "yes",
        "ProtectSystem": "strict", "ProtectHome": "yes", "NoNewPrivileges": "yes",
        "RestrictAddressFamilies": "AF_UNIX", "CapabilityBoundingSet": "",
        "MemoryMax": "512M", "TasksMax": "16", "CPUQuota": "100%", "Nice": "10",
        "RuntimeDirectory": UNIT, "RuntimeDirectoryMode": "0700",
        "TemporaryFileSystem": "/opt/quant-fabric:ro",
        "BindReadOnlyPaths": " ".join(binds), "WorkingDirectory": REMOTE + "/candidate",
    }
    command = ["systemd-run", "--unit=" + UNIT, "--wait", "--pipe"]
    for key, value in properties.items():
        command += ["--property=" + key + "=" + value]
    command += ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "HOME=/run/" + UNIT,
                "TMPDIR=/run/" + UNIT, "LANG=C.UTF-8", "OPENBLAS_NUM_THREADS=1",
                "OMP_NUM_THREADS=1", "PYTHONDONTWRITEBYTECODE=1", VENV + "/bin/python", "-B",
                REMOTE + "/candidate/onsite_probe.py", "--candidate", REMOTE + "/candidate",
                "--host-netns", pre["netns"]]
    save("RUN_INTENT.json", {"utc": datetime.now(timezone.utc).isoformat(), "unit": UNIT,
                           "command": command, "source_commit": "199e7f453fbf68d2941c3b70392136f1f2f2fc4e",
                           "paid_calls": 0, "worker_dispatch": False, "retry": False})
    try:
        result = remote(command, timeout=65)
    except subprocess.TimeoutExpired as e:
        result = {"returncode": None, "status": "SSH_TIMEOUT_DO_NOT_RETRY",
                  "stdout": str(e.stdout or ""), "stderr": str(e.stderr or "")}
    save("ONSITE_RUN.json", result)
    properties_result = remote(["systemctl", "show", UNIT,
        "--property=ActiveState,SubState,Result,ExecMainStatus,ExecMainPID,TimeoutStartUSec,"
        "DynamicUser,PrivateNetwork,ProtectSystem,ProtectHome,NoNewPrivileges,"
        "RestrictAddressFamilies,MemoryMax,TasksMax,BindReadOnlyPaths,TemporaryFileSystem"])
    save("SYSTEMD_PROPERTIES.json", properties_result)
    save("STOP_TEMPORARY_UNIT.json", remote(["systemctl", "stop", UNIT]))
    after = remote(["/usr/bin/python3", "-c", program, REMOTE + "/candidate", json.dumps(refs)])
    save("ORIGINALS_AFTER.json", after)
    assert after["returncode"] == 0
    cleanup = '''import json,pathlib,hashlib,sys
v=json.loads(sys.argv[1]); base=pathlib.Path(v['view_dir']); removed=[]
for x in v['maps']:
 if x['copied']:
  p=pathlib.Path(x['source']); assert p.parent==base and p.name.isdigit() and not p.is_symlink()
  assert hashlib.sha256(p.read_bytes()).hexdigest()==x['sha256']; p.unlink(); removed.append(x['bytes'])
base.rmdir(); print(json.dumps(dict(temporary_input_copies_removed=len(removed),bytes=sum(removed),originals_removed=0)))
'''
    save("TEMPORARY_INPUT_CLEANUP.json", remote(["/usr/bin/python3", "-c", cleanup, json.dumps(mapping)]))
    if result["returncode"] == 0:
        records = [json.loads(line) for line in result["stdout"].splitlines() if line.startswith("{")]
        assert len(records) == 2 and all(records[0]["checks"].values())
        save("ACTUAL_ISOLATION.json", records[0])
        save("ACTUAL_CONSUMPTION.json", records[1])
        print(json.dumps({"returncode": 0, "seconds": records[1]["elapsed_seconds"],
                          "outcome": records[1]["result"]["outcome"],
                          "execution": records[1]["result"].get("execution")}))
        return 0
    print(json.dumps(result))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
