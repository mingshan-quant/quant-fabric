#!/usr/bin/env python3
"""Run the pinned staged code in Hub memory, returning only sanitized status.

Dedicated SSH, fixed host identity, bounded reads. Never install or write on Hub.
--refresh-local-publication updates only this owned, already designated pair.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

import observer_knowledge_projection as projection
from publication_contract import ContractError, digest, write_json

HERE = Path(__file__).resolve().parent
STAGE = HERE / 'hub_stage'
SSH = ['ssh', '-F', '/dev/null', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
       '-o', 'IdentityAgent=none', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8',
       '-i', '/Users/dengmingshan/.ssh/aliyun_cloud_hub_01', 'root@47.239.19.85',
       '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -']
NAMES = [('qf_knowledge_publication', 'qf_knowledge_publication/__init__.py'),
         ('qf_knowledge_publication.contract', 'qf_knowledge_publication/contract.py'),
         ('qf_knowledge_publication.reader', 'qf_knowledge_publication/reader.py'),
         ('qf_knowledge_publication.native_backend', 'qf_knowledge_publication/native_backend.py'),
         ('qf_knowledge_publication.publisher', 'qf_knowledge_publication/publisher.py'),
         ('observer_knowledge_projection', 'observer_knowledge_projection.py')]

PROBE = '''
import hashlib, datetime
from pathlib import Path
from qf_knowledge_publication.reader import identity
from qf_knowledge_publication import native_backend as native
from qf_knowledge_publication.publisher import NativePublicationDrive
import observer_knowledge_projection as k
identity()
root = k.ROOT
source = k.project_status()
paths = [k.REGISTRY_REL, k.STATE_REL, k.RELEASE_REL,
         '10_scripts/observer_candidate_bridge.py',
         '10_scripts/research_program_controller.py',
         '10_scripts/research_program_recovery.py']
if source['payload']['program_id']:
    paths.append('11_packages/research_programs/' + source['payload']['program_id'] + '/program.json')
pins = {}
for relative in paths:
    try:
        pins[relative] = k.digest(k.read_bytes(root / relative, 1048576))
    except FileNotFoundError:
        pins[relative] = None
again = k.project_status()
if source != again:
    raise ValueError('SOURCE_CHANGED_RETRY')
for relative, sha in pins.items():
    try:
        current = k.digest(k.read_bytes(root / relative, 1048576))
    except FileNotFoundError:
        current = None
    if current != sha:
        raise ValueError('SOURCE_CHANGED_RETRY')
names = ['observer_knowledge_projection.py', 'publication_contract.py', 'remote_handoff_reader.py',
         'projection_publisher.py', 'marker_candidate.py', 'qf_knowledge_publication']
collisions = {name: {'exists': (root / '10_scripts' / name).exists(),
                      'symlink': (root / '10_scripts' / name).is_symlink()} for name in names}
auth = native.preflight()
auth['actual_constructor_test'] = 'NOT_ATTEMPTED_EXISTING_TOKEN'
if not native.TOKEN.exists():
    try:
        NativePublicationDrive()
        raise ValueError('MISSING_TOKEN_DID_NOT_FAIL_CLOSED')
    except native.Gap as exc:
        if str(exc) != 'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT':
            raise
        auth['actual_constructor_test'] = str(exc)
live = root / k.OUTPUT_REL / 'latest_handoff.md'
try:
    content = k.read_bytes(live)
    meta = k.validate_document(content)
    handoff = {'revision': meta['revision'], 'sha256': k.digest(content)}
except FileNotFoundError:
    handoff = {'status': 'MISSING'}
print(json.dumps({'checked_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'host_identity_verified': True, 'hub_writes': 0,
                  'probe_interpreter': sys.executable,
                  'projection': source, 'source_pins': pins,
                  'collision_audit': collisions, 'native_auth': auth,
                  'current_hub_handoff': handoff}, sort_keys=True))
'''


def probe_code():
    manifest = json.loads((STAGE / 'bundle_manifest.json').read_text())
    pins = {row['target']: row['sha256'] for row in manifest['files']}
    sources = []
    for name, relative in NAMES:
        raw = (STAGE / '10_scripts' / relative).read_bytes()
        if digest(raw) != pins['10_scripts/' + relative]:
            raise ContractError('STAGED_CODE_HASH_CONFLICT')
        sources.append((name, raw.decode('ascii')))
    code = 'import json,sys,types,signal\nsys.dont_write_bytecode=True\nsignal.alarm(20)\n'
    code += 'sources=' + repr(sources) + '\n'
    code += ("for name, source in sources:\n"
             "    module=types.ModuleType(name)\n"
             "    if name=='qf_knowledge_publication': module.__path__=[]\n"
             "    sys.modules[name]=module\n"
             "    exec(compile(source,'<pinned-memory:'+name+'>','exec'),module.__dict__)\n")
    code += PROBE
    return code


def verify(refresh=False):
    result = subprocess.run(SSH, input=probe_code(), text=True, capture_output=True, timeout=35)
    if result.returncode != 0 or len(result.stdout) > 65536:
        raise ContractError('BOUNDED_READONLY_HUB_PROBE_FAILED')
    receipt = json.loads(result.stdout)
    projection.validate_projection(receipt['projection'])
    if receipt['host_identity_verified'] is not True or receipt['hub_writes'] != 0:
        raise ContractError('HUB_PROBE_IDENTITY_FAILED')
    receipt['staged_bundle_manifest_sha256'] = digest((STAGE / 'bundle_manifest.json').read_bytes())
    if refresh:
        receipt['local_commit'] = projection.commit_projection(HERE, receipt['projection'])
        paths = [HERE / 'latest_handoff.md', HERE / 'publication.json']
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
        receipt['local_repeat'] = projection.commit_projection(HERE, receipt['projection'])
        receipt['mtime_preserved'] = before == [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
        receipt['local_publication_pins'] = {p.name: digest(p.read_bytes()) for p in paths}
        if not receipt['mtime_preserved'] or receipt['local_repeat']['status'] != 'DEDUP_NOOP':
            raise ContractError('LOCAL_STAGE_DEDUP_FAILED')
    write_json(HERE / 'runtime/permanent-stage-readonly.json', receipt)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-local-publication', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.refresh_local_publication), indent=2, sort_keys=True))
    except Exception:
        print(json.dumps({'status': 'READONLY_STAGE_VERIFICATION_FAILED', 'hub_writes': 0}))
        raise SystemExit(3)
