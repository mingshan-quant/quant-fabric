"""Hub-side one-shot009 invocation; Main runs only after independent qualification."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode=True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import maintenance009_common as c
import pool009

def command(mode):
    args=[str(c.PYTHON),'-B',str(c.BOOT),'--root',str(c.ROOT),
          '--scope',str(c.SCOPE),'--scope-sha256',c.PINS['scope'],
          '--owner-scope',str(c.OWNER),'--owner-scope-sha256',c.PINS['owner'],
          '--entry',str(c.CLI),'--','--payload',str(c.BASE/c.INPUT),
          '--source','codex-factory-maintenance-20261009']
    if mode=='dryrun': args.append('--dry-run')
    return args

def accepted(raw, mode):
    parsed=json.loads(raw)
    m=parsed['manifest']
    c.need(m.get('event')=='safe_task_ingestion' and m.get('dry_run') is (mode=='dryrun'),'wrong_response_phase')
    c.need(m.get('payload')==str(c.BASE/c.INPUT),'wrong_response_payload')
    c.need(m.get('source')=='codex-factory-maintenance-20261009','wrong_response_source')
    c.need(m.get('errors')==[] and m.get('post_write_confirmation_errors')==[],'ingestion_rejected')
    ingested,skipped=m.get('ingested'),m.get('skipped')
    c.need(isinstance(ingested,list) and isinstance(skipped,list),'missing_response_rows')
    c.need(not skipped and len(ingested)==1 and ingested[0].get('task_id')==c.TASK,'skip_or_wrong_task_requires_reconciliation')
    commit=None
    if mode=='dryrun':
        c.need('canonical_transaction' in m and m['canonical_transaction'] is None,
               'dryrun_transaction_requires_reconciliation')
        c.need(m.get('post_write_confirmations')==[], 'dryrun_write_confirmation_requires_reconciliation')
    if mode=='ingest':
        confirmations=m.get('post_write_confirmations')
        c.need(isinstance(confirmations,list) and len(confirmations)==1,'missing_confirmation')
        cf=confirmations[0]
        c.need(cf.get('task_id')==c.TASK and cf.get('ok') is True and cf.get('canonical_found') is True,'canonical_unconfirmed')
        txn=m.get('canonical_transaction',{})
        commit=txn.get('commit_seq')
        c.need(type(commit) is int and commit>0 and txn.get('command_type')=='task_ingestion','missing_actual_ingest_commit')
        c.digest(txn.get('commit_sha256'))
        c.need(not txn.get('projection',{}).get('errors'),'projection_errors')
    return parsed,commit

def run(mode, review_sha):
    c.need(Path(__file__).resolve().parent==c.BASE/'caller-r2','run_only_in_fixed_hub_candidate_directory')
    c.need(os.environ.get('QF_ROOT') in (None,'',str(c.ROOT)),'QF_ROOT_override_rejected')
    c.digest(review_sha)
    review_raw=c.pinned(c.BASE/'review/maintenance-ingestion-162.json',review_sha)
    review=json.loads(review_raw)
    package_review_sha=c.digest(review.get('package_review_sha256'))
    package_review=json.loads(c.pinned(c.BASE/'review/results.json',package_review_sha))
    c.validate_review(review,package_review,package_review_sha)
    for name in ('run_maintenance009.py','maintenance009_common.py','collect_maintenance009_r2.py','pool009.py'):
        c.need(review.get('caller_sha256',{}).get(name)==c.sha(c.read(Path(__file__) if name=='run_maintenance009.py' else c.BASE/name)), 'caller_review_binding:'+name)
    c.need(review.get('sole_issuer_thread_id')=='019e40ff-ce83-7791-9a83-5768cfa08586', 'Main_exclusive_issuer_required')
    c.payload_valid(json.loads(c.pinned(c.BASE/c.INPUT,c.INPUT_SHA)))
    for path,sha in ((c.SCOPE,c.PINS['scope']),(c.OWNER,c.PINS['owner']),(c.BOOT,c.PINS['bootstrap']),(c.CLI,c.PINS['CLI']),
                     (c.ROOT/'11_packages/local-worker-client_windows_v1.zip',c.PACKAGE_SHA),
                     (c.ROOT/'11_packages/local-worker-client_windows_v1_manifest.json',c.MANIFEST_SHA)):
        c.pinned(path,sha)
    bindings={'review_sha256':review_sha,'package_review_sha256':package_review_sha,
              'input_sha256':c.INPUT_SHA,'package_sha256':c.PACKAGE_SHA,
              'manifest_sha256':c.MANIFEST_SHA,'source_sha256':c.SOURCE_SHA,'pins':c.PINS,
              'runner_sha256':c.sha(c.read(Path(__file__))),
              'common_sha256':c.sha(c.read(Path(c.__file__))),
              'pool_sha256':c.sha(c.read(c.BASE/'pool009.py')),
              'collector_sha256':c.sha(c.read(c.BASE/'collect_maintenance009_r2.py')),
              'sole_issuer_thread_id':'019e40ff-ce83-7791-9a83-5768cfa08586'}
    lockfd=os.open(str(c.BASE/'invocation009.lock'),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(lockfd,'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        intent_path=c.BASE/(mode+'-009.intent.json')
        c.need(not intent_path.exists() and not (c.BASE/(mode+'-009.result.json')).exists(),'prior_attempt_reconcile_no_retry')
        generation=None
        if mode=='ingest':
            prior_raw=c.read(c.BASE/'dryrun-009.result.json')
            prior=json.loads(prior_raw)
            prior_intent_raw=c.read(c.BASE/'dryrun-009.intent.json')
            prior_intent=json.loads(prior_intent_raw)
            c.need(prior.get('complete') is True and prior.get('qualified') is True and prior.get('mode')=='dryrun','successful_dryrun_required')
            c.need(prior.get('bindings')==bindings and prior_intent.get('bindings')==bindings,'dryrun_identity_drift')
            c.need(prior.get('intent_sha256')==c.sha(prior_intent_raw),'dryrun_intent_identity_mismatch')
            c.need(prior.get('state')=='RETURNED_CONFIRMED' and prior.get('returncode')==0
                   and prior.get('canonical_commit') is None and prior.get('task_id')==c.TASK,
                   'dryrun_terminal_not_confirmed')
            c.need(prior_intent.get('mode')=='dryrun' and prior_intent.get('task_id')==c.TASK
                   and prior_intent.get('contract')==c.CONTRACT, 'dryrun_intent_scope_mismatch')
            # Re-read the original wires under the same invocation lock before any ingest intent.
            wire=c.pinned(c.BASE/'dryrun-009.stdout', c.digest(prior.get('stdout_sha256')))
            c.pinned(c.BASE/'dryrun-009.stderr', c.digest(prior.get('stderr_sha256')))
            parsed, prior_commit=accepted(wire,'dryrun')
            c.need(prior_commit is None and prior.get('manifest')==parsed['manifest']
                   and prior.get('evidence_path')==parsed.get('evidence_path'),
                   'dryrun_wire_result_mismatch')
            generation=prior_intent['worker']['generation']
        try:
            pool=pool009.snapshot(generation)
        except pool009.PoolWait as exc:
            print(json.dumps({'state':'WAIT_POOL_READONLY_NO_INTENT_NO_CALL', 'reason':str(exc),
                              'task_id':c.TASK,'pool':exc.observation}))
            return 3
        identity=pool['worker']
        db=c.database()
        try: floor=c.ceiling(db)
        finally: db.close()
        intent={'schema':'fixed009_single_intent_v1','mode':mode,'task_id':c.TASK,'contract':c.CONTRACT,
                'started_utc':c.utc(),'bindings':bindings,'worker':identity,'pool':pool,'pre_call_canonical_ceiling':floor,
                'state':'CALL_INTENT_PERSISTED_NO_RETRY_ON_UNKNOWN'}
        intent_raw=c.encode(intent)
        c.exclusive(intent_path,intent_raw)
        result={'schema':'fixed009_invocation_result_v1','mode':mode,'task_id':c.TASK,'bindings':bindings,
                'intent_sha256':c.sha(intent_raw),'complete':False,'qualified':False,'canonical_commit':None,
                'state':'OUTCOME_UNKNOWN_RECONCILE_CANONICAL_NO_REDISPATCH'}
        try:
            # Durable intent precedes any call, and survives even a killed caller.
            with (os.fdopen(os.open(str(c.BASE/(mode+'-009.stdout')),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stdout,
                  os.fdopen(os.open(str(c.BASE/(mode+'-009.stderr')),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stderr):
                response=subprocess.run(command(mode),stdout=stdout,stderr=stderr,timeout=120,
                    env=dict(os.environ,QF_ROOT=str(c.ROOT),PYTHONDONTWRITEBYTECODE='1'))
                stdout.flush(); os.fsync(stdout.fileno()); stderr.flush(); os.fsync(stderr.fileno())
            raw=c.read(c.BASE/(mode+'-009.stdout'))
            result.update(returncode=response.returncode,stdout_sha256=c.sha(raw),
                          stderr_sha256=c.sha(c.read(c.BASE/(mode+'-009.stderr'))))
            c.need(response.returncode==0,'nonzero_return_requires_reconciliation')
            parsed,commit=accepted(raw,mode)
            if commit is not None: c.need(commit>floor,'commit_not_after_intent')
            result.update(complete=True,qualified=True,state='RETURNED_CONFIRMED',canonical_commit=commit,
                          manifest=parsed['manifest'],evidence_path=parsed.get('evidence_path'))
        except Exception as exc:
            result.update(error_type=type(exc).__name__,error=str(exc)[:300])
        result['finished_utc']=c.utc()
        c.exclusive(c.BASE/(mode+'-009.result.json'),c.encode(result))
        print(json.dumps({'mode':mode,'task_id':c.TASK,'state':result['state'],
                          'canonical_commit':result['canonical_commit'],'qualified':result['qualified']}))
        return 0 if result['qualified'] else 2

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--review-sha256',required=True)
    p.add_argument('--ingest',action='store_true')
    a=p.parse_args()
    return run('ingest' if a.ingest else 'dryrun',a.review_sha256)
if __name__=='__main__': raise SystemExit(main())
