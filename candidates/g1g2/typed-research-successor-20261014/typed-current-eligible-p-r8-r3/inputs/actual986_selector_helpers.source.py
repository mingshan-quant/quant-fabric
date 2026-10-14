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

def read_jsonl(filepath: Path, limit: int = 500) -> list[dict]:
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

def task_ledger_records(include_legacy: bool | None = None) -> list[dict]:
    """Read the canonical task ledger, with opt-in legacy recovery support."""
    if include_legacy is None:
        include_legacy = READ_LEGACY_TASKS
    records: list[dict] = []
    paths = [LEGACY_TASKS_LEDGER, TASKS_LEDGER] if include_legacy else [TASKS_LEDGER]
    for path in paths:
        for record in read_jsonl(path, limit=0):
            records.append(record)
    return records

def latest_task_states() -> dict[str, dict]:
    """Rebuild latest task state from the canonical append-only task ledger."""
    states: dict[str, dict] = {}
    for record in task_ledger_records():
        task_id = record.get("task_id")
        if task_id:
            states[task_id] = record
    return states

def task_matches_worker(task: dict, node_id: str) -> bool:
    target = task.get("target_node") or task.get("params", {}).get("target_node")
    return not target or target == node_id

def parse_iso(value: str):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None
