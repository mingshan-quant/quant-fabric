import hashlib
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

assert not (HERE / "PIN.json").exists(), "Never overwrite a round2 pin"
names = ["worker-v105/" + name for name in ["local_worker_client.py", "qf_research_cashflow.py", "qf_original_export_recovery.py", "qf_original_export_audit.py", "RECOVERY_API.md", "CAS_RECEIPT.json", "local-worker-client_windows_v1_v105.zip", "local-worker-client_windows_v1_v105_manifest.json"]]
names += ["candidate/" + name for name in ["development_economic_interpretation.py", "evidence_index_bnb_min_backtest_absorber.py"]]
names += ["economic-audit/candidate/f2-f3/HANDOFF.md"]
rows = []
for name in names:
    src, dst = BASE / name, HERE / "snapshot" / name
    before = sha(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    after = sha(src)
    assert before == after == sha(dst), (name, "concurrent modification")
    rows.append({"path": name, "sha256": before})
for name in ["qf_freqtrade_offline_metadata.py", "qf_freqtrade_offline_launcher.py"]:
    path = BASE / "worker-transport/local-worker-client_windows_v1_v104.zip"
    assert sha(path) == "40f2b67e46bcb7fa153d4604289e56fa76bea060c99fc426aa794a4622bad39f"
    with zipfile.ZipFile(path) as z:
        candidates = [i for i in z.namelist() if i.rsplit("/", 1)[-1] == name]
        assert len(candidates) == 1
        raw = z.read(candidates[0])
    dst = HERE / "original-v104" / name
    dst.parent.mkdir(exist_ok=True)
    dst.write_bytes(raw)
    rows.append({"path": "original-v104/" + name, "sha256": sha(dst), "source": "hash-pinned v104 ZIP"})
receipt = json.loads((HERE / "snapshot/worker-v105/CAS_RECEIPT.json").read_text())
assert receipt["source_sha256"] == "6695121dbbab8c003b65863cf743468df88bfbf8da758a642f0b731942e8ab61"
assert receipt["package_sha256"] == sha(HERE / "snapshot/worker-v105/local-worker-client_windows_v1_v105.zip")
for name, expected in receipt["changed_source_sha256"].items():
    assert sha(HERE / "snapshot/worker-v105" / name) == expected
pin = {"time": datetime.now(timezone.utc).isoformat(), "files": rows, "receipt": receipt,
       "release_pin_acknowledged": False, "user_package_prefix_mismatch": not receipt["package_sha256"].startswith("d689")}
(HERE / "PIN.json").write_text(json.dumps(pin, indent=2) + "\n")
print(json.dumps(pin, indent=2))
