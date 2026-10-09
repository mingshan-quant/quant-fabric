"""Bounded installed-venv verification, with kernel network/write isolation."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import time

B = Path(__file__).resolve().parent
C = B / "closure"
ROOT = Path("/opt/quant-fabric")
I = (ROOT / "06_services/hermes/hermes-agent").resolve()
R6 = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/governance-installed-transport-review/R6"
os.umask(0o077)
assert B.resolve() == B and B.name == "material-r1-installed"
receipt = json.loads((C / "MAIN_RECEPTION.json").read_bytes())
assert receipt["commit"] == "280eab26be77f56643cddcb0f228916dac9e7437"
for row in receipt["files"]:
    raw = (C / row["path"]).read_bytes()
    assert len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"]
mount_raw = (R6 / "runs/default/bwrap-args.private").read_bytes()
assert hashlib.sha256(mount_raw).hexdigest() == "80f8baa45509dd711dc25a69076b4e90bc99e55e2e0532e2f765c62e26f1735b"
old = [x.decode() for x in mount_raw.split(b"\0") if x]
run = B / "isolated-state"
run.mkdir(mode=0o700)
for name in ("home", "state", "tmp"):
    (run / name).mkdir(mode=0o700)
args = []
i = 0
while i < len(old):
    token = old[i]
    if token in ("--ro-bind", "--bind"):
        src, dst = old[i+1:i+3]
        if token == "--ro-bind" and src in (str(R6/"fixtures"), str(R6/"closure"), str(R6/"installed_case.py")):
            pass
        elif token == "--bind":
            assert src == str(R6/"runs/default")
            args += ["--bind", str(run), str(run)]
        else:
            args += [token, src, dst]
        i += 3
    elif token == "--chdir":
        args += ["--chdir", str(run)]
        i += 2
    else:
        args.append(token)
        i += 1
args += ["--ro-bind", str(C), str(C)]
assert all(x in args for x in ("--unshare-net", "--unshare-pid", "--cap-drop"))
arg_path = B / "bwrap-args.private"
arg_path.write_bytes(b"\0".join(x.encode() for x in args) + b"\0")
env = {"PATH": "/usr/bin:/bin", "HOME": str(run/"home"), "TMPDIR": str(run/"tmp"), "PYTHONDONTWRITEBYTECODE": "1"}

def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024, 768*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (4*1024*1024, 4*1024*1024))

probe = r'''
import json, os, pathlib, runpy, socket, sys, tempfile
source=pathlib.Path(sys.argv[1]); run=pathlib.Path(sys.argv[2])
isolation={'network_namespace':os.readlink('/proc/self/ns/net'),'temp_dir':tempfile.gettempdir(),'python':sys.executable}
s=socket.socket();s.settimeout(.2)
try:s.connect(('192.0.2.1',9));isolation['connect']='UNEXPECTED_SUCCESS'
except OSError as exc:isolation['connect']='OSError:'+str(exc.errno)
finally:s.close()
try:(source/'MUST_NOT_WRITE').write_text('no');isolation['source_write']='UNEXPECTED_SUCCESS'
except OSError as exc:isolation['source_write']='OSError:'+str(exc.errno)
assert isolation['connect']=='OSError:101' and isolation['source_write']=='OSError:30'
assert pathlib.Path(tempfile.gettempdir()).resolve()==(run/'tmp').resolve()
print(json.dumps({'isolation':isolation}),flush=True)
sys.argv=[str(source/'tests/test_material_compatibility.py')]
runpy.run_path(sys.argv[0],run_name='__main__')
'''
start = time.monotonic()
with arg_path.open("rb") as af, (B/"tests.stdout").open("xb") as out, (B/"tests.stderr").open("xb") as err:
    process = subprocess.run(["bwrap", "--args", str(af.fileno()), str(I/"venv/bin/python"), "-I", "-B", "-c", probe, str(C), str(run)], pass_fds=(af.fileno(),), env=env, stdout=out, stderr=err, timeout=45, preexec_fn=limits)
result = {"observed_utc": datetime.now(timezone.utc).isoformat(), "exit_code": process.returncode,
          "seconds": time.monotonic()-start, "commit": receipt["commit"],
          "parent_net_namespace": os.readlink("/proc/self/ns/net"),
          "stdout_sha256": hashlib.sha256((B/"tests.stdout").read_bytes()).hexdigest(),
          "stderr_sha256": hashlib.sha256((B/"tests.stderr").read_bytes()).hexdigest(),
          "production_adoption": False, "formal_acceptance": False, "Provider_calls": 0,
          "Windows_native_validation": False, "new_economic_execution": False,
          "synthetic_signatures_only_in_parser_tests": True}
with (B/"RESULT.json").open("x") as stream:
    json.dump(result, stream, indent=2);stream.write("\n")
print(json.dumps(result))
raise SystemExit(process.returncode)
