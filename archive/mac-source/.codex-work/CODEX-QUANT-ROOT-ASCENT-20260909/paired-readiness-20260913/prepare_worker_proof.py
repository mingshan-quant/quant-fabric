"""One non-economic task template; separate native admission after loaded116."""
import hashlib
import json
from pathlib import Path
from context import B, save, stage_files


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    release = B / 'publication116/worker-v116'
    manifest = json.loads((release / 'local-worker-client_windows_v1_v116_manifest.json').read_bytes())
    receipt = json.loads((release / 'CAS_RECEIPT.json').read_bytes())
    private_raw = (B.parent / 'research-operating-20260913/private-publication/prepared-private-manifest.json').read_bytes()
    private = json.loads(private_raw)
    manifest_pins = manifest['paired_readiness_patch']
    task = {'task_id': 'root-ascent-20260909-paired-readiness-116-001',
            'task_type': 'worker_paired_readiness', 'target_node': 'local-01',
            'require_worker_version': 'V1.1.23.116', 'required_capabilities': ['worker_paired_readiness_v1'],
            'priority': 60, 'source': 'manual', 'parent_mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
            'params': {'schema': 'qf_worker_paired_readiness_v1', 'action': 'prove',
                'engineering_only': True, 'increment_economic_trial': False, 'model_calls': 0,
                'require_worker_identity': {'version': '1.1.23.116', 'source_hash': receipt['source_sha256'],
                    'package_hash': receipt['package_sha256'], 'manifest_identity_hash': receipt['manifest_identity_sha256']},
                'module_sha256': manifest_pins['module_sha256'],
                'synthetic_fixture_sha256': manifest_pins['synthetic_fixture_sha256'], 'max_seconds': 120,
                'private_input': {'url': 'https://47.239.19.85:18080/api/research-artifact/private/' + sha(private_raw) + '/' + private['filename'],
                                  'sha256': private['sha256'], 'bytes': private['bytes'], 'pins': private['pins']}}}
    p = save('runtime-proof/task.json', task)
    receipt = stage_files([p])
    save('runtime-proof/task-staging-receipt.json', receipt)
    print(json.dumps({'task_id': task['task_id'], 'task_sha256': sha(p.read_bytes()), 'dispatched': False}))


if __name__ == '__main__':
    main()
