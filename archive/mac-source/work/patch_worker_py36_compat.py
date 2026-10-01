from pathlib import Path
import datetime
import difflib
import hashlib
import json
import zipfile

ROOT = Path("/opt/quant-fabric")
PKG = ROOT / "11_packages"
BACKUPS = ROOT / "08_backups"

backup = Path(sorted(BACKUPS.glob("codex_grand_leap_rework_b14_20260710_*"))[-1])
diffs = backup / "diffs"
paths = [
    PKG / "local-worker-client_windows_v1" / "local_worker_client.py",
    PKG / "local-worker-client_v1" / "local_worker_client.py",
    PKG / "local-worker-client_v1_1" / "local_worker_client.py",
]

OLD = '''        entry_variance_by_timeframe = {
            timeframe: (
                max(valid_values) - min(valid_values)
                if (
                    valid_values := [
                        value for value in values.values()
                        if value is not None
                    ]
                )
                else None
            )
            for timeframe, values in entry_count_by_timeframe.items()
        }
        entry_probe_present = len(
            {value for value in buy_rsi_by_variant.values() if value is not None}
        ) > 1 or len(set(entry_mode_by_variant.values())) > 1
        entry_parameter_effective = bool(
            entry_probe_present
            and any(
                value is not None and value > 0
                for value in entry_variance_by_timeframe.values()
            )
        )
        entry_effectiveness = {
            "probe_version": "entry_signal_parameter_effectiveness_v1",
            "entry_probe_present": entry_probe_present,
            "entry_parameter_effective": entry_parameter_effective,
            "entry_count_by_variant": entry_count_by_variant,
            "entry_count_by_timeframe": entry_count_by_timeframe,
            "entry_count_variance": (
                max(valid_entry_counts) - min(valid_entry_counts)
                if (
                    valid_entry_counts := [
                        value for value in entry_count_by_variant.values()
                        if value is not None
                    ]
                )
                else None
            ),
'''

NEW = '''        entry_variance_by_timeframe = {}
        for timeframe, values in entry_count_by_timeframe.items():
            valid_values = [
                value for value in values.values()
                if value is not None
            ]
            entry_variance_by_timeframe[timeframe] = (
                max(valid_values) - min(valid_values)
                if valid_values
                else None
            )
        entry_probe_present = len(
            {value for value in buy_rsi_by_variant.values() if value is not None}
        ) > 1 or len(set(entry_mode_by_variant.values())) > 1
        entry_parameter_effective = bool(
            entry_probe_present
            and any(
                value is not None and value > 0
                for value in entry_variance_by_timeframe.values()
            )
        )
        valid_entry_counts = [
            value for value in entry_count_by_variant.values()
            if value is not None
        ]
        entry_effectiveness = {
            "probe_version": "entry_signal_parameter_effectiveness_v1",
            "entry_probe_present": entry_probe_present,
            "entry_parameter_effective": entry_parameter_effective,
            "entry_count_by_variant": entry_count_by_variant,
            "entry_count_by_timeframe": entry_count_by_timeframe,
            "entry_count_variance": (
                max(valid_entry_counts) - min(valid_entry_counts)
                if valid_entry_counts
                else None
            ),
'''


def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


for p in paths:
    old_text = p.read_text(encoding="utf-8")
    if OLD not in old_text:
        raise RuntimeError("missing py36 compat block in " + str(p))
    new_text = old_text.replace(OLD, NEW, 1)
    p.write_text(new_text, encoding="utf-8")
    (diffs / (p.parent.name + "__py36_walrus_compat.diff")).write_text(
        "".join(
            difflib.unified_diff(
                old_text.splitlines(True),
                new_text.splitlines(True),
                fromfile=str(p) + ".before_walrus",
                tofile=str(p) + ".after_walrus",
            )
        ),
        encoding="utf-8",
    )

zip_path = PKG / "local-worker-client_windows_v1.zip"
base = PKG / "local-worker-client_windows_v1"
with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for f in sorted(base.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            zf.write(str(f), str(f.relative_to(base)))

manifest = PKG / "local-worker-client_windows_v1_manifest.json"
man = json.loads(manifest.read_text(encoding="utf-8"))
man["source_hash"] = sha(paths[0])
man["package_hash"] = sha(zip_path)
man["zip_sha256"] = sha(zip_path)
man["py36_walrus_compat_cleanup"] = True
man["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
manifest.write_text(json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")

print(json.dumps({
    "source_hash": man["source_hash"],
    "package_hash": man["package_hash"],
    "backup": str(backup),
}, indent=2))
