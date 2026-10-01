from pathlib import Path
import datetime
import difflib
import hashlib
import json
import shutil

ROOT = Path("/opt/quant-fabric")
main = ROOT / "06_services" / "cloud-hub-api" / "main.py"
backup = Path(sorted((ROOT / "08_backups").glob("codex_grand_leap_rework_b14_20260710_*"))[-1])
pre = backup / "preimage"
diffs = backup / "diffs"

pre_copy = pre / "06_services__cloud-hub-api__main.py"
if not pre_copy.exists():
    shutil.copy2(str(main), str(pre_copy))

old = main.read_text(encoding="utf-8")
insert_after = '''def append_jsonl(filepath: Path, record: dict):
'''
helper = '''_QUARANTINE_DIGEST_CACHE: dict[str, tuple[tuple[int, int], set[str]]] = {}


def quarantine_index_path(filepath: Path) -> Path:
    stem = filepath.name[:-6] if filepath.name.endswith(".jsonl") else filepath.stem
    return filepath.with_name(f"{stem}_quarantine_index.json")


def quarantine_digests(filepath: Path) -> set[str]:
    index_path = quarantine_index_path(filepath)
    if not index_path.exists():
        return set()
    try:
        stat = index_path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        cached = _QUARANTINE_DIGEST_CACHE.get(str(index_path))
        if cached and cached[0] == key:
            return cached[1]
        document = json.loads(index_path.read_text(encoding="utf-8"))
        digests = {
            str(item.get("line_sha256") or "").strip()
            for item in document.get("quarantined_lines", [])
            if isinstance(item, dict) and item.get("line_sha256")
        }
        _QUARANTINE_DIGEST_CACHE[str(index_path)] = (key, digests)
        return digests
    except Exception:
        return set()


'''
if helper.strip() not in old:
    idx = old.find(insert_after)
    if idx < 0:
        raise RuntimeError("append_jsonl anchor missing")
    old = old[:idx] + helper + old[idx:]

old_block = '''def read_jsonl(filepath: Path, limit: int = 500) -> list[dict]:
    if not filepath.exists():
        return []
    records = []
    with open(filepath, encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
                if isinstance(record, str):
                    record = json.loads(record)
                if not isinstance(record, dict):
                    api_logger.warning("Skipping non-object JSONL row %s:%s", filepath, line_no)
                    continue
                records.append(record)
            except json.JSONDecodeError as exc:
                api_logger.warning("Skipping malformed JSONL row %s:%s: %s", filepath, line_no, exc)
                continue
            if limit and limit > 0 and len(records) >= limit:
                break
    return records
'''
new_block = '''def read_jsonl(filepath: Path, limit: int = 500) -> list[dict]:
    if not filepath.exists():
        return []
    records = []
    quarantined = quarantine_digests(filepath)
    with open(filepath, encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            line_sha = hashlib.sha256(line.encode("utf-8")).hexdigest()
            if line_sha in quarantined:
                continue
            try:
                record = json.loads(line)
                if isinstance(record, str):
                    record = json.loads(record)
                if not isinstance(record, dict):
                    api_logger.warning("Skipping non-object JSONL row %s:%s", filepath, line_no)
                    continue
                records.append(record)
            except json.JSONDecodeError as exc:
                api_logger.warning("Skipping malformed JSONL row %s:%s: %s", filepath, line_no, exc)
                continue
            if limit and limit > 0 and len(records) >= limit:
                break
    return records
'''
if old_block not in old:
    raise RuntimeError("read_jsonl block missing")
text = old.replace(old_block, new_block, 1)

old_tail = '''    records: list[dict] = []
    for raw in lines:
        try:
            record = json.loads(raw.decode("utf-8", errors="replace"))
            if isinstance(record, str):
                record = json.loads(record)
            if isinstance(record, dict):
                records.append(record)
        except Exception:
            continue
    return records
'''
new_tail = '''    records: list[dict] = []
    quarantined = quarantine_digests(filepath)
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if hashlib.sha256(stripped).hexdigest() in quarantined:
            continue
        try:
            record = json.loads(stripped.decode("utf-8", errors="replace"))
            if isinstance(record, str):
                record = json.loads(record)
            if isinstance(record, dict):
                records.append(record)
        except Exception:
            continue
    return records
'''
if old_tail not in text:
    raise RuntimeError("read_jsonl_tail block missing")
text = text.replace(old_tail, new_tail, 1)

main.write_text(text, encoding="utf-8")
(diffs / "cloud_hub_api_quarantine_reader.diff").write_text(
    "".join(
        difflib.unified_diff(
            old.splitlines(True),
            text.splitlines(True),
            fromfile=str(main) + ".before_quarantine_reader",
            tofile=str(main) + ".after_quarantine_reader",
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
man["cloud_hub_api_quarantine_reader"] = True
man["cloud_hub_api_main_hash"] = sha(main)
man["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
changed = man.setdefault("changed_files", [])
if str(main) not in changed:
    changed.append(str(main))
manifest.write_text(json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps({"cloud_hub_api_main_hash": sha(main), "backup": str(backup)}, indent=2))
