#!/usr/bin/env python3
"""Prepare exact candidate custody and a review-only manifest, never deploy."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

METADATA = '00f6094acbde151f476a4598955020bd6d470785'
PREFIX = 'candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r2'
DEFINITION_SHA = 'a3adb6629b647aebbd453e151fbee76aba502cf96ff19d1f70002a43b5bd305c'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repository', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--remote-base', required=True)
    args = parser.parse_args()
    repo = Path(args.repository)
    out = Path(args.output)
    out.mkdir(exist_ok=True)
    def blob(commit, path):
        return subprocess.check_output(['git', 'show', commit + ':' + path], cwd=repo)
    raw = blob(METADATA, PREFIX + '/runtime-custody-definition-r2-20261003.json')
    assert sha(raw) == DEFINITION_SHA
    definition = json.loads(raw)
    assert definition['task_id'] == 'source24-transport-qualified-r2-20261003'
    assert definition['file_count'] == 19 and definition['total_bytes'] == 270173
    assert definition['production_execution'] is False
    members = []
    signed_rows = []
    for row in definition['files']:
        body = blob(definition['commit'], row['path'])
        assert body == blob(METADATA, row['path'])
        assert len(body) == row['size_bytes'] and sha(body) == row['sha256']
        target = definition['proposed_hub_mapping'][row['path']]
        assert target.startswith('04_reports/') and '..' not in Path(target).parts
        members.append((target, body))
        signed_rows.append(dict(path=target, bytes=len(body), sha256=sha(body)))
    assert sum(len(body) for _, body in members) == 270173
    assert len({path for path, _ in members}) == 19
    for path, pin in definition['existing_shared_dependencies']['code'].items():
        signed_rows.append(dict(path=path, sha256=pin, existing_shared_dependency=True))
    support = []
    for path in definition['review_and_construction_references']['files']:
        body = blob(definition['commit'], path)
        name = Path(path).name
        (out / name).write_bytes(body)
        support.append(dict(path=args.remote_base + '/' + name, sha256=sha(body), bytes=len(body)))
    (out / 'custody-definition.json').write_bytes(raw)
    with tarfile.open(out / 'runtime-candidate.tar', 'w') as archive:
        for path, body in members:
            info = tarfile.TarInfo(path)
            info.size = len(body)
            info.mode = 0o644
            info.mtime = 0
            archive.addfile(info, io.BytesIO(body))
    manifest = dict(schema_version='source24_r2_mapping_review_v1',
        manifest_id='source24-r2-mapping-review-20261003-r1',
        scope='SOURCE24_R2_MAPPING_REVIEW_ONLY', registry_role='CURRENT_FROZEN_DELIVERY',
        active_root_sha256='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
        construction_started_at=datetime.now(timezone.utc).isoformat(),
        construction_time_semantics='THIS_REVIEW_MANIFEST_ASSEMBLY_NOT_FIRST_CODE_EDIT',
        frozen_review_criteria_required=True, engineering_value_gate_required=False,
        repository='aba415319ming/quant-fabric', repository_id=1400728485,
        metadata_commit=METADATA, source_commit=definition['commit'], source_tree=definition['tree'],
        custody_task_id=definition['task_id'], custody_definition_sha256=DEFINITION_SHA,
        files=signed_rows, support_references=support,
        production_execution=False, candidate_materialization_only=True,
        qualification_scope_not_granted='SOURCE24_INITIAL_TRANSPORT_V2_HELD_CODE_SWITCH',
        deployment=False, resource_grant=False, request002_release=False,
        new_research_allocation=False, economic_evidence=False,
        old_consumption_and_rejections_retained=True)
    (out / 'manifest.json').write_bytes(encoded(manifest))
    receipt = dict(status='LOCAL_EXACT_CANDIDATE_VERIFIED_NOT_HUB_ACCEPTANCE',
        definition_sha256=sha(raw), source_commit=definition['commit'], metadata_commit=METADATA,
        file_count=19, total_bytes=270173, existing_dependencies=8,
        manifest_sha256=sha(encoded(manifest)), archive_sha256=sha((out/'runtime-candidate.tar').read_bytes()),
        runtime_rows=signed_rows, independent_acceptance=False, deployment=False)
    (out / 'local-verification.json').write_bytes(encoded(receipt))
    print(json.dumps({key: value for key, value in receipt.items() if key != 'runtime_rows'}))


if __name__ == '__main__':
    main()
