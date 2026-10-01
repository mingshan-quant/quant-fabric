"""Read-only guarded source capture; no secrets, bundle content, or Hub writes."""
import base64
import datetime
import hashlib
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
N = HERE.parent


def save(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, str(path)
    else:
        with path.open("xb") as handle:
            handle.write(raw)


def main():
    run = runpy.run_path(str(N / "context.py"), run_name="readonly_context")["run"]
    remote = run('''
import base64,datetime,hashlib,json
from pathlib import Path
names=["06_services/cloud-hub-api/main.py", "10_scripts/paired_research_contract.py"]
out={"cutoff":datetime.datetime.now(datetime.timezone.utc).isoformat(),"files":{}}
for name in names:
 p=Path("/opt/quant-fabric")/name
 raw=p.read_bytes()
 out["files"][name]={"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"base64":base64.b64encode(raw).decode()}
print(json.dumps(out))
''', 90)
    rows = []
    for name, rec in remote["files"].items():
        raw = base64.b64decode(rec["base64"])
        save(HERE / "preimage" / name, raw)
        rows.append({"source": "/opt/quant-fabric/" + name, "local": "preimage/" + name,
                     "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
    for name in ["worker/qf_paired_worker.py", "publication114/worker-v114/qf_research_artifact_transport.py",
                 "publication114/worker-v114/local_worker_client.py", "hub-paired/paired_research_contract.py"]:
        raw = (N / name).read_bytes()
        save(HERE / "preimage" / name, raw)
        rows.append({"source": str(N / name), "local": "preimage/" + name,
                     "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
    receipt = {"cutoff": remote["cutoff"], "files": rows, "hub_mutated": False,
               "private_bundle_read": False, "secret_material_read": False}
    save(HERE / "source-receipt.json", (json.dumps(receipt, indent=2) + "\n").encode())
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
