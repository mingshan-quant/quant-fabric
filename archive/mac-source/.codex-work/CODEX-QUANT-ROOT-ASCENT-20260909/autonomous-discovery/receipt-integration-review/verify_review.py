#!/usr/bin/env python3
"""Freeze test and record verification; never run the native model or data audit."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
AUTO = BASE.parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    recorded = json.loads((BASE/'RECORDS.json').read_text())
    assert len(recorded['records']) == 19
    for name, expected in recorded['records'].items():
        assert sha(BASE/'records'/name) == expected['sha256']
    tests = {}
    for path, expected in ((BASE/'test_receipt_boundaries.py', 7),
                           (AUTO/'capacity-followup/test_capacity_route.py', 52)):
        result = subprocess.run([sys.executable, str(path)], cwd=BASE,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, timeout=120)
        (BASE/(path.stem+'.log')).write_text(result.stdout)
        count = re.search(r'Ran (\d+) tests', result.stdout)
        assert result.returncode == 0 and count and int(count.group(1)) == expected, result.stdout
        tests[path.name] = {'status': 'PASS', 'tests': expected, 'fixture_only': True}
    previous = []
    for directory, manifest in ((AUTO, 'release/SHA256SUMS'),
                               (AUTO, 'handoff-20260909-0925/SHA256SUMS'),
                               (AUTO/'capacity-followup', 'SHA256SUMS'),
                               (AUTO/'integration-manifest', 'SHA256SUMS')):
        result = subprocess.run(['shasum', '-a', '256', '-c', manifest, '--quiet'],
                                cwd=directory, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stdout+result.stderr
        previous.append(str(directory.relative_to(AUTO)/manifest))
    main_files = {name: sha(AUTO.parent/'candidate'/name) for name in
                  ('original_export_consumer.py', 'original_export_custody.py', 'research_program_controller.py')}
    evidence = {'status': 'STAGED_REVIEW_COMPLETE_NOT_INDEPENDENT_ACCEPTANCE', 'tests': tests,
        'frozen_structural_records_hash_verified': 19, 'previous_deliveries_unchanged': previous,
        'Main_source_observations_not_pins': main_files,
        'authority_determination': 'DERIVATION_WITHIN_OWNER_DELEGATION_ALLOWED_NOT_SELF_ACCEPTANCE',
        'data_review_status': 'NOT_PERFORMED_STRUCTURAL_MANIFEST_ONLY',
        'blockers': ['v6_time_contract_not_direct_new_DSL_scope', 'v6_warmup_outside_DSL_publication_window',
                     'controller_not_reviewed_or_final_pinned', 'actual_reviewable_snapshot_not_proven_here'],
        'issued_authority_receipts': 0, 'issued_data_PASS_receipts': 0, 'offline_profile_grants': 0,
        'Main_writes': 0, 'Hub_writes': 0, 'actual_model_calls': 0, 'data_rows_read': 0,
        'outcome_bodies_read': 0, 'policy_changes': 0}
    (BASE/'VERIFICATION.json').write_text(json.dumps(evidence, indent=2, sort_keys=True)+'\n')
    files = sorted(p for p in BASE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                   and p.name not in {'SHA256SUMS', 'REVIEW_ID.json'})
    sums = ''.join(f'{sha(p)}  {p.relative_to(BASE)}\n' for p in files)
    (BASE/'SHA256SUMS').write_text(sums)
    identity = {'status': evidence['status'], 'manifest_sha256': sha(BASE/'SHA256SUMS'),
                'files': len(files), 'review_sha256': sha(BASE/'REVIEW.md'), 'tests': [7, 52]}
    (BASE/'REVIEW_ID.json').write_text(json.dumps(identity, indent=2, sort_keys=True)+'\n')
    print(json.dumps(identity, indent=2))


if __name__ == '__main__':
    main()
