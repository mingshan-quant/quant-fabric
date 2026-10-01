"""Read-only bounded lineage observation; never dispatch or infer old absence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
PREFIX = 'economic-loop-c01-finite-governed-successor-11-idea-'
TASKS = {PREFIX + '01', PREFIX + '02'}
BUDGET = 8 * 1024 * 1024


def main():
    sources = {}
    for name in ('tasks.jsonl', 'results.jsonl', 'evidence_index.jsonl'):
        path = ROOT / '14_ledgers' / name
        if path.resolve() != path:
            raise ValueError('physical_source')
        before = path.stat()
        start = max(0, before.st_size - BUDGET)
        matches = []
        digest = hashlib.sha256()
        count = 0
        with path.open('rb') as stream:
            stream.seek(start)
            if start and not stream.readline(BUDGET + 1).endswith(b'\n'):
                raise ValueError('no_complete_boundary:' + name)
            covered_start = stream.tell()
            remaining = before.st_size - covered_start
            while remaining:
                line = stream.readline(min(remaining, BUDGET) + 1)
                if len(line) > remaining or not line.endswith(b'\n'):
                    raise ValueError('incomplete_line:' + name)
                remaining -= len(line)
                digest.update(line)
                count += 1
                if not any(task.encode() in line for task in TASKS):
                    continue
                record = json.loads(line)
                matches.append({'raw_sha256': hashlib.sha256(line).hexdigest(), 'record': record})
                if len(matches) > 48:
                    raise ValueError('match_bound:' + name)
        after = path.stat()
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or after.st_size < before.st_size:
            raise ValueError('source_replaced:' + name)
        sources[name] = dict(path=str(path.relative_to(ROOT)), snapshot_end=before.st_size,
            covered_start=covered_start, covered_sha256=digest.hexdigest(), complete_records=count,
            append_during_read=after.st_size > before.st_size,
            coverage='COMPLETE_RECENT_SUFFIX_ONLY', old_absence_not_proved=True, matches=matches)
    value = dict(at_utc=datetime.now(timezone.utc).isoformat(), tasks=sorted(TASKS), sources=sources,
        signing=False, dispatch=False, economic_acceptance=False)
    directory = HERE / 'lineage-observations'
    directory.mkdir(exist_ok=True)
    path = directory / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    summary = {name: [{k: row['record'].get(k) for k in (
        'task_id', 'status', 'event', 'event_type', 'claim_id', 'at', 'timestamp',
        'canonical_commit_seq', 'evidence_id', 'result_id')} for row in source['matches']]
        for name, source in sources.items()}
    print(json.dumps(dict(path=str(path.relative_to(ROOT)), bytes=path.stat().st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), matches=summary), ensure_ascii=False))


if __name__ == '__main__':
    main()
