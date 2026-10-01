"""Bounded, read-only production inspection; writes only a new report snapshot."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sqlite3
import sys
import tarfile
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HUB = BASE / 'r71-integration'
POLICY = 'economic-loop-c01-governed-successor-06'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    out = Path(args.output)
    if out.parent.resolve() != HUB.resolve():
        raise ValueError('report_parent_scope')
    out.mkdir(exist_ok=False)
    captured = []
    missing = []
    total = 0

    def capture(path, parse_json=True):
        nonlocal total
        path = Path(path)
        if not path.exists():
            missing.append(str(path))
            return None
        rel = path.resolve().relative_to(ROOT.resolve())
        if path.is_symlink() or path.suffix not in {'.json', '.txt', '.jsonl', '.raw', '.py', '.md'}:
            raise ValueError('source_type:' + str(path))
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError('source_limit:' + str(path))
        raw = path.read_bytes()
        total += len(raw)
        if total > 9 * 1024 * 1024:
            raise ValueError('aggregate_limit')
        dest = out / 'sources' / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        captured.append({'path': str(path), 'member': str(dest.relative_to(out)),
                         'bytes': len(raw), 'sha256': digest(raw)})
        return json.loads(raw) if path.suffix == '.json' and parse_json else None

    def save(name, value):
        raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()
        (out / name).write_bytes(raw)
        return digest(raw)

    fixed = [
        HUB / 'frozen-material-r4-manifest.json',
        HUB / 'frozen-governance-r4-manifest.json',
        HUB / 'governance-acceptor-r4/acceptor-disposition.json',
        HUB / 'governance-site-r4/window-r4-20260928-c/code-qualification.json',
        HUB / 'governance-site-r4/window-r4-20260928-c/main-final-resolution.json',
        HUB / 'governance-site-r4/main-owner-r4-20260928-c/release.json',
        ROOT / '15_hub_acceptance/5fcde7d9b348fefe43566c5ba92b1843aa56b523887b07329d38dc20624ca1b7.954b80ba311b413f80b3ad25f69b7985.json',
        ROOT / '15_hub_acceptance/3bc8d2b64b5b80dd85c2cca0e000484be172cf18b2da27921f0c540d6a755c05.235fd1ed7c4a4ceda34a55ea4520f387.json',
        ROOT / '14_ledgers/research_development_supply_state.json',
    ]
    for path in fixed:
        capture(path)
    history = HUB / 'observed-history-r5b'
    reviewer = history / 'acceptor-runtime-repaired'
    for relative in ('frozen-manifest.json', 'main-final-resolution.json',
                     'window-01/qualification.json', 'window-01/resumed.json'):
        capture(history / relative)
    capture(HUB / 'governance-site-r4/main-owner-history-r5b-20260928/release.json')
    for name in ('acceptor-p0.json', 'acceptor-p1.json', 'acceptor-p2.json',
                 'acceptor-correction-append.json', 'acceptor-decision.json',
                 'acceptance-signing-result.json', 'acceptor-disposition-and-receipts.json',
                 'invocation.json', 'delegation.json'):
        capture(reviewer / 'remaining-disposition-authorized' / name)
    for name in ('phase1-result.json', 'phase1b-result.json', 'phase1b-result-run1.json',
                 'phase1b-result-run2.json', 'phase2-result.json'):
        capture(reviewer / name, parse_json=False)
    for receipt in reviewer.glob('capture/*/*/receipt.json'):
        capture(receipt)
        for name in ('result.jsonl', 'summary.json', 'stderr.raw'):
            capture(receipt.parent / name, parse_json=False)
    capture(ROOT / '15_hub_acceptance/0690600528babd78603edaa04ab79e2d9d0225c2a2b299a70ac08bc2a6be026b.b40c6d4461064d80851c2f88e91a714e.json')
    delta = HUB / 'deployment-contract-r6'
    for relative in ('frozen-manifest.json', 'main-final-resolution.json',
                     'shadow-03.stdout.json', 'window-01/qualification.json',
                     'window-01/resumed.json', 'window-01/baseline.stdout.json',
                     'window-01/candidate.stdout.json', 'window-01/restored.stdout.json',
                     'window-01/final.stdout.json'):
        capture(delta / relative)
    for acceptor_name in ('acceptor', 'acceptor-disposition-continuation'):
        for path in sorted((delta / acceptor_name).glob('*.json')):
            capture(path, parse_json=False)
        for receipt in (delta / acceptor_name).glob('capture/*/*/receipt.json'):
            capture(receipt)
            for name in ('result.jsonl', 'summary.json', 'stderr.raw'):
                capture(receipt.parent / name, parse_json=False)
    capture(HUB / 'governance-site-r4/main-owner-contract-r6-20260928/release.json')
    r7=HUB/'parentless-publication-r7/delta1'
    for path in sorted(r7.rglob('*')):
        if not path.is_file() or path.is_symlink() or any(p in path.parts for p in ['scratch','__pycache__']):continue
        if path.name.startswith('._') or path.name in ['parent.stdout','parent.stderr']:continue
        if path.suffix in {'.json','.txt','.jsonl','.raw','.py','.md'}:capture(path,parse_json=False)
    capture(HUB/'parentless-publication-r7/baseline.stdout.json')
    capture(HUB/'governance-site-r4/main-owner-parentless-r7-20260928/release.json')
    for name in ['decision.json','receiving.json']:capture(HUB/'governance'/name)
    q = ROOT / '11_packages/research_supply' / POLICY
    policy = capture(q / 'policy.json')
    capture(q / 'publication.json')
    capture(q / 'initial-material.json')
    capture(q / 'registration-intent.json')
    registry_source = ROOT / '09_configs/research_programs_v1.json'
    registration_raw = registry_source.read_bytes()
    registration = json.loads(registration_raw)
    save('allocation-registry-scoped.json', {
        'source': str(registry_source), 'source_sha256': digest(registration_raw),
        'matching_top_level_fields': {k: v for k, v in registration.items()
                                      if POLICY in json.dumps(v)}})
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_development_supply as supply
    histories = {}
    connection=sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
    connection.execute('BEGIN')
    upper=connection.execute('SELECT max(commit_seq) FROM commits').fetchone()[0]
    rounds = sorted(p for p in (q / 'requests').iterdir() if p.is_dir())
    if len(rounds) > policy['budget']['max_proposals']:
        raise ValueError('request_count_exceeds_frozen_policy')
    for directory in rounds:
        request = capture(directory / 'request.json')
        for name in ['decision.json', 'publication.json', 'prepublication-validation.json']:
            capture(directory / name)
        task_id = request['task']['task_id']
        history={}
        for kind in ['tasks','evidence_index']:
            rows=connection.execute('SELECT payload_json,commit_seq FROM outbox WHERE commit_seq>=5161 AND commit_seq<=? AND ledger_path=? ORDER BY commit_seq,ordinal',
                (upper,str(ROOT/'14_ledgers'/str(kind+'.jsonl')))).fetchall()
            history[kind]=[dict(json.loads(v),_v8_commit_seq=seq) for v,seq in rows if json.loads(v).get('task_id')==task_id]
        if not history['tasks'] or history['tasks'][0].get('status')!='pending':raise ValueError('missing_known_enqueue')
        histories[task_id] = history
        for entry in history['evidence_index']:
            name = entry.get('stored_as')
            if not name or Path(name).name != name:
                raise ValueError('evidence_path_binding')
            raw = (ROOT / '03_evidence/inbox' / name).read_bytes()
            if digest(raw) != entry['content_sha256']:
                raise ValueError('evidence_content_changed')
            capture(ROOT / '03_evidence/inbox' / name)
    connection.close()
    save('exact-task-history.json', {'scope':{'known_first_enqueue':5161,'upper_commit':upper,
        'not_full_historical_dedup_or_query_performance_proof':True},'histories':histories})
    registry = json.loads((ROOT / '14_ledgers/canonical_delivery_registry_state.json').read_bytes())
    identities = ['5fcde7d9b348fefe43566c5ba92b1843aa56b523887b07329d38dc20624ca1b7',
                  '3bc8d2b64b5b80dd85c2cca0e000484be172cf18b2da27921f0c540d6a755c05',
                  '0690600528babd78603edaa04ab79e2d9d0225c2a2b299a70ac08bc2a6be026b',
                  '398f34d54f58ff8c2dea3f54ebefa5a3d97ab23c577cd1dc5adeeb2e04b85445',
                  digest((r7/'frozen-manifest.json').read_bytes())]
    items = registry['deliveries']
    if isinstance(items, dict):
        items = list(items.values())
    selected = [row for row in items if any(x in json.dumps(row) for x in identities)]
    for row in selected:
        if row.get('manifest_sha256') == identities[-1] and row.get('acceptance_evidence_path'):
            capture(Path(row['acceptance_evidence_path']))
    save('scoped-registry-readback.json', selected)
    actions = ROOT / '14_ledgers/self_audit_actions.jsonl'
    with actions.open('rb') as stream:
        start = max(0, actions.stat().st_size - 262144)
        stream.seek(start)
        if start:
            stream.readline()
        lines = stream.readlines()
    chosen = []
    for line in lines:
        try:
            entry = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue
        if POLICY in json.dumps(entry) or 'research_development_supply' in json.dumps(entry):
            chosen.append(entry)
    save('natural-observer-tail.json', {'source': str(actions), 'tail_offset': start,
                                       'not_complete_history': True, 'events': chosen[-24:]})
    fs = os.statvfs('/')
    used = (fs.f_blocks - fs.f_bfree) * fs.f_frsize
    available = fs.f_bavail * fs.f_frsize
    services = subprocess.run(['systemctl', 'is-active', 'cloud-hub-api.service',
        'cloud-hub-api-tls.service', 'quant-fabric-self-operating-daemon.service', 'crond.service'],
        capture_output=True, text=True, timeout=10)
    state = {'utc': datetime.now(timezone.utc).isoformat(), 'snapshot_only_not_acceptance': True,
        'policy_id': POLICY, 'sources': captured, 'missing_or_not_yet_created': missing,
        'canonical_history_file': 'exact-task-history.json',
        'disk': {'mount': '/', 'total_bytes': fs.f_blocks * fs.f_frsize, 'used_bytes': used,
                 'available_bytes': available, 'df_percent_unrounded': 100 * used / (used + available),
                 'needed_net_release_for_75_bytes': max(0, used - (used + available) * 3 // 4)},
        'services': {'returncode': services.returncode, 'stdout': services.stdout},
        'economic_evidence_not_inferred_from_proposal': True,
        'captured_bytes': total}
    manifest_hash = save('snapshot.json', state)
    archive = out.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz') as stream:
        stream.add(out, arcname=out.name)
    print(json.dumps({'path': str(out), 'snapshot_sha256': manifest_hash,
        'archive': str(archive), 'archive_bytes': archive.stat().st_size,
        'archive_sha256': digest(archive.read_bytes()), 'disk': state['disk'],
        'source_count': len(captured), 'missing': missing}, separators=(',', ':')))


if __name__ == '__main__':
    main()
