"""One diagnostic successor from immutable145; no install or economic rerun."""
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

BASE = Path(__file__).resolve().parent
REPO = Path(sys.argv[1]).resolve()
sha = lambda raw: hashlib.sha256(raw).hexdigest()
body = (BASE/"local-worker-client_windows_v1.1.23.145.zip").read_bytes()
raw_manifest = (BASE/"local-worker-client_windows_v1.1.23.145_manifest.json").read_bytes()
assert sha(body)=="5b87e4fc17618656257b7bc8c3d513bb659cd9b5c1e90311c4492c3fd802a168"
assert sha(raw_manifest)=="9a76dd5158905b02388dd8e2efd58c43833a9c46102f598b1c7a87fee0b8f2e8"
manifest=json.loads(raw_manifest)
with zipfile.ZipFile(io.BytesIO(body)) as archive:
    infos=archive.infolist();old={x.filename:archive.read(x.filename) for x in infos}
assert len(infos)==len(old)==len(manifest["files"])==58
for row in manifest["files"]:
    assert sha(old[row["path"]])==row["sha256"] and len(old[row["path"]])==row["size_bytes"]
files=dict(old)
assert sha(old["local_worker_client.py"])=="3e7ae3726b180df44cb43fce365463ecfff303537e825cdd04eda7cda9392cad"
assert old["local_worker_client.py"].count(b'VERSION = "1.1.23.145"')==1
files["local_worker_client.py"]=old["local_worker_client.py"].replace(b'VERSION = "1.1.23.145"',b'VERSION = "1.1.23.146"',1)
files["qf_freqtrade_core_maintenance.py"]=(REPO/"runtime/worker/qf_freqtrade_core_maintenance.py").read_bytes()
assert sha(files["qf_freqtrade_core_maintenance.py"])=="97c89ec3912c5ebd4b866cd63935e7815248d04c04708c49236ba08cf75ca559"
assert {name for name in files if old[name]!=files[name]}=={"local_worker_client.py","qf_freqtrade_core_maintenance.py"}
buffer=io.BytesIO()
with zipfile.ZipFile(buffer,"w") as archive:
    for info in infos:archive.writestr(copy.copy(info),files[info.filename])
package=buffer.getvalue();preimage=copy.deepcopy(manifest)
manifest.update(worker_version="V1.1.23.146",current_worker_version="V1.1.23.146",
                generated_at=datetime.now(timezone.utc).isoformat(),package_hash=sha(package),package_size_bytes=len(package),
                source_hash=sha(files["local_worker_client.py"]),
                download_url="https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.1.23.146.zip")
for row in manifest["files"]:
    if row["path"] in {"local_worker_client.py","qf_freqtrade_core_maintenance.py"}:
        row.update(sha256=sha(files[row["path"]]),size_bytes=len(files[row["path"]]))
allowed={"worker_version","current_worker_version","generated_at","package_hash","package_size_bytes","source_hash","download_url","files"}
assert all(manifest[k]==v for k,v in preimage.items() if k not in allowed)
out_manifest=(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n").encode()
record={"schema":"qf_worker146_preflight_diagnostic_build_v1","status":"BUILT_NOT_PUBLISHED_NOT_QUALIFIED",
        "package_sha256":sha(package),"manifest_sha256":sha(out_manifest),"source_hash":manifest["source_hash"],
        "module_sha256":sha(files["qf_freqtrade_core_maintenance.py"]),"files":58,"bytes":len(package),
        "baseline_package_sha256":sha(body),"baseline_manifest_sha256":sha(raw_manifest),
        "changed_existing":["local_worker_client.py","qf_freqtrade_core_maintenance.py"],"added":[],"removed":[],
        "policy_and_Cloud_provider_fields_unchanged":True,"kept_Maint001":"FAILED_6187_no_engine_no_replay",
        "reason":"Specific missing input UNKNOWN: source-qualified read-stage/input/identity diagnostic, no relaxed guard or guessed path",
        "economic_rerun":False,"FT_reinstalled":False,"new_paid_calls":0,"formal_acceptance":False}
outputs={"local-worker-client_windows_v1.1.23.146.zip":package,
         "local-worker-client_windows_v1.1.23.146_manifest.json":out_manifest,
         "worker146-candidate-build.json":(json.dumps(record,indent=2)+"\n").encode()}
assert not any((BASE/name).exists() for name in outputs)
for name,raw in outputs.items():
    with (BASE/name).open("xb") as stream:stream.write(raw)
print(json.dumps(record))
