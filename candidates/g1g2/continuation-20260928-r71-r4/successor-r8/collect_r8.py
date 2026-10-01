"""Bounded R8 custody export; no database copies, scheduling or acceptance writes."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import os
import sqlite3
import subprocess
import tarfile

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
TARGET = HUB / 'successor-r8/shadow04'
POLICY = 'economic-loop-c01-governed-successor-07'
out = HUB / ('handoff-r8-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
out.mkdir()
captured, missing = [], []
total = 0


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def capture(p):
    global total
    if not p.exists():
        missing.append(str(p)); return
    assert p.resolve(strict=True) == p and p.is_file() and p.stat().st_size <= 2 * 1024 * 1024
    assert p.suffix not in {'.db', '.sqlite3', '.key', '.env', '.pyc'}
    raw = p.read_bytes()
    assert b'-----BEGIN PRIVATE KEY-----' not in raw and b'-----BEGIN OPENSSH PRIVATE KEY-----' not in raw
    total += len(raw)
    assert total <= 9 * 1024 * 1024
    d = out / 'sources' / p.relative_to(ROOT)
    d.parent.mkdir(parents=True, exist_ok=True); d.write_bytes(raw)
    captured.append(dict(path=str(p), member=str(d.relative_to(out)), bytes=len(raw), sha256=digest(raw)))


for p in sorted(TARGET.rglob('*')):
    if p.is_file() and not any(x in p.parts for x in ('scratch', '__pycache__')) and not p.name.startswith('._'):
        capture(p)
for n in ('owner.json', 'release.json', 'resolution.json'):
    capture(HUB / 'governance-site-r4/main-owner-proposal-r8-20260928' / n)
package = ROOT / '11_packages/research_supply' / POLICY
for p in sorted(package.rglob('*.json')):
    capture(p)
for n in ('research_development_supply_state.json', 'durable_worker_autonomy_orchestrator_state.json'):
    capture(ROOT / '14_ledgers' / n)
rows = json.loads((ROOT / '14_ledgers/canonical_delivery_registry_state.json').read_bytes())['deliveries']
manifest_sha = digest((TARGET / 'frozen-manifest.json').read_bytes())
scoped = [x for x in rows if x.get('manifest_sha256') == manifest_sha]
for row in scoped:
    if row.get('acceptance_evidence_path'):
        capture(Path(row['acceptance_evidence_path']))
db = sqlite3.connect((ROOT / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=3)
db.execute('BEGIN')
upper = db.execute('SELECT max(commit_seq) FROM commits').fetchone()[0]
history = []
for name in ('tasks', 'evidence_index'):
    found = db.execute('SELECT payload_json,commit_seq FROM outbox WHERE commit_seq>=5161 AND commit_seq<=? AND ledger_path=? ORDER BY commit_seq,ordinal LIMIT 10000',
        (upper, str(ROOT / '14_ledgers' / (name + '.jsonl')))).fetchall()
    assert len(found) < 10000
    for raw, seq in found:
        value = json.loads(raw)
        if not str(value.get('task_id', '')).startswith(POLICY + '-'):
            continue
        history.append(dict(kind=name, commit_seq=seq, value=value))
        if name == 'evidence_index':
            stored = value['stored_as']; assert Path(stored).name == stored
            p = ROOT / '03_evidence/inbox' / stored
            assert digest(p.read_bytes()) == value['content_sha256']
            if not any(x['path'] == str(p) for x in captured): capture(p)
db.close()
fs = os.statvfs('/')
used = (fs.f_blocks - fs.f_bfree) * fs.f_frsize
available = fs.f_bavail * fs.f_frsize
summary = dict(utc=datetime.now(timezone.utc).isoformat(), snapshot_only_not_acceptance=True,
    sources=captured, missing=missing, captured_bytes=total, registry=scoped,
    history_scope=dict(lower_commit=5161, upper_commit=upper, policy=POLICY), history=history,
    economic_result_not_inferred_from_proposal=True,
    disk=dict(mount='/', total_bytes=fs.f_blocks * fs.f_frsize, used_bytes=used,
        available_bytes=available, df_percent_unrounded=100 * used / (used + available),
        needed_net_release_for_75_bytes=max(0, used - (used + available) * 3 // 4)))
(out / 'snapshot.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
archive = out.with_suffix('.tar.gz')
with tarfile.open(archive, 'x:gz') as t:
    t.add(out, arcname=out.name)
print(json.dumps(dict(path=str(out), archive=str(archive), bytes=archive.stat().st_size,
    sha256=digest(archive.read_bytes()), sources=len(captured), missing=missing, disk=summary['disk'])))
