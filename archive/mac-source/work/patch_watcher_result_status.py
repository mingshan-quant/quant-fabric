from pathlib import Path
import datetime
import difflib
import json

ROOT = Path("/opt/quant-fabric")
w = ROOT / "10_scripts" / "fee_sensitivity_research_watcher.py"
backup = Path(sorted((ROOT / "08_backups").glob("codex_grand_leap_rework_b14_20260710_*"))[-1])
diffp = backup / "diffs" / "fee_sensitivity_research_watcher_result_status_effective.diff"

old = w.read_text(encoding="utf-8")
text = old.replace(
    '''    if samples and not counts and all(row.get("status_ok") for row in samples):
        result_status = "success"
''',
    '''    if sample_status and not counts and all(row.get("status_ok") for row in sample_status):
        result_status = "success"
''',
    1,
)
if text == old:
    raise RuntimeError("watcher result_status replacement did not match")
w.write_text(text, encoding="utf-8")
diffp.write_text(
    "".join(
        difflib.unified_diff(
            old.splitlines(True),
            text.splitlines(True),
            fromfile=str(w) + ".before_status",
            tofile=str(w) + ".after_status",
        )
    ),
    encoding="utf-8",
)
manifest = ROOT / "11_packages" / "local-worker-client_windows_v1_manifest.json"
man = json.loads(manifest.read_text(encoding="utf-8"))
man["watcher_effective_result_status"] = True
man["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
manifest.write_text(json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
print(str(diffp))
