"""LOCAL ONLY: assemble exact frozen files and explicit test/runtime dependencies."""
import hashlib
import json
from pathlib import Path

D = Path(__file__).resolve().parent
B = D.parent
C = B.parent
OUT = D/'bundle'
MANIFEST_SHA = '798fbbdf3f7c2964f94f19842783aa08146418ddb4d79a9d753ff215f3dbb133'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('LOCAL_BUNDLE_ALREADY_FROZEN:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def main():
    raw = (B/'revision2/MANIFEST.json').read_bytes()
    assert sha(raw) == MANIFEST_SHA
    manifest = json.loads(raw)
    files = []
    def add(rel, raw, role):
        save(OUT/rel, raw)
        files.append({'path': rel, 'sha256': sha(raw), 'bytes': len(raw), 'role': role})
    for row in manifest['artifacts']:
        data = (B/row['path']).read_bytes()
        assert sha(data) == row['sha256']
        add('terminal-release-integrity/'+row['path'], data, 'EXACT_FROZEN_18')
    add('terminal-release-integrity/revision2/MANIFEST.json', raw, 'FROZEN_MANIFEST')
    for rel in ['preimage/06_services/cloud-hub-api/main.py', 'candidate/06_services/cloud-hub-api/main.py']:
        add('terminal-release-integrity/'+rel, (B/rel).read_bytes(), 'INHERITED_16_TEST_DEPENDENCY')
    helper = C.parent/'program_activation.py'
    add('deps/program_activation.py', helper.read_bytes(), 'EXISTING_CAS_FROZEN_LOCK_HELPERS_ONLY')
    for rel in ['native_transaction.py', 'native_behavior.py']:
        add(rel, (D/rel).read_bytes(), 'MAIN_OWNED_RUNNER')
    p0 = json.loads((D/'preflight-p0.json').read_bytes())
    plan = {
        'schema': 'terminal_release_main_deployment_v1',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'frozen_manifest': {'path': 'terminal-release-integrity/revision2/MANIFEST.json', 'sha256': MANIFEST_SHA},
        'files': files,
        'changes': manifest['changes'],
        'activation_helper': {'path': 'deps/program_activation.py', 'sha256': sha(helper.read_bytes())},
        'root_pointer': {'path': '00_root_seed/current_root_package.json',
                         'sha256': p0['files']['00_root_seed/current_root_package.json']['sha256']},
        'runtime_pins': [{'path': rel, 'sha256': p0['files'][rel]['sha256']} for rel in
                         ['06_services/cloud-hub-api/run.sh', '06_services/cloud-hub-api/run-tls.sh']],
        'unit_pins': {u: {'path': r['FragmentPath'], 'sha256': r['fragment_sha256']} for u, r in p0['units'].items()},
        'tls': {'server_name': 'cloud-hub-01',
                'ca': {'path': '09_configs/cloud-hub-api/tls/worker-ca.pem', 'sha256': p0['tls']['worker-ca.pem']['sha256']},
                'certificate': {'path': '09_configs/cloud-hub-api/tls/server.pem', 'sha256': p0['tls']['server.pem']['sha256']}},
        'api_version': p0['http_health']['version'],
        'native_tests': 36, 'independent_acceptance': False,
        'allowed_writes': ['isolated staging/transaction artifacts', 'two CAS-qualified source files'],
        'allowed_service_actions': ['stop/start cloud-hub-api.service and cloud-hub-api-tls.service'],
        'canonical_writes': False,
    }
    save(OUT/'deployment-plan.json', (json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode())
    print(json.dumps({'bundle': str(OUT), 'files': len(files), 'frozen_files': 18,
                      'plan_sha256': sha((OUT/'deployment-plan.json').read_bytes())}, indent=2))


if __name__ == '__main__':
    main()
