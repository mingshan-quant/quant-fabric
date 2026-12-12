"""Real temporary files, real Store/signatures, inert Hub; no crash certification."""
from pathlib import Path
import copy, json, os, stat, sys, tempfile, unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'core/producer'),str(ROOT),str(ROOT/'tests')]
import supply_core as S
import consume_feedback as F
import refresh_hub_status as IO
from feedback_state import Store
import test_r55_feedback_native_mini as Existing
Hub=Existing.Hub
entry=Existing.entry
from executor import account_native_client as Client, freqtrade_supervisor as Supervisor, freqtrade_bootstrap as Bootstrap


class Signer:
    def __init__(self,key):self.key=key;self.acks=[]
    def sign(self,message):
        if json.loads(message).get('domain')=='qf.research.feedback.ack.v1':self.acks.append(message)
        return self.key.sign(message)
    def public_key(self):return self.key.public_key()


class Publications(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.real_fsync=os.fsync;self.real_replace=os.replace;self.real_link=os.link

    def directory_fault(self,folder,enabled):
        def fsync(fd):
            info=os.fstat(fd)
            if enabled()and stat.S_ISDIR(info.st_mode)and folder.exists():
                target=folder.stat()
                if (info.st_dev,info.st_ino)==(target.st_dev,target.st_ino):raise OSError('inert_directory_fsync_failure')
            return self.real_fsync(fd)
        return patch.object(os,'fsync',side_effect=fsync)

    def test_replace_visible_before_failed_directory_barrier_never_returns_success(self):
        target=self.root/'new/deep/state.json';published=[]
        def replace(a,b):self.real_replace(a,b);published.append(Path(b))
        with patch.object(os,'replace',side_effect=replace),self.directory_fault(target.parent,lambda:target in published):
            with self.assertRaises(OSError):S.atomic(target,{'state':'pending'})
        self.assertEqual(json.loads(target.read_bytes()),{'state':'pending'})
        S.atomic(target,{'state':'pending'});self.assertFalse(list(target.parent.glob('.core-*')))

    def test_created_parent_failure_and_restart_like_retry_flush_existing_ancestors(self):
        target=self.root/'created/nested/value';parent=self.root/'created';seen=[]
        with self.directory_fault(parent,lambda:True),self.assertRaises(OSError):S.atomic_bytes(target,b'original')
        self.assertFalse(target.exists());self.assertTrue(parent.is_dir())
        def fsync(fd):
            info=os.fstat(fd)
            if stat.S_ISDIR(info.st_mode):seen.append((info.st_dev,info.st_ino))
            return self.real_fsync(fd)
        with patch.object(os,'fsync',side_effect=fsync):S.atomic_bytes(target,b'original')
        self.assertEqual(target.read_bytes(),b'original')
        for folder in (target.parent,parent,self.root):self.assertIn((folder.stat().st_dev,folder.stat().st_ino),seen)

    def test_append_retry_flushes_original_without_second_trial(self):
        path=self.root/'records/trials.jsonl';written=[]
        def fsync(fd):
            info=os.fstat(fd)
            if stat.S_ISREG(info.st_mode):written.append(True)
            return self.real_fsync(fd)
        with patch.object(os,'fsync',side_effect=fsync):S.append_once(path,{'attempt':'one'},'attempt','one')
        original=path.read_bytes()
        with self.directory_fault(path.parent,lambda:True),self.assertRaises(OSError):S.append_once(path,{'attempt':'one'},'attempt','one')
        self.assertFalse(S.append_once(path,{'attempt':'one'},'attempt','one'))
        self.assertEqual(path.read_bytes(),original);self.assertEqual(len(path.read_bytes().splitlines()),1)

    def test_link_visible_failure_recovers_same_original_without_republishing(self):
        target=self.root/'outbox/original.json';linked=[]
        def link(a,b):self.real_link(a,b);linked.append(Path(b))
        with patch.object(os,'link',side_effect=link),self.directory_fault(target.parent,lambda:bool(linked)):
            with self.assertRaises(OSError):S.exclusive(target,b'exact-original')
        self.assertEqual(target.read_bytes(),b'exact-original')
        with patch.object(os,'link',side_effect=AssertionError('must not republish original')):S.exclusive(target,b'exact-original')
        with self.directory_fault(target.parent,lambda:True),self.assertRaises(OSError):S.exclusive(target,b'exact-original')
        self.assertEqual(target.read_bytes(),b'exact-original')

    def test_three_live_hub_publishers_propagate_post_rename_directory_failure(self):
        for name,writer in [('account',Client.atomic),('supervisor',Supervisor._atomic),('bootstrap',Bootstrap.atomic)]:
            with self.subTest(name=name):
                folder=self.root/name;folder.mkdir();target=folder/'control.json';published=[]
                def replace(a,b):self.real_replace(a,b);published.append(Path(b))
                with patch.object(os,'replace',side_effect=replace),self.directory_fault(folder,lambda:target in published):
                    with self.assertRaises(OSError):writer(target,{'state':'original'})
                self.assertEqual(json.loads(target.read_bytes()),{'state':'original'})
                writer(target,{'state':'original'})

    def test_readonly_source_boundary_is_not_fsynced_or_used_to_hide_data_failure(self):
        data=self.root/'data';data.mkdir();source=self.root;real=os.statvfs;seen=[]
        def vfs(p):
            x=real(p)
            if Path(p)==source:
                class ReadOnly:f_flag=x.f_flag|os.ST_RDONLY
                return ReadOnly()
            return x
        def fsync(fd):
            i=os.fstat(fd)
            if stat.S_ISDIR(i.st_mode):seen.append((i.st_dev,i.st_ino))
            return self.real_fsync(fd)
        with patch.object(os,'statvfs',side_effect=vfs),patch.object(os,'fsync',side_effect=fsync):S.atomic_bytes(data/'value',b'one')
        self.assertNotIn((source.stat().st_dev,source.stat().st_ino),seen)
        with patch.object(os,'statvfs',side_effect=vfs),self.directory_fault(data,lambda:True),self.assertRaises(OSError):S.atomic_bytes(data/'other',b'two')

    def test_supervisor_failed_file_flush_keeps_old_gate_and_allows_safe_later_publish(self):
        target=self.root/'gate.json';Supervisor._atomic(target,{'state':'old'});old=target.read_bytes()
        def fsync(fd):
            if stat.S_ISREG(os.fstat(fd).st_mode):raise OSError('inert_file_fsync_failure')
            return self.real_fsync(fd)
        with patch.object(os,'fsync',side_effect=fsync),self.assertRaises(OSError):Supervisor._atomic(target,{'state':'new'})
        self.assertEqual(target.read_bytes(),old);self.assertFalse(target.with_suffix('.json.tmp').exists())
        Supervisor._atomic(target,{'state':'new'});self.assertEqual(json.loads(target.read_bytes()),{'state':'new'})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode),0o444)


class AckRecovery(unittest.TestCase):
    directory_fault=Publications.directory_fault
    # Reuse the real existing fixture setup, not its test methods/credit.
    def setUp(self):
        Existing.MiniTransport.setUp(self)
        self.real_fsync=os.fsync;self.real_replace=os.replace;self.real_link=os.link
        self.signer=Signer(self.key);self.hub=Hub(self.key,[entry(1)])
        S.append_once(self.root/'records/trials.jsonl',{'attempt':'prior-real-attempt'},'attempt','prior-real-attempt')
        self.trial_bytes=(self.root/'records/trials.jsonl').read_bytes()

    def page(self):return IO.native_signed_get('/api/research/feedback/0/64',signer=self.signer,opener_factory=lambda:self.hub)
    def ack(self):return IO._native_ack_pending(self.root,self.signer,lambda:self.hub)
    def unchanged(self):
        self.assertEqual((self.root/'records/trials.jsonl').read_bytes(),self.trial_bytes)
        self.assertEqual(len(S.load(self.root/'state/feedback_consumed.json')['receptions']),1)

    def test_visible_ack_metadata_failure_next_cycle_flushes_before_same_raw_POST(self):
        F.receive_transport_page(self.root,self.page(),0);published=[];target=self.root/'state/feedback_consumed.json'
        def replace(a,b):
            raw=Path(a).read_bytes();self.real_replace(a,b)
            if Path(b)==target:
                pending=json.loads(raw).get('metadata',{}).get('transport',{}).get('signed_cursor_v1',{}).get('pending_ack')
                if pending and pending.get('raw_ref')is not None:published.append(True)
        with patch.object(os,'replace',side_effect=replace),self.directory_fault(target.parent,lambda:bool(published)):
            with self.assertRaises(OSError):self.ack()
            self.assertIsNotNone(F.transport_cursor(self.root)['pending_ack']['raw_ref'])
            with self.assertRaises(OSError):self.ack()
            self.assertEqual(self.hub.ack_raw,[]);self.assertEqual(len(self.signer.acks),1)
        raw=F._transport_read(self.root,F.transport_cursor(self.root)['pending_ack']['raw_ref'])
        before=copy.deepcopy(S.load(target)['successor_followups']);self.ack()
        self.assertEqual(self.hub.ack_raw,[raw]);self.assertEqual(len(self.signer.acks),1)
        self.assertEqual(S.load(target)['successor_followups'],before);self.unchanged()

    def test_visible_key_commit_failure_cannot_SKIP_durability_on_replayed_page(self):
        raw=self.page();published=[];folder=Store(self.root).folder
        def replace(a,b):
            content=json.loads(Path(a).read_bytes());self.real_replace(a,b)
            if Path(b).parent==folder and content.get('receptions')is not None:published.append(True)
        with patch.object(os,'replace',side_effect=replace),self.directory_fault(folder,lambda:bool(published)):
            with self.assertRaises(OSError):F.receive_transport_page(self.root,raw,0)
            before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups'])
            F.receive_transport_page(self.root,raw,0)
            with self.assertRaises(OSError):self.ack()
            self.assertEqual(self.hub.ack_raw,[]);self.assertEqual(self.signer.acks,[])
        self.ack();self.assertEqual(len(self.signer.acks),1)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],before);self.unchanged()

    def test_linked_orphan_ACK_is_recovered_without_new_nonce_or_signature(self):
        F.receive_transport_page(self.root,self.page(),0);linked=[];folder=self.root/'state/feedback_transport_v1'
        def link(a,b):
            self.real_link(a,b)
            if Path(b).name.startswith('ack-'):linked.append(Path(b))
        with patch.object(os,'link',side_effect=link),self.directory_fault(folder,lambda:bool(linked)):
            with self.assertRaises(OSError):self.ack()
            self.assertIsNone(F.transport_cursor(self.root)['pending_ack']['raw_ref'])
            with self.assertRaises(OSError):self.ack()
            self.assertEqual(len(self.signer.acks),1);self.assertEqual(self.hub.ack_raw,[])
        self.assertEqual(len(linked),1);raw=linked[0].read_bytes();self.ack()
        self.assertEqual(self.hub.ack_raw,[raw]);self.assertEqual(len(self.signer.acks),1);self.unchanged()

    def test_missing_durable_disposition_never_releases_already_signed_ack(self):
        F.receive_transport_page(self.root,self.page(),0);raw=F.transport_ack_request(self.root,self.signer)
        key=next(k for k in S.load(self.root/'state/feedback_consumed.json')['receptions'])
        from feedback_state import _filename
        (Store(self.root).folder/_filename(key)).unlink()
        with self.assertRaisesRegex(ValueError,'feedback_ack_disposition_not_durable'):self.ack()
        self.assertEqual(self.hub.ack_raw,[]);self.assertEqual(len(self.signer.acks),1)
        self.assertEqual(F._transport_read(self.root,F.transport_cursor(self.root)['pending_ack']['raw_ref']),raw)

    def test_two_different_saved_ACKs_for_same_pending_prefix_hold_without_signing(self):
        F.receive_transport_page(self.root,self.page(),0);raw=F.transport_ack_request(self.root,self.signer)
        store,state,meta=F._transport_state(self.root);meta['pending_ack']['raw_ref']=None;store.commit_metadata(state)
        import contract_v1 as C
        body={k:v for k,v in json.loads(raw).items()if k!='signature'};body['nonce']='0'*32
        body['signature']=self.key.sign(C.canonical_bytes(body)).hex();other=C.canonical_bytes(body)
        self.assertNotEqual(raw,other);F._transport_file(self.root,'ack',other)
        with self.assertRaisesRegex(ValueError,'feedback_ack_orphan_ambiguous_inspect'):self.ack()
        self.assertEqual(self.hub.ack_raw,[]);self.assertEqual(len(self.signer.acks),1);self.unchanged()

    def test_Hub_rollback_with_two_transports_reuses_exact_confirmed_receipt_request(self):
        F.receive_transport_page(self.root,self.page(),0);raw=F.transport_ack_request(self.root,self.signer)
        import contract_v1 as C
        body={k:v for k,v in json.loads(raw).items()if k!='signature'};body['nonce']='0'*32
        body['signature']=self.key.sign(C.canonical_bytes(body)).hex();confirmed=C.canonical_bytes(body)
        store,state,meta=F._transport_state(self.root)
        meta['pending_ack']['raw_ref']=F._transport_file(self.root,'ack',confirmed);store.commit_metadata(state)
        self.ack();first=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups'])
        self.hub.ack=0;self.hub.cache={};F.transport_rewind_ack(self.root,0)
        F.receive_transport_page(self.root,self.page(),0);signatures=len(self.signer.acks);self.ack()
        self.assertEqual(self.hub.ack_raw,[confirmed,confirmed]);self.assertEqual(len(self.signer.acks),signatures)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first);self.unchanged()


if __name__=='__main__':unittest.main()
