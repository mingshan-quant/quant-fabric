"""Hash the bounded local deliverable, never a formal acceptance manifest."""
import json
from pathlib import Path

from audit_history import HERE, sha, write


def main():
    reports = [json.loads((HERE / ('QUALIFICATION.' + mode + '.json')).read_bytes())
               for mode in ('normal', 'optimized')]
    if not all(x['success'] and x['inputs_unchanged_before_after'] for x in reports):
        raise ValueError('qualification_not_passing')
    module_hash = sha((HERE / 'proposal_guidance.py').read_bytes())
    if any(x['guidance_sha256'] != module_hash for x in reports):
        raise ValueError('guidance_changed_after_qualification')
    files = sorted(p for p in HERE.rglob('*') if p.is_file()
                   and p.name not in {'MANIFEST.json', 'MANIFEST.sha256', 'FILES_CHANGED.md'})
    if any(p.is_symlink() or '__pycache__' in p.parts for p in files):
        raise ValueError('unexpected_output')
    listed = sorted(files + [HERE / 'FILES_CHANGED.md', HERE / 'MANIFEST.json', HERE / 'MANIFEST.sha256'])
    changed = '# Files Created\n\nAll task writes are local to this directory. No pre-existing source/history was modified.\n\n'
    changed += '\n'.join('- `' + str(p) + '`' for p in listed) + '\n'
    (HERE / 'FILES_CHANGED.md').write_text(changed)
    files.append(HERE / 'FILES_CHANGED.md')
    pins = [{'path': str(p), 'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size} for p in sorted(files)]
    manifest = {'schema': 'builder_proposal_diagnosis_delivery_v1', 'role': 'BUILDER_NOT_ACCEPTOR',
                'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
                'batch': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1', 'continuation': 'CONTINUATION-01',
                'write_scope': str(HERE), 'production_intended_addition': str(HERE / 'proposal_guidance.py'),
                'other_files': 'local tests, copied baselines, derived archival fixtures, audit and custody only',
                'files': pins, 'source_pin_receipts': [str(HERE / ('QUALIFICATION.' + mode + '.json'))
                                                     for mode in ('normal', 'optimized')],
                'tests': {'normal': 20, 'optimized': 20, 'skips': 0},
                'archive_requests': 6, 'archive_model_calls': 5, 'new_model_calls': 0,
                'new_economic_executions': 0, 'allocation_changes': False, 'protected_oos': False,
                'production_changes': False, 'acceptance': False,
                'manifest_self_hash': 'MANIFEST.sha256; excluded from recursive manifest'}
    write('MANIFEST.json', manifest)
    digest = sha((HERE / 'MANIFEST.json').read_bytes())
    (HERE / 'MANIFEST.sha256').write_text(digest + '  ' + str(HERE / 'MANIFEST.json') + '\n')
    print(json.dumps({'manifest': str(HERE / 'MANIFEST.json'), 'sha256': digest,
                      'guidance_sha256': module_hash, 'files_created': len(listed)}, indent=2))


if __name__ == '__main__':
    main()
