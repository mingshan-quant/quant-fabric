"""Read-only source acquisition; all writes remain in this challenger directory."""
import hashlib
import json
import shutil
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
FILES = [
    "worker-candidate/qf_research_cashflow.py",
    "worker-transport/local_worker_client.py",
    "candidate/development_economic_interpretation.py",
    "candidate/evidence_index_bnb_min_backtest_absorber.py",
    "candidate/research_program_controller.py",
    "candidate/research_program_recovery.py",
    "source/research_identity_v7.py",
]
manifest = {"captured_at": datetime.now(timezone.utc).isoformat(), "scope": "component challenge only; no finalAcceptance", "files": []}
for name in FILES:
    src = BASE / name
    dst = HERE / "snapshot" / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    manifest["files"].append({"path": name, "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(), "bytes": dst.stat().st_size})
(HERE / "source_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
official = HERE / "official"
official.mkdir(exist_ok=True)
refs = []
for name in ["freqtrade/persistence/trade_model.py", "freqtrade/exchange/exchange.py", "freqtrade/optimize/optimize_reports/optimize_reports.py", "freqtrade/data/btanalysis/bt_fileutils.py", "freqtrade/optimize/backtesting.py", "freqtrade/constants.py"]:
    url = "https://raw.githubusercontent.com/freqtrade/freqtrade/2026.8/" + name
    try:
        raw = urllib.request.urlopen(url, timeout=25).read()
        dst = official / Path(name).name
        dst.write_bytes(raw)
        refs.append({"url": url, "file": str(dst.relative_to(HERE)), "sha256": hashlib.sha256(raw).hexdigest()})
    except Exception as exc:
        refs.append({"url": url, "error": type(exc).__name__})
(HERE / "official_sources.json").write_text(json.dumps(refs, indent=2) + "\n")
print(json.dumps({"snapshot": manifest, "official": refs}, indent=2))
