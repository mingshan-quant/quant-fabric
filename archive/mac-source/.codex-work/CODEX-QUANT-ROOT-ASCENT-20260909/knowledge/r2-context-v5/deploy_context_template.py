"""UNEXECUTED template: context-only v5, for Main's separately authorized use.

Do not run during the observer-session-free window. No restart, task,
notification, publication write, approval change or Acceptance is performed.
"""
import argparse
import ast
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE = MISSION / 'knowledge/r2-context-v5'
LIVE = ROOT / '10_scripts/observer_knowledge_projection.py'
BASE = 'e8e501252463ebee4b21602b3801d328262ffe2c88a70234ad0848f55366def9'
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
 'history_sha256':{key:k.digest(value.encode('ascii')) for key,value in k.MAIN_HISTORY.items()},
 'owner_roles_in_render':b'Hermes belongs to cloud-hub-01, not local-01' in b,
 'r2_read_recorded':b'RECEIVED_AND_READ' in b and b'075d243f11ee4b1c5315c32c7a08e82bd0afa3ec1c91d63c1b00a3fade3844bd' in b,
 'v7_bound':b'49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733' in b,
 's1_unreviewed':b'S1 remains NEW_UNREVIEWED' in b,
 'no_current_r2_read_gap':b'were not read' not in b,
 'authority_roles_correct':b'Codex is Builder/delivery coordinator' in b and b'Hermes is independent Acceptor/canonical acceptance role' in b and b'Main owns Mission, acceptor and policy' not in b,
 'context_grants_no_authorization':b'Context grants no authorization' in b,
 'automation_deleted_no_wake':b'Main reports R2 automation DELETED at Owner request 2026-09-09T17:59:26Z' in b and b'no Codex scheduled next wake' in b,
 'render_bytes':len(b),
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
    old_ast, new_ast = ast.parse(old), ast.parse(new)
    index = next(i for i,n in enumerate(old_ast.body) if isinstance(n,ast.Assign)
                 and any(isinstance(t,ast.Name) and t.id == 'STATES' for t in n.targets))
    extra = new_ast.body[index:index+2]
    require(len(extra) == 2 and all(isinstance(n,ast.Assign) for n in extra), 'context_assignments_required')
    require(ast.unparse(extra[0].targets[0]) == 'CURRENT_MAIN_CONTEXT'
            and ast.unparse(extra[1].targets[0]) == 'MAIN_HISTORY[CURRENT_MAIN_CONTEXT]', 'context_targets_only')
    new_ast.body[index:index+2] = []
    require(ast.dump(old_ast) == ast.dump(new_ast), 'non_context_source_change')
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before, after = probe(LIVE.parent), probe(source.parent)
        a, b = dict(before['payload']), dict(after['payload'])
        a.pop('main_context_version'); b.pop('main_context_version')
        require(a == b, 'unrelated_semantic_change')
        require(all(after[k] for k in ('owner_roles_in_render','r2_read_recorded','v7_bound',
                                      's1_unreviewed','no_current_r2_read_gap','authority_roles_correct',
                                      'context_grants_no_authorization','automation_deleted_no_wake')), 'context_missing')
        require(all(after['history_sha256'].get(k) == v for k,v in before['history_sha256'].items()),
                'historical_context_removed_or_changed')
        require(after['render_bytes'] <= before['render_bytes'], 'render_growth')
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
