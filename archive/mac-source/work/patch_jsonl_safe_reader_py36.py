from pathlib import Path
import datetime
import difflib
import hashlib
import json

ROOT = Path("/opt/quant-fabric")
reader = ROOT / "10_scripts" / "jsonl_safe_reader.py"
backup = Path(sorted((ROOT / "08_backups").glob("codex_grand_leap_rework_b14_20260710_*"))[-1])
pre = backup / "preimage"
diffs = backup / "diffs"

pre_copy = pre / "10_scripts__jsonl_safe_reader.py"
if not pre_copy.exists():
    pre_copy.write_text(reader.read_text(encoding="utf-8"), encoding="utf-8")

old = reader.read_text(encoding="utf-8")
text = old
text = text.replace("from __future__ import annotations\n\n", "")
text = text.replace("from typing import Any\n", "from typing import Any, Dict, List, Optional, Union\n")
text = text.replace("def quarantine_index_path(path: str | Path) -> Path:", "def quarantine_index_path(path: Union[str, Path]) -> Path:")
text = text.replace("def load_quarantine_index(path: str | Path) -> dict[str, dict[str, Any]]:", "def load_quarantine_index(path: Union[str, Path]) -> Dict[str, Dict[str, Any]]:")
text = text.replace("    quarantined: dict[str, dict[str, Any]] = {}", "    quarantined = {}  # type: Dict[str, Dict[str, Any]]")
text = text.replace("    path: str | Path,", "    path: Union[str, Path],")
text = text.replace("    path: str | Path,\n", "    path: Union[str, Path],\n")
text = text.replace("    path: str | Path,", "    path: Union[str, Path],")
text = text.replace("    limit: int | None = 5000,", "    limit: Optional[int] = 5000,")
text = text.replace("    limit: int | None = None,", "    limit: Optional[int] = None,")
text = text.replace(") -> dict[str, list[Any]]:", ") -> Dict[str, List[Any]]:")
text = text.replace("    result: dict[str, list[Any]] = {", "    result = {  # type: Dict[str, List[Any]]\n")
text = text.replace("    errors: list[dict[str, Any]],", "    errors: List[Dict[str, Any]],")
text = text.replace(") -> dict[str, Any]:", ") -> Dict[str, Any]:")
text = text.replace("    by_digest: dict[str, dict[str, Any]] = {}", "    by_digest = {}  # type: Dict[str, Dict[str, Any]]")

if text == old:
    raise RuntimeError("jsonl_safe_reader py36 patch made no change")
reader.write_text(text, encoding="utf-8")
(diffs / "jsonl_safe_reader_py36_compat.diff").write_text(
    "".join(
        difflib.unified_diff(
            old.splitlines(True),
            text.splitlines(True),
            fromfile=str(reader) + ".before_py36",
            tofile=str(reader) + ".after_py36",
        )
    ),
    encoding="utf-8",
)

def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

manifest = ROOT / "04_reports" / "codex_grand_leap_rework_b14_manifest_20260710.json"
man = json.loads(manifest.read_text(encoding="utf-8"))
man["jsonl_safe_reader_py36_compat"] = True
man["jsonl_safe_reader_hash"] = sha(reader)
man["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
changed = man.setdefault("changed_files", [])
if str(reader) not in changed:
    changed.append(str(reader))
manifest.write_text(json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps({"jsonl_safe_reader_hash": sha(reader), "backup": str(backup)}, indent=2))
