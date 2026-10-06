"""Synthetic private root, original atomic I/O and original two existing locks.
No Hub/queue/secret/provider/production writes. BASE overrides fixture identity only.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).parent/'candidate'))
import state_transaction as t

class Crash(BaseException):pass

class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.io,self.locks=t.modules(os.environ.get('QF_ADOPTION_R4_IO','/workspace/github-delivery-adoption-r4-20261006/candidate/installer.py'),
                                   os.environ.get('QF_ADOPTION_R4_LOCKS','/workspace/github-delivery-adoption-r4-20261006/candidate/adopt_r2.py'))
        raw={'10_scripts/hub_github_delivery.py':b'# synthetic receiver\n',
             '10_scripts/hub_cognitive_observer.py':b'# synthetic observer\n',
             '09_configs/github-delivery/receiver.json':t.encoded({'schema':'quant-fabric/hub-github-receiver-config/1',
                'enabled':True,'production_execution':False,'synthetic_private_field':'NOT_A_CREDENTIAL'})}
        raw[t.REPORT+'/receipt.json']=t.encoded({'transaction':t.PRIOR,
            'receiver_sha256':t.sha(raw['10_scripts/hub_github_delivery.py']),
            'config_sha256':t.sha(raw['09_configs/github-delivery/receiver.json']),
            'observer_sha256':t.sha(raw['10_scripts/hub_cognitive_observer.py'])})
        base={n:(len(b),t.sha(b),0o755 if 'observer.py' in n else 0o600) for n,b in raw.items()}
        for n,b in raw.items():self.io.atomic(self.root/n,b,base[n][2])
        old=t.encoded({'schema':'quant-fabric/github-receiver-install-transaction/3','transaction':t.PRIOR,'status':'COMMITTED'})
        self.io.atomic(self.root/t.REPORT/('transaction-'+t.PRIOR+'.json'),old)
        self.io.atomic(self.root/t.MARKER,t.MARKER_BYTES)
        self.outer=self.root/'existing-outer.lock';self.io.atomic(self.outer,b'')
        self.io.atomic(self.root/'11_packages/github-delivery/receiver.lock',b'')
        self.patcher=patch.multiple(t,BASE=base,PRIOR_JOURNAL_SHA=t.sha(old));self.patcher.start();self.addCleanup(self.patcher.stop)
        self.before=raw;self.shield=t.history_shield(self.root)
        self.images={n:b'# synthetic fixed candidate\n' for n in t.FILE_TARGETS}
        cfg=json.loads(raw['09_configs/github-delivery/receiver.json'])
        cfg.update(readonly_state={'schema':'synthetic binding','root':str(self.root),'source_dir':'synthetic',
            'python':'synthetic','python_sha256':'0'*64,'modules':{}},readonly_parent={},readonly_launch={})
        self.images['09_configs/github-delivery/receiver.json']=t.encoded(cfg)
        self.pins={n:t.sha(b) for n,b in self.images.items() if n!=t.REPORT+'/receipt.json'}
    def install(self,io=None):return t.install(self.root,self.images,self.pins,io or self.io,self.locks,outer=self.outer)
    def journal(self):return next(p for p in (self.root/t.REPORT).glob('transaction-*.json') if p.name!='transaction-'+t.PRIOR+'.json')
    def assert_old(self):
        for n,b in self.before.items():self.assertEqual((self.root/n).read_bytes(),b)
        self.assertFalse((self.root/t.PREFIX).exists());self.assertEqual(t.history_shield(self.root),self.shield)
    def fault_io(self,when,exception=Crash):
        original=self.io.atomic;counter=[0]
        def atomic(path,raw,mode=0o600):
            counter[0]+=1
            if when(path,raw,counter[0]):raise exception('synthetic bounded interruption')
            return original(path,raw,mode)
        return types.SimpleNamespace(atomic=atomic)
    def test_forward_complete_and_committed_recover_is_not_inverse(self):
        result=self.install();j=Path(result['transaction_path'])
        self.assertEqual(t.recover(self.root,j,self.io,self.locks,outer=self.outer)['verified_state'],'COMMITTED')
        self.assertEqual(t.history_shield(self.root),self.shield)
        for n in t.FILE_TARGETS-self.before.keys():self.assertEqual((self.root/n).read_bytes(),self.images[n])
    def test_private_config_fields_cannot_change(self):
        cfg=json.loads(self.images['09_configs/github-delivery/receiver.json']);cfg['synthetic_private_field']='changed'
        self.images['09_configs/github-delivery/receiver.json']=t.encoded(cfg)
        self.pins['09_configs/github-delivery/receiver.json']=t.sha(self.images['09_configs/github-delivery/receiver.json'])
        with self.assertRaisesRegex(ValueError,'PRIVATE_CONFIG'):self.install()
        self.assert_old()
    def test_current_config_cas_drift_rejected_before_journal(self):
        (self.root/'09_configs/github-delivery/receiver.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'CURRENT_BASE_CAS'):self.install()
        self.assertEqual(len(list((self.root/t.REPORT).glob('transaction-*.json'))),1)
    def test_forward_interruption_recover_retains_old_history(self):
        io=self.fault_io(lambda p,b,c:str(p).endswith('/parent/reader_process.py'))
        with self.assertRaises(Crash):self.install(io)
        j=self.journal();self.assertEqual(json.loads(j.read_bytes())['status'],'PREPARED')
        self.assertEqual(t.recover(self.root,j,self.io,self.locks,outer=self.outer)['status'],'RECOVERED_ROLLBACK');self.assert_old()
    def test_unknown_target_drift_is_held_not_compensated(self):
        with self.assertRaises(Crash):self.install(self.fault_io(lambda p,b,c:str(p).endswith('/parent/reader_process.py')))
        target=self.root/t.PREFIX/'child_entry.py';target.write_bytes(b'unknown')
        with self.assertRaisesRegex(ValueError,'UNKNOWN_FILE'):t.recover(self.root,self.journal(),self.io,self.locks,outer=self.outer)
        self.assertEqual(target.read_bytes(),b'unknown')
    def test_rollback_ack_failure_writes_no_targets_then_reack(self):
        original=self.io.atomic;failed=[False];rollback_targets=[]
        def atomic(p,b,mode=0o600):
            if str(p).endswith('/parent/reader_process.py') and not failed[0]:failed[0]=True;raise OSError('synthetic forward failure')
            if 'transaction-' in p.name and b'ROLLBACK_PREPARED' in b:raise OSError('synthetic durability ACK failure')
            if failed[0]:rollback_targets.append(str(p))
            return original(p,b,mode)
        with self.assertRaisesRegex(OSError,'durability ACK'):self.install(types.SimpleNamespace(atomic=atomic))
        self.assertEqual(rollback_targets,[])
        t.recover(self.root,self.journal(),self.io,self.locks,outer=self.outer);self.assert_old()
    def test_committed_drift_is_held(self):
        result=self.install();p=self.root/t.PREFIX/'reader/state_consumer.py';p.chmod(0o644)
        with self.assertRaisesRegex(ValueError,'UNKNOWN_FILE'):t.recover(self.root,Path(result['transaction_path']),self.io,self.locks,outer=self.outer)
        self.assertEqual(p.stat().st_mode&0o777,0o644)
    def test_unrecognized_entry_not_removed_on_recovery(self):
        with self.assertRaises(Crash):self.install(self.fault_io(lambda p,b,c:str(p).endswith('/parent/reader_process.py')))
        p=self.root/t.PREFIX/'unrecognized';p.write_bytes(b'KEEP')
        with self.assertRaisesRegex(ValueError,'UNRECOGNIZED'):t.recover(self.root,self.journal(),self.io,self.locks,outer=self.outer)
        self.assertEqual(p.read_bytes(),b'KEEP')
    def test_inner_lock_busy_uses_existing_locks(self):
        with self.locks.both_locks(self.root,self.outer):
            with self.assertRaisesRegex(ValueError,'CONTROL_CYCLE_BUSY'):self.install()
        self.assert_old()
    def test_inverse_is_new_transaction_with_new_binding(self):
        result=self.install();forward=Path(result['transaction_path']);original_j=forward.read_bytes()
        inverse=t.inverse(self.root,forward,self.io,self.locks,outer=self.outer);j=Path(inverse['transaction_path'])
        self.assertNotEqual(j,forward);self.assertEqual(forward.read_bytes(),original_j)
        for n,b in self.before.items():
            if n!=t.REPORT+'/receipt.json':self.assertEqual((self.root/n).read_bytes(),b)
        binding=json.loads((self.root/t.REPORT/'receipt.json').read_bytes())
        self.assertEqual(binding['transaction'],json.loads(j.read_bytes())['transaction'])
        self.assertEqual(binding['inverse_of'],json.loads(forward.read_bytes())['transaction'])
        self.assertFalse((self.root/t.PREFIX).exists());self.assertEqual(t.history_shield(self.root),self.shield)
        self.assertEqual(t.recover(self.root,j,self.io,self.locks,outer=self.outer)['verified_state'],'COMMITTED')
    def test_inverse_interruption_can_restore_forward(self):
        result=self.install();forward=Path(result['transaction_path']);binding=(self.root/t.REPORT/'receipt.json').read_bytes()
        io=self.fault_io(lambda p,b,c:str(p).endswith('hub_cognitive_observer.py'))
        with self.assertRaises(Crash):t.inverse(self.root,forward,io,self.locks,outer=self.outer)
        inverse=next(p for p in (self.root/t.REPORT).glob('transaction-*.json') if p not in (forward,self.root/t.REPORT/('transaction-'+t.PRIOR+'.json')))
        t.recover(self.root,inverse,self.io,self.locks,outer=self.outer)
        self.assertEqual((self.root/t.REPORT/'receipt.json').read_bytes(),binding)
        t.recover(self.root,forward,self.io,self.locks,outer=self.outer)
    def test_forged_journal_extra_target_rejected(self):
        result=self.install();p=Path(result['transaction_path']);j=json.loads(p.read_bytes());j['targets'][0]['path']='10_scripts/unowned.py'
        p.write_bytes(t.encoded(j))
        with self.assertRaisesRegex(ValueError,'EXACT_FIXED_TARGETS'):t.recover(self.root,p,self.io,self.locks,outer=self.outer)

if __name__=='__main__':unittest.main()
