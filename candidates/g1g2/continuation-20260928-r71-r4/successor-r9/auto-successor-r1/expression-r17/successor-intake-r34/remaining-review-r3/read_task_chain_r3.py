"""Read complete bounded recent records for the exact successor-11 task."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
TASK = 'economic-loop-c01-finite-governed-successor-11-idea-01'
BUDGET = 8 * 1024 * 1024

def main():
    observed = {}
    for name in ('tasks.jsonl', 'results.jsonl', 'evidence_index.jsonl'):
        path = ROOT / '14_ledgers' / name
        if path.resolve() != path:
            raise ValueError('chain:physical_path')
        before = path.stat()
        start = max(0, before.st_size - BUDGET)
        records, matches = 0, []
        with path.open('rb') as stream:
            stream.seek(start)
            if start:
                # Only a complete suffix is covered; old absence is never inferred.
                partial = stream.readline(BUDGET + 1)
                if not partial.endswith(b'\n'):
                    raise ValueError('chain:no_complete_boundary:' + name)
            covered_start = stream.tell()
            remaining = before.st_size - covered_start
            digest = hashlib.sha256()
            while remaining:
                line = stream.readline(min(remaining, BUDGET) + 1)
                if len(line) > remaining or not line.endswith(b'\n'):
                    raise ValueError('chain:incomplete_or_oversize_line:' + name)
                remaining -= len(line)
                digest.update(line)
                records += 1
                if TASK.encode() not in line:
                    continue
                value = json.loads(line)
                # Keep the original matching record; projections are not acceptance.
                matches.append(dict(raw_sha256=hashlib.sha256(line).hexdigest(), record=value))
                if len(matches) > 24:
                    raise ValueError('chain:match_bound')
        after = path.stat()
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or after.st_size < before.st_size:
            raise ValueError('chain:source_replaced')
        observed[name] = dict(path=str(path.relative_to(ROOT)), snapshot_end=before.st_size,
            covered_start=covered_start, covered_sha256=digest.hexdigest(), complete_records=records,
            append_during_read=after.st_size > before.st_size, coverage='COMPLETE_RECENT_SUFFIX_ONLY',
            old_absence_not_proved=True, matches=matches)
    value = dict(at_utc=datetime.now(timezone.utc).isoformat(), task_id=TASK,
                 sources=observed, signing=False, dispatch=False, economic_acceptance=False)
    out = HERE / 'task-observations'
    out.mkdir(exist_ok=True)
    path = out / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    summary = {}
    for name, source in observed.items():
        summary[name] = [{k: match['record'].get(k) for k in (
            'task_id', 'status', 'event', 'event_type', 'action', 'claim_id', 'at', 'timestamp',
            'canonical_commit_seq', 'commit_seq', 'evidence_id', 'result_id')} for match in source['matches']]
    print(json.dumps(dict(path=str(path.relative_to(ROOT)),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), matches=summary), ensure_ascii=False))

if __name__ == '__main__':
    main()
