#!/usr/bin/env python3
"""Read policy scope and existing scheduler identity, without auth contents."""
import json
import subprocess

from inspect_failure import HERE, REMOTE as FAILURE_REMOTE, SSH

REMOTE = FAILURE_REMOTE.split("stage='job_error'")[0] + r'''
stage='compatibility_scope'
p=ROOT/'09_configs/v9_r2_compatibility_contract.json';b=raw(p,65536);contract=json.loads(b)
policy={'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),
        'schema_version':contract.get('schema_version'),'delivery_scope':contract.get('delivery_scope'),
        'acceptance_review':contract.get('acceptance_review'),'non_goals':contract.get('non_goals')}
stage='root_review_policy'
p=ROOT/'00_root_seed/distributed_quant_self_operating_root_v9.txt';b=raw(p,65536)
assert hashlib.sha256(b).hexdigest()=='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619'
excerpts=[{'line':i+1,'text':line} for i,line in enumerate(b.decode().splitlines())
          if re.search(r'验收|独立|冻结|[Aa]cceptance|[Cc]riteria|P0|P1|P2',line)]
assert len(excerpts)<30
root_policy={'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'review_policy_excerpts':excerpts}
stage='existing_scheduler_identity'
import subprocess
unit='quant-fabric-self-operating-daemon.service'
r=subprocess.run(['/usr/bin/systemctl','show',unit,'-p','FragmentPath','-p','MainPID','-p','ActiveState','-p','SubState'],
                 capture_output=True,text=True,timeout=3)
unit_state=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
refs=[]
for name in ('self_operating_daemon.py','observer_candidate_bridge.py'):
 p=ROOT/'10_scripts'/name;b=raw(p,524288)
 lines=[{'line':i+1,'text':line[:600]} for i,line in enumerate(b.decode().splitlines())
        if re.search(r'observer_candidate_bridge|observer_knowledge_projection|research_governance_consumer|hermes_review_once',line)]
 assert len(lines)<50
 refs.append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'relevant_lines':lines})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'host_identity_verified':True,'hub_writes':0,'compatibility_policy':policy,'root_review_policy':root_policy,
 'existing_scheduler':{'unit':unit,'state':unit_state,'source_references':refs}}))
'''


def main():
    compile(REMOTE, '<read-only-policy>', 'exec')
    run = subprocess.run(SSH, input=REMOTE, capture_output=True, text=True, timeout=35)
    if run.returncode or len(run.stdout) > 262144:
        if run.stdout.startswith('{') and len(run.stdout) < 2048:
            print(run.stdout)
        raise RuntimeError('POLICY_PROBE_FAILED')
    data = json.loads(run.stdout)
    (HERE / 'policy_snapshot.json').write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps(data, indent=2))


if __name__ == '__main__':
    main()
