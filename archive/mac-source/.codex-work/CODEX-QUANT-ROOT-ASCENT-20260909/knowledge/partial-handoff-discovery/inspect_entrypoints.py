#!/usr/bin/env python3
"""Bounded read-only native entrypoint and job failure classification."""
import hashlib
import json
from pathlib import Path
import subprocess

from capture_sources import HERE, SSH
from inspect_runtime import PROBE

REMOTE = PROBE.split("stage='registry_state'")[0] + r'''
stage='root_pointer'
pointer_path=ROOT/'00_root_seed/current_root_package.json'
pointer=doc(pointer_path,65536)
root_path=Path(pointer['path']).resolve()
assert root_path.parent==(ROOT/'00_root_seed').resolve()
root_bytes=raw(root_path,2097152)
root_out={k:pointer.get(k) for k in ('path','sha256','version','current_root_package_version','review_revision','revision','status','canonical_finalization_status') if k in pointer}
root_out.update(pointer_path=str(pointer_path),pointer_sha256=hashlib.sha256(raw(pointer_path,65536)).hexdigest(),
                actual_sha256=hashlib.sha256(root_bytes).hexdigest(),hash_verified=hashlib.sha256(root_bytes).hexdigest()==pointer['sha256'])
del root_bytes
stage='review_control_policy'
policy_path=ROOT/'09_configs/v9_r2_compatibility_contract.json'
contract=doc(policy_path,262144);policy=contract.get('acceptance_review') or {}
review_controls={'path':str(policy_path),'sha256':hashlib.sha256(raw(policy_path,262144)).hexdigest(),
 'active_root_sha256':contract.get('active_root',{}).get('sha256'),
 'acceptance_review':{k:policy[k] for k in ('frozen_criteria_required','criteria_id','criteria_path','criteria_sha256') if k in policy}}
criteria_path=Path(str(policy.get('criteria_path') or ''))
if criteria_path.is_absolute() and criteria_path.is_relative_to(ROOT/'04_reports') and criteria_path.is_file():
 criteria=doc(criteria_path,262144)
 review_controls['criteria']={k:criteria[k] for k in ('schema_version','criteria_id','active_root_sha256','frozen_at') if k in criteria}
 review_controls['criteria'].update(path=str(criteria_path),actual_sha256=hashlib.sha256(raw(criteria_path,262144)).hexdigest())
stage='jobs_and_errors'
jobs=doc(ROOT/'09_configs/hermes/cron/jobs.json')
jobs=jobs if isinstance(jobs,list) else jobs['jobs']
jobs_out=[]
for job in jobs:
 row={k:job.get(k) for k in ('id','name','script','no_agent','enabled','state','last_run_at','next_run_at','last_status')}
 prompt=str(job.get('prompt') or '')
 row['prompt_present']=bool(prompt)
 row['acceptance_reference_terms']=[term for term in ('acceptance','canonical','acceptor','finalize_root_global_leap','sign','independent','验收','独立') if term in (prompt+' '+str(job.get('script',''))).lower()]
 if job.get('name')=='codex-window-and-delivery-observer':
  error=str(job.get('last_error') or '')+' '+str(job.get('last_delivery_error') or '')
  rules={'MODULE_NOT_FOUND':r'ModuleNotFoundError|No module named','FILE_NOT_FOUND':r'No such file|FileNotFoundError|not found',
         'ABSOLUTE_SCRIPT_REJECTED':r'absolute.{0,30}(not|reject|allow)|relative path',
         'SCRIPT_PATH_POLICY':r'outside|escape|symlink|traversal','PERMISSION_DENIED':r'PermissionError|Permission denied',
         'TIMEOUT':r'timeout|timed out','SEND_FAILURE':r'DELIVERY_SEND_FAILED|send failed',
         'EXIT_NONZERO':r'exit.{0,20}[1-9]|non.zero','IMPORT_ERROR':r'ImportError'}
  row.update(failure_streak=job.get('failure_streak'),error_bytes=len(error.encode()),error_sha256=hashlib.sha256(error.encode()).hexdigest(),
             error_classification=[code for code,pattern in rules.items() if re.search(pattern,error,re.I)],
             exit_codes=re.findall(r'(?:exit(?:ed)?(?:\s+with)?(?:\s+(?:code|status))?[:\s]+)(\d+)',error,re.I),
             missing_modules=re.findall(r"No module named ['\"]([A-Za-z_][A-Za-z0-9_.]*)['\"]",error),
             error_exception_types=sorted(set(re.findall(r'\b([A-Za-z]+(?:Error|Exception))\b',error))))
 jobs_out.append(row)
stage='notification_summary'
notification_path=ROOT/'04_reports/canonical_delivery_notification_latest.json'
n=doc(notification_path,131072)
notification={k:n[k] for k in ('schema_version','status','generated_at','checked_at','pending_count','acknowledged_count','canonical_acceptance_changed') if k in n}
notification.update(path=str(notification_path),mtime_utc=datetime.datetime.fromtimestamp(notification_path.stat().st_mtime,datetime.timezone.utc).isoformat())
stage='native_source_excerpt'
install=ROOT/'06_services/hermes/hermes-agent'
expected=ROOT/'06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909'
assert install.resolve()==expected
sources=[]
targets={'hermes_cli/main.py':r'chat_parser|--query|--quiet|--json|--resume|--continue|def cmd_chat|def chat_command|hermes_cli.chat',
         'hermes_cli/_parser.py':r'--query-file|--oneshot|--quiet|--max-turns|--run-budget|--json',
         'cron/scheduler.py':r'no_agent|def _run_script|def run_script|script_path|subprocess.run|hermes_cli.auth|resolve_runtime_provider',
         'run_agent.py':r'class AIAgent|def run_conversation|def __init__|def main|resolve_runtime_provider|--query|--quiet|--json|json_output',
         'venv/bin/hermes':r'.'}
for name,pattern in targets.items():
 p=expected/name;b=raw(p,262144);lines=b.decode().splitlines();hits=[]
 for i,line in enumerate(lines):
  if re.search(pattern,line):hits.append({'line':i+1,'text':line[:360]})
 assert len(hits)<220
 sources.append({'path':str(install/name),'resolved_path':str(p),'sha256':hashlib.sha256(b).hexdigest(),
                 'size':len(b),'matched_lines':hits})
stage='historical_entrypoint_contracts'
import ast
legacy=[]
for name in ('09_configs/hermes/scripts/generate_signed_acceptance_20260907.py',
             '09_configs/hermes/scripts/verify_acceptance_contract_20260907.sh',
             '09_configs/hermes/scripts/verify_receipt_supply_20260907.sh',
             '09_configs/hermes/scripts/trigger_registry_consume_20260907.sh',
             '10_scripts/finalize_root_global_leap.py'):
 p=ROOT/name;b=raw(p,131072);s=b.decode()
 row={'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'size':len(b),
      'mission_reference':MISSION in s,'hardcoded_task_ids':sorted(set(re.findall(r'\bCODEX[-_][A-Za-z0-9_-]{8,100}',s))),
      'uses_argparse':'argparse' in s,'uses_registry_refresh':'--refresh' in s,
      'signer_reference':'hub_canonical_accept' in s,'authority_directory_reference':'15_hub_acceptance' in s,
      'receipt_schema_v3_reference':'canonical_delivery_acceptance_v3' in s}
 if p.suffix=='.py':
  tree=ast.parse(s)
  row['functions']=[n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
  if p.name=='generate_signed_acceptance_20260907.py':
   row['argument_parser_call_present']=any(isinstance(n,ast.Call) and ast.unparse(n.func).endswith(('ArgumentParser','parse_args')) for n in ast.walk(tree))
   row['signing_key_read_call_present']=any(isinstance(n,ast.Call) and ast.unparse(n.func)=='KEY_FILE.read_text' for n in ast.walk(tree))
 legacy.append(row)
stage='oversize_reference_completion'
oversize=[]
for name in ('observer_candidate_bridge.py','self_operating_daemon.py','strategy_family_candidate_engine.py'):
 p=ROOT/'10_scripts'/name;b=raw(p,1048576)
 terms=('hub_canonical_accept','canonical_delivery','canonical_review.py','do_acceptance.py')
 oversize.append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'size':len(b),'references':[t for t in terms if t.encode() in b]})
stage='final_source_and_registry_readback'
pins={name:hashlib.sha256(raw(ROOT/name,131072)).hexdigest() for name in (
 '10_scripts/canonical_delivery_registry.py','10_scripts/hub_canonical_accept.py',
 '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py')}
state=doc(ROOT/'14_ledgers/canonical_delivery_registry_state.json')
own_deliveries=[select(row) for row in state.get('deliveries',[]) if own(row)]
registry={'generated_at':state.get('generated_at'),'state_fingerprint':state.get('state_fingerprint'),
          'active_root_sha256':state.get('active_root_sha256'),'mission_deliveries':own_deliveries,
          'mission_pending_notifications':sum(own(row) for row in state.get('pending_notifications',[])),
          'mission_new_unreviewed':sum(own(row) for row in state.get('new_unreviewed',[]))}
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 'host_identity_verified':True,'hub_writes':0,'root_pointer':root_out,'review_controls':review_controls,'jobs_metadata':jobs_out,
                 'notification':notification,'native_sources':sources,'historical_entrypoint_contracts':legacy,
                 'oversize_reference_completion':oversize,'final_source_pins':pins,'registry_readback':registry}))
'''


def main():
    compile(REMOTE, '<read-only-entrypoints>', 'exec')
    run = subprocess.run(SSH, input=REMOTE, capture_output=True, text=True, timeout=35)
    if run.returncode or len(run.stdout) > 1048576:
        if run.stdout.startswith('{') and len(run.stdout) < 2048:
            print(run.stdout)
        raise RuntimeError('READ_ONLY_ENTRYPOINTS_FAILED')
    result = json.loads(run.stdout)
    target = HERE / 'entrypoint_snapshot.json'
    target.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'path':str(target),'checked_at':result['checked_at'],
                      'observer':[j for j in result['jobs_metadata'] if j['name']=='codex-window-and-delivery-observer'],
                      'notification':result['notification'],'root_pointer':result['root_pointer']},indent=2))


if __name__ == '__main__':
    main()
