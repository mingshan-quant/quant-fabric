"""One source-bound context change; no restart, task, notification or acceptance."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE = MISSION / 'knowledge/owner-role-correction'
LIVE = ROOT / '10_scripts/observer_knowledge_projection.py'
BASE = '2164fb5f4d008b2d7bd2bdd9cb9eef0b72b1630d43a174b29c59c8386d4d371c'
HELPER = MISSION / 'research/deploy_api_pin_guard.py'
assert hashlib.sha256(HELPER.read_bytes()).hexdigest() == '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0, str(HELPER.parent))
from deploy_api_pin_guard import frozen, host_identity, install, metadata, record, require, sha

PROBE = '''
import sys,json
from pathlib import Path
sys.path[:0]=[sys.argv[1],'/opt/quant-fabric/10_scripts']
import observer_knowledge_projection as k
assert Path(k.__file__).resolve()==(Path(sys.argv[1])/'observer_knowledge_projection.py').resolve()
p=k.project_status()
b=k.render(p,100)
print(json.dumps({'payload':p['payload'],'source_generated_at':p['source_generated_at'],
 'semantic_sha256':p['semantic_sha256'],'render_sha256':k.digest(b),
 'old_context_retained':'20260909-worker104-indicator-compat-v2' in k.MAIN_HISTORY,
 'owner_roles_in_render':b'Hermes belongs to cloud-hub-01, not local-01' in b,
 'r2_read_not_claimed':b'were not read' in b,
 'module_sha256':k.digest(Path(k.__file__).read_bytes())}))
'''


def probe(directory):
    result = subprocess.run([sys.executable, '-B', '-c', PROBE, str(directory)],
                            capture_output=True, text=True, timeout=15)
    require(result.returncode == 0, 'read_only_render_probe_failed')
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate-sha256', required=True)
    parser.add_argument('--proof-sha256', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    host = host_identity()
    source = HERE / 'candidate/observer_knowledge_projection.py'
    proof = HERE / 'test_results.json'
    require(not LIVE.is_symlink() and not source.is_symlink(), 'symlink_rejected')
    old, new = LIVE.read_bytes(), source.read_bytes()
    require(sha(old) == BASE and sha(new) == args.candidate_sha256, 'source_cas')
    require(sha(proof.read_bytes()) == args.proof_sha256, 'proof_cas')
    require(json.loads(proof.read_bytes())['success'] is True, 'builder_tests_failed')
    compile(new, str(source), 'exec')
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before, after = probe(LIVE.parent), probe(source.parent)
        a, b = dict(before['payload']), dict(after['payload'])
        a.pop('main_context_version'); b.pop('main_context_version')
        require(a == b, 'unrelated_semantic_change')
        require(after['owner_roles_in_render'] and after['r2_read_not_claimed'], 'context_missing')
        require(after['old_context_retained'], 'historical_context_removed')
        if not args.apply:
            print(json.dumps({'status':'READ_ONLY_PREVIEW', 'before':before, 'candidate':after}))
            return
        pre = HERE / ('preimage-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        pre.mkdir(exist_ok=False)
        frozen(pre / LIVE.name, old)
        info = metadata(LIVE)
        record(pre / 'intent.json', {'target':str(LIVE), 'before_sha256':sha(old), 'after_sha256':sha(new),
                                    'metadata':info, 'host':host, 'source_helper_sha256':sha(HELPER.read_bytes())})
        restored = probe(pre)
        require(restored == before, 'preimage_behavior_mismatch')
        receipt = {'mission':'CODEX-QUANT-ROOT-ASCENT-20260909', 'host':host,
                   'before':before, 'candidate':after, 'restored_isolated_behavior':restored,
                   'preimage':str(pre), 'canonical_acceptance':False, 'tasks_created':0,
                   'restart_performed':False, 'publication_written_by_deployer':False}
        try:
            install(LIVE, new, info, expected_sha256=BASE)
            live = probe(LIVE.parent)
            require(live == after, 'installed_behavior_mismatch')
            receipt.update(status='DEPLOYED_CONTEXT_ONLY', live=live)
            record(pre / 'receipt.json', receipt)
        except BaseException:
            if sha(LIVE.read_bytes()) == sha(new):
                install(LIVE, old, info, expected_sha256=sha(new))
            receipt.update(status='FAILED_RESTORED', restored=probe(LIVE.parent))
            require(receipt['restored'] == before, 'rollback_behavior_mismatch')
            record(pre / 'failure.json', receipt)
            raise
        print(json.dumps({'receipt':str(pre/'receipt.json'), 'sha256':sha((pre/'receipt.json').read_bytes()),
                          'status':receipt['status']}))


if __name__ == '__main__':
    main()
