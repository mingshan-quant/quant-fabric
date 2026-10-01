#!/usr/bin/env python3
"""Local fixture-only negative tests. All temporary writes stay in storage/."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import subprocess
import time
import types
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE))
import capacity_guard as cap
import cleanup_candidates as clean

def module(filename,name):
    spec=importlib.util.spec_from_file_location(name,BASE/filename)
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
    return obj

proof=module('pre_mutation_consumer_proof.proposed.py','proof_test')
sys.modules['pre_mutation_consumer_proof']=proof
ret=module('maintenance_retention_v2.proposed.py','ret_test')
oldret=module('maintenance_retention_v2.live.py','ret_old')

class CapacityTests(unittest.TestCase):
    def current(self,used=60,available=40,inodes=1000000,free=800000):
        return {'at':86400,'used_bytes':used*cap.GIB,'available_bytes':available*cap.GIB,
                'total_bytes':110*cap.GIB,'reserved_bytes':10*cap.GIB,'inodes':inodes,'free_inodes':free}
    def history(self):
        return [dict(self.current(),at=t) for t in range(0,86400,3600)]
    def test_85_boundary(self):self.assertEqual(cap.evaluate(self.current(85,15))['state'],'WARN')
    def test_90_boundary(self):self.assertEqual(cap.evaluate(self.current(90,10))['state'],'CRITICAL')
    def test_reserved_blocks_excluded(self):self.assertEqual(cap.evaluate(self.current(85,15))['df_usage_percent'],85)
    def test_low_bytes_even_low_percent(self):self.assertEqual(cap.evaluate(self.current(3,3))['state'],'CRITICAL')
    def test_inode_pressure(self):self.assertEqual(cap.evaluate(self.current(free=90000))['state'],'CRITICAL')
    def test_unmeasured_growth_abstains(self):self.assertFalse(cap.evaluate(self.current())['admission_allowed'])
    def test_calibrated_small_admission(self):self.assertTrue(cap.evaluate(self.current(),self.history(),requested_bytes=cap.GIB)['admission_allowed'])
    def test_projected_usage(self):self.assertIn('projected_85_percent',cap.evaluate(self.current(),self.history(),requested_bytes=25*cap.GIB)['admission_blockers'])
    def test_peak_and_pending_reserve(self):self.assertEqual(cap.evaluate(self.current(),pending_bytes=2*cap.GIB,largest_state_bytes=3*cap.GIB)['reserve_bytes'],10*cap.GIB)
    def test_negative_request_rejected(self):
        with self.assertRaises(ValueError):cap.evaluate(self.current(),requested_bytes=-1)
    def test_nan_request_rejected(self):
        with self.assertRaises(ValueError):cap.evaluate(self.current(),requested_bytes=float('nan'))
    def test_bad_inode_sample(self):
        with self.assertRaises(ValueError):cap.evaluate(self.current(free=2000000))
    def test_short_growth_not_forecast(self):
        c=self.current();h=[dict(c,at=c['at']-65,used_bytes=c['used_bytes']-65536)]
        r=cap.evaluate(c,h);self.assertGreater(r['observed_peak_growth_bytes_per_second'],0);self.assertFalse(r['history_calibrated'])
    def test_unknown_inodes(self):self.assertFalse(cap.evaluate(self.current(inodes=0,free=0),self.history())['admission_allowed'])

class ApprovalTests(unittest.TestCase):
    def approval(self):
        return {'manifest_sha256':hashlib.sha256(b'{}').hexdigest(),'expires_unix':150,
                'producer_quiescence_confirmed':True,'consumer_scan_complete':True,'audit_release_confirmed':True,'approved_ids':['x']}
    def test_approval(self):clean.validate_approval(b'{}',self.approval(),100)
    def test_digest_drift(self):
        with self.assertRaises(RuntimeError):clean.validate_approval(b'other',self.approval(),100)
    def test_expired(self):
        with self.assertRaises(RuntimeError):clean.validate_approval(b'{}',self.approval(),200)
    def test_missing_quiescence(self):
        a=self.approval();a['producer_quiescence_confirmed']=False
        with self.assertRaises(RuntimeError):clean.validate_approval(b'{}',a,100)
    def test_protected_denied(self):
        for p in ('/opt/quant-fabric/08_backups/x','/etc/x-ui/x-ui.db','/var/log/journal/a','/opt/quant-fabric/14_ledgers/a'):
            self.assertFalse(clean.allowed(Path(p),True))
    def test_hardlink_denied(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            p=Path(d)/'a';p.write_bytes(b'test');(Path(d)/'b').hardlink_to(p)
            with self.assertRaises(RuntimeError):clean.snapshot(p)
    def test_symlink_denied(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            p=Path(d)/'a';p.write_bytes(b'test');q=Path(d)/'b';q.symlink_to(p)
            with self.assertRaises(RuntimeError):clean.snapshot(q)
    def test_changed_file_denied(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            p=Path(d)/'a';p.write_bytes(b'test');item=clean.snapshot(p);p.write_bytes(b'changed')
            with patch.object(clean,'allowed',return_value=True):
                with self.assertRaises(RuntimeError):clean.check_item(item,False,{'opened':set(),'producers':[],'unknowns':[]})
    def test_active_consumer_denied(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            p=Path(d)/'a';p.write_bytes(b'test');item=clean.snapshot(p)
            with patch.object(clean,'allowed',return_value=True):
                with self.assertRaises(RuntimeError):clean.check_item(item,False,{'opened':{str(p)},'producers':[],'unknowns':[]})
    def test_approved_fixture_delete_has_preimage_receipt(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            root=Path(d);own=root/'.codex-work'/clean.MISSION/'storage';own.mkdir(parents=True)
            p=root/'fixture.pyc';p.write_bytes(b'synthetic cache only');item=clean.snapshot(p);item['id']='fixture'
            ident={'platform':'Darwin','root':str(root),'host':'fixture'}
            m={'mission':clean.MISSION,'identity':ident,'created_unix':time.time(),'items':[item]}
            manifest=own/'manifest.json';manifest.write_text(json.dumps(m))
            a=self.approval();a.update(manifest_sha256=clean.digest(manifest),expires_unix=time.time()+120,approved_ids=['fixture'])
            approval=own/'approval.json';approval.write_text(json.dumps(a));receipt=own/'receipt.jsonl'
            args=['cleanup','--manifest',str(manifest),'--approval',str(approval),'--execute','--receipt',str(receipt)]
            with patch.object(clean,'MAC_ROOT',root),patch.object(clean,'identity',return_value=ident),patch.object(clean,'allowed',return_value=True),patch.object(clean,'consumers',return_value={'opened':set(),'producers':[],'unknowns':[]}),patch.object(sys,'argv',args),contextlib.redirect_stdout(io.StringIO()):clean.main()
            self.assertFalse(p.exists())
            events=[json.loads(line) for line in receipt.read_text().splitlines()]
            self.assertEqual([e['event'] for e in events],['PRE_DELETE','DELETED'])
            self.assertEqual(events[0]['item']['sha256'],item['sha256'])

class RetentionTests(unittest.TestCase):
    def test_patch_bundle_applies_to_exact_preimages(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            root=Path(d);a=root/'09_configs/hermes/scripts/maintenance_retention_v2.py';b=root/'10_scripts/pre_mutation_consumer_proof.py'
            a.parent.mkdir(parents=True);b.parent.mkdir(parents=True)
            a.write_bytes((BASE/'maintenance_retention_v2.live.py').read_bytes());b.write_bytes((BASE/'pre_mutation_consumer_proof.live.py').read_bytes())
            for name in ('consumer-proof.patch','capacity-guard.patch','retention.patch'):
                result=subprocess.run(['patch','-p1','-d',str(root)],input=(BASE/name).read_text(),text=True,capture_output=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(a.read_bytes(),(BASE/'maintenance_retention_v2.proposed.py').read_bytes())
            self.assertEqual(b.read_bytes(),(BASE/'pre_mutation_consumer_proof.proposed.py').read_bytes())
            self.assertEqual((root/'10_scripts/capacity_guard.py').read_bytes(),(BASE/'capacity_guard.py').read_bytes())
    def test_old_noargs_fails_before_writes(self):
        with patch.object(sys,'argv',['retention']),patch.object(Path,'mkdir',side_effect=AssertionError('write')),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:oldret.main()
            self.assertEqual(cm.exception.code,2)
    def test_new_noargs_audit_without_writes(self):
        with patch.object(sys,'argv',['retention']),patch.object(ret,'disk_state',return_value={'state':'OK'}),patch.object(Path,'mkdir',side_effect=AssertionError('write')),contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(ret.main(),0)
        self.assertEqual(json.loads(output.getvalue())['mode'],'audit')
    def test_economic_logs_excluded_from_recurring(self):
        with patch.object(Path,'exists',return_value=False):
            self.assertTrue(all(r['action']=='remove_file' for r in ret.recurring_actions()))
    def test_directory_lsof_shortcut_not_used(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            with patch.object(proof.Path,'exists',return_value=True),patch.object(proof.Path,'glob',return_value=[]),patch.object(proof.subprocess,'run',side_effect=AssertionError('directory lsof shortcut')):
                self.assertEqual(proof._open_references(Path(d)),([],[]))
    def test_fd_permission_error_is_unknown(self):
        fake=types.SimpleNamespace(__truediv__=None)
        class Proc:
            def __truediv__(self,other):return self
            def iterdir(self):raise PermissionError('fixture')
            def __str__(self):return '/proc/fixture'
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            with patch.object(proof.Path,'exists',return_value=False),patch.object(proof.Path,'glob',return_value=[Proc()]):
                hits,unknown=proof._open_references(Path(d))
                self.assertEqual(hits,[]);self.assertEqual(unknown[0]['reason'],'PermissionError')

if __name__=='__main__':unittest.main(verbosity=2)
