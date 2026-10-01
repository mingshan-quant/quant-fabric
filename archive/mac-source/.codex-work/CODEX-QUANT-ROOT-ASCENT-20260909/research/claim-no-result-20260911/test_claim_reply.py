import ast
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
import uuid
from unittest.mock import patch
import qf_claim_reply_cache as cache

H=Path(__file__).resolve().parent

def methods(source):
    return {n.name:n for n in ast.parse(source).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}

class ClaimReplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.states={};self.commands=[]
        self.ns={'Path':Path,'fcntl':fcntl,'datetime':datetime,'timezone':timezone,'timedelta':timedelta,
          'uuid':uuid,'secrets':secrets,'hashlib':hashlib,'now_iso':lambda:datetime.now(timezone.utc).isoformat(),
          'TASK_CLAIM_LOCK':self.root/'claim.lock','TASKS_LEDGER':self.root/'tasks',
          'PROJECT_ROOT':self.root,'__file__':str(self.root/'main.py'),
          'latest_task_states':lambda:dict(self.states),'task_matches_worker':lambda t,n:t.get('target_node')==n,
          'task_lease_seconds':lambda t:900,'task_declared_runtime_pin_blockers':lambda *a:[],
          'parse_iso':lambda s:datetime.fromisoformat(s) if s else None,
          'classify_task_risk':lambda *a:'OBSERVABILITY_READ_ONLY',
          'task_worker_version_state':lambda *a:(True,''),
          'task_capability_state':lambda *a:(True,''),'task_dependencies_met':lambda *a:True,
          'worker_claim_gate':lambda *a:{'decision':'ALLOW'},'MAINTENANCE_TASK_TYPES':{'worker_self_update'}}
        def commit(command,kind,events,**kw):
            self.commands.append(command)
            for _,t in events:self.states[t['task_id']]=t
        self.ns['v8_submit_command']=commit
        m=methods((H/'main.replay.py').read_text())
        exec(compile(ast.Module(body=[m[n] for n in ('claim_task_atomically','replay_active_claim_reply')],type_ignores=[]),'actual_api_methods','exec'),self.ns)
        self.body=SimpleNamespace(node_id='local-01',worker_generation='fixture-generation')

    def claim(self,tid='fixture-task'):
        self.states.setdefault(tid,{'task_id':tid,'task_type':'worker_lease_continuity_canary',
            'target_node':'local-01','params':{},'status':'pending'})
        return self.ns['claim_task_atomically'](tid,'local-01','fixture-generation')

    def replay(self):return self.ns['replay_active_claim_reply'](self.body)

    def test_lost_response_recovers_exact_lease_not_new_execution(self):
        first=self.claim(); expiry=first['lease_expires_at']; commit_count=len(self.commands)
        again=self.replay()
        self.assertEqual(first['lease_token'],again['lease_token'])
        self.assertEqual(first['claim_id'],again['claim_id'])
        self.assertEqual(expiry,again['lease_expires_at'])
        self.assertEqual(len(self.commands),commit_count)
        self.assertFalse(again['new_claim_created'])

    def test_historical_no_cache_never_reissued(self):
        self.claim()
        for p in (self.root/'.claim_reply_cache').iterdir():p.unlink()
        self.assertEqual(self.replay()['reason'],'receipt_not_retained_or_invalid')
        self.assertEqual(self.claim('second'),{})

    def test_expired_and_old_generation(self):
        self.claim();t=self.states['fixture-task'];t['lease_expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        self.assertEqual(self.replay()['reason'],'expired_or_generation_mismatch')
        t['lease_expires_at']=(datetime.now(timezone.utc)+timedelta(seconds=900)).isoformat()
        self.body.worker_generation='different'
        self.assertEqual(self.replay()['reason'],'expired_or_generation_mismatch')

    def test_terminal_never_reopens(self):
        self.claim()
        for status in ('expired','completed','failed','superseded','stale_claim'):
            self.states['fixture-task']['status']=status
            self.assertIsNone(self.replay())
        self.assertEqual(len(self.commands),1)

    def test_gate_and_identity_still_deny(self):
        self.claim();self.ns['worker_claim_gate']=lambda *a:{'decision':'DENY'}
        self.assertEqual(self.replay()['reason'],'current_gate_denied')
        self.ns['worker_claim_gate']=lambda *a:{'decision':'ALLOW'}
        self.ns['task_declared_runtime_pin_blockers']=lambda *a:['pin_changed']
        self.assertEqual(self.replay()['reason'],'current_gate_denied')

    def test_multiple_active_never_choose_latest(self):
        self.claim();self.states['second']=dict(self.states['fixture-task'],task_id='second')
        self.assertEqual(self.replay()['reason'],'multiple_active_claims_fail_closed')

    def test_concurrent_grants_cannot_create_second_active(self):
        for i in range(8):self.states[str(i)]={'task_id':str(i),'status':'pending','target_node':'local-01','params':{}}
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda i:self.ns['claim_task_atomically'](str(i),'local-01','fixture-generation'),range(8)))
        self.assertEqual(sum(bool(r) for r in results),1)
        self.assertEqual(len(self.commands),1)

    def test_private_cache_and_tamper_fail_closed(self):
        self.claim();d=self.root/'.claim_reply_cache';p=next(d.iterdir())
        self.assertEqual(d.stat().st_mode & 0o777,0o700)
        self.assertEqual(p.stat().st_mode & 0o777,0o600)
        obj=json.loads(p.read_bytes());obj['lease_token']='0'*64;p.write_text(json.dumps(obj))
        with self.assertRaises(cache.ReplyUnavailable):cache.recover(d,self.states['fixture-task'])

    def test_symlink_and_world_readable_denied(self):
        self.claim();d=self.root/'.claim_reply_cache';p=next(d.iterdir());p.chmod(0o644)
        self.assertEqual(self.replay()['reason'],'receipt_not_retained_or_invalid')
        p.unlink();p.symlink_to(H/'source.txt')
        self.assertEqual(self.replay()['reason'],'receipt_not_retained_or_invalid')

    def test_cache_failure_consumes_no_claim(self):
        with patch.object(cache,'retain',side_effect=cache.ReplyUnavailable('injected')):
            with self.assertRaises(cache.ReplyUnavailable):self.claim()
        self.assertEqual(self.commands,[])
        self.assertEqual(self.states['fixture-task']['status'],'pending')

    def test_commit_failure_orphan_is_not_authority(self):
        self.ns['v8_submit_command']=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('injected_commit'))
        with self.assertRaises(RuntimeError):self.claim()
        self.assertIsNone(self.replay())
        cache.prune(self.root/'.claim_reply_cache',self.states)
        self.assertEqual(list((self.root/'.claim_reply_cache').iterdir()),[])

    def test_restart_recovers_same_issued_secret(self):
        first=self.claim();task=self.states['fixture-task']
        p=self.root/'fixture.json';p.write_text(json.dumps(task))
        code='import json,sys,hashlib;from pathlib import Path;import qf_claim_reply_cache as c;t=json.loads(Path(sys.argv[1]).read_text());print(hashlib.sha256(c.recover(Path(sys.argv[2]),t).encode()).hexdigest())'
        r=subprocess.run([sys.executable,'-c',code,str(p),str(self.root/'.claim_reply_cache')],cwd=H,capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0)
        self.assertEqual(r.stdout.strip(),hashlib.sha256(first['lease_token'].encode()).hexdigest())

    def test_only_intended_api_functions_changed(self):
        old=methods((H/'main.observation.py').read_text());new=methods((H/'main.replay.py').read_text())
        changed={n for n in old if ast.dump(old[n])!=ast.dump(new[n])}
        self.assertEqual(changed,{'claim_task_atomically','task_claim'})
        self.assertEqual(set(new)-set(old),{'replay_active_claim_reply'})
        endpoint=ast.unparse(new['task_claim'])
        self.assertLess(endpoint.index('require_node_auth'),endpoint.index('replay_active_claim_reply'))
        self.assertLess(endpoint.index('worker_runtime_generation_quarantine'),endpoint.index('replay_active_claim_reply'))

    def test_contract_change_fails_closed(self):
        self.claim();self.states['fixture-task']['params']={'changed':'intent'}
        self.assertEqual(self.replay()['reason'],'receipt_not_retained_or_invalid')

    def test_capability_withdrawal_fails_closed(self):
        self.claim();self.ns['task_capability_state']=lambda *a:(False,'withdrawn')
        self.assertEqual(self.replay()['reason'],'current_gate_denied')

    def test_restored_preimage_claim_and_fence_behavior(self):
        old=methods((H/'main.observation.py').read_text())
        self.ns['TaskResultRequest']=object
        exec(compile(ast.Module(body=[old[n] for n in ('claim_task_atomically','result_fence_state')],type_ignores=[]),'restored_preimage','exec'),self.ns)
        claim=self.claim()
        b=SimpleNamespace(claim_id=claim['claim_id'],lease_token=claim['lease_token'],worker_generation=claim['worker_generation'])
        self.assertEqual(self.ns['result_fence_state'](b,self.states['fixture-task']),(True,'lease_fence_match'))
        self.assertFalse((self.root/'.claim_reply_cache').exists())

if __name__=='__main__':unittest.main(verbosity=2)
