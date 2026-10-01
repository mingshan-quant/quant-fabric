"""Fixed, read-only deployed-source capture through the existing guarded SSH."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("readiness_context", B.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
NAMES = (
    "local_worker_client.py", "qf_paired_worker.py", "qf_paired_calibration.py",
    "qf_research_artifact_transport.py", "qf_native_execution_artifact.py",
    "qf_research_cashflow.py",
)

if __name__ == "__main__":
    result = context.run("NAMES=" + repr(NAMES) + r'''
import base64,datetime,hashlib,json
from pathlib import Path
base=Path('/opt/quant-fabric/11_packages/local-worker-client_windows_v1')
items=[]
for name in NAMES:
 p=base/name
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<2000000
 raw=p.read_bytes()
 items.append(dict(name=name,source=str(p),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),body=base64.b64encode(raw).decode()))
m=Path(str(base)+'_manifest.json');raw=m.read_bytes()
items.append(dict(name='published_manifest.json',source=str(m),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),body=base64.b64encode(raw).decode()))
n=json.loads(Path('/opt/quant-fabric/14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
print(json.dumps(dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),host_guard='instance/region/IP/hostname matched',worker={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','runtime_instance_id')},files=items)))
''', 60)
    target = B / "preimage"
    target.mkdir(exist_ok=True)
    for item in result["files"]:
        raw = base64.b64decode(item.pop("body"))
        assert hashlib.sha256(raw).hexdigest() == item["sha256"]
        path = target / item["name"]
        with path.open("xb") as handle:
            handle.write(raw)
    with (B / "source-preimage.json").open("x") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")
    print(json.dumps(result, indent=2))
