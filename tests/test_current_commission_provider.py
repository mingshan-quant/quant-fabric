"""Synthetic protected-reader/Parent lifecycle only; no venue, keys or orders."""
from datetime import datetime,timedelta,timezone
import copy,hashlib,json,sqlite3,tempfile,threading,time,unittest
from pathlib import Path
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from executor.live_account_v1 import CommissionProvider,commission_policy
from executor.live_venue_v1 import BinanceReads,ReadError
from executor import freqtrade_native_supervisor as N

NOW=datetime(2026,11,15,tzinfo=timezone.utc)
PAIRS=['ETH/USDT:USDT','SOL/USDT:USDT']


class CurrentCommission(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.now=NOW;self.calls=[];self.fail=set()
        self.block=None;self.started=threading.Event()
        self.policy={'producer_id':'research-01','account_scope':['LIVE','binance','SYNTHETIC'],
            'reader_source_commit':'a'*40,'max_age_seconds':14400,
            'coverage':{'pairs':PAIRS,'source_refs':[{'path':'SYNTHETIC-node_research.json','bytes':99,'sha256':'b'*64}]}}
        self.record={'mode':'LIVE','run_id':'live-'+'c'*32,'package_sha256':'d'*64,'pairs':[PAIRS[0]],
            'account_gate_scope':{'environment':'LIVE','exchange':'binance','account_id':'SYNTHETIC',
                'credentials_file':'/SYNTHETIC/NEVER_READ','credentials_identity':{'synthetic':True}}}
        outer=self
        class Opener:
            def open(self,request,timeout):
                import urllib.parse
                assert request.method=='GET'
                u=urllib.parse.urlsplit(request.full_url);q=urllib.parse.parse_qs(u.query)
                assert u.netloc=='fapi.binance.com' and u.path=='/fapi/v1/commissionRate'
                outer.calls.append(q['symbol'][0]);outer.started.set()
                if outer.block is not None:outer.block.wait(2)
                if q['symbol'][0]in outer.fail:raise ReadError('live_read_network')
                raw=json.dumps({'symbol':q['symbol'][0],'makerCommissionRate':'.0002','takerCommissionRate':'.0005','rpiCommissionRate':'.00005'}).encode()
                return NSResponse(raw)
        def factory(path,*,credential_identity):
            self.assertEqual(path,'/SYNTHETIC/NEVER_READ');self.assertEqual(credential_identity,{'synthetic':True})
            with patch('executor.live_venue_v1.load_protected',return_value={'key':'SYNTHETIC_PRIVATE_KEY','secret':'SYNTHETIC_PRIVATE_SECRET'}):
                return BinanceReads(path,credential_identity=credential_identity,opener=Opener(),clock=lambda:self.now.timestamp())
        self.provider=CommissionProvider(self.root,self.policy,reader_factory=factory,clock=lambda:self.now)
        self.stop=threading.Event()

    def settle(self):
        if self.provider.thread is not None:self.provider.thread.join(3)
        self.assertFalse(self.provider.thread and self.provider.thread.is_alive())

    def test_readonly_bootstrap_without_trade_db_covers_new_coin_before_its_package(self):
        captured=self.provider.capture(self.record)
        self.assertFalse((self.root/'live_sources').exists())
        self.assertEqual(self.calls,['ETHUSDT','SOLUSDT'])
        self.assertNotIn(b'SYNTHETIC_PRIVATE',captured['raw'])
        self.assertEqual(set(captured['obtained_pairs']),set(PAIRS))
        self.assertEqual(self.provider.publish(captured),'RECEIVED')
        core_producer = Path(__file__).resolve().parents[1] / 'core' / 'producer'
        with patch.object(sys, 'path', [str(core_producer), *sys.path]):
            from forward_paper_prepare import execution_commission_projection
        template={PAIRS[1]:{'60':{'complete':True,'source_ref':'HISTORICAL_UNCHANGED',
            'long':{'funding_cost_rate':None},'short':{'funding_cost_rate':None}}}}
        out=execution_commission_projection(captured['raw'],template,producer='research-01',
            account_scope=self.policy['account_scope'],reader_source_commit='a'*40,at=NOW.isoformat())
        self.assertEqual(out[PAIRS[1]]['60']['long']['entry_fee_rate'],.0005)
        self.assertEqual(template[PAIRS[1]]['60']['source_ref'],'HISTORICAL_UNCHANGED')
        self.assertFalse(list(self.root.rglob('*.sqlite*')))

    def test_same_parent_collects_multiple_expiries_with_current_previous_only(self):
        originals=[]
        for offset in(0,7201,14402):
            self.now=NOW+timedelta(seconds=offset)
            self.assertEqual(self.provider.tick(self.record,self.stop),'READ_STARTED');self.settle()
            originals.append((self.root/'live_sources/COMMISSION_CURRENT.json').read_bytes())
            self.assertEqual(self.provider.tick(self.record,self.stop),'CURRENT')
        self.assertEqual(len(self.calls),6);self.assertEqual(len(set(originals)),3)
        self.assertEqual((self.root/'live_sources/COMMISSION_PREVIOUS.json').read_bytes(),originals[-2])
        self.assertEqual(set(x.name for x in (self.root/'live_sources').iterdir()),
            {'COMMISSION_CURRENT.json','COMMISSION_PREVIOUS.json','COMMISSION_STATE.json','COMMISSION_CURRENT.lock'})
        self.assertEqual(json.loads(originals[0])['original_sources'][0]['received_at'],'2026-11-15T00:00:00Z')

    def test_partial_and_total_failure_back_off_without_replacing_good_original(self):
        self.fail={'SOLUSDT'}
        self.assertEqual(self.provider.tick(self.record,self.stop),'READ_STARTED');self.settle()
        current=(self.root/'live_sources/COMMISSION_CURRENT.json').read_bytes()
        self.assertEqual(len(json.loads(current)['original_sources']),1)
        self.assertEqual(self.provider.tick(self.record,self.stop),'BACKOFF')
        self.now+=timedelta(seconds=11);self.fail={'SOLUSDT','ETHUSDT'}
        self.assertEqual(self.provider.tick(self.record,self.stop),'READ_STARTED');self.settle()
        self.assertEqual((self.root/'live_sources/COMMISSION_CURRENT.json').read_bytes(),current)
        self.assertEqual(json.loads((self.root/'live_sources/COMMISSION_STATE.json').read_bytes())['state'],'UNKNOWN_RETAIN_ORIGINAL')
        self.assertEqual(self.provider.tick(self.record,self.stop),'BACKOFF')

    def test_first_total_failure_persists_backoff_without_any_quote_or_trade_db(self):
        self.fail={'ETHUSDT','SOLUSDT'}
        self.assertEqual(self.provider.tick(self.record,self.stop),'READ_STARTED');self.settle()
        state=json.loads((self.root/'live_sources/COMMISSION_STATE.json').read_bytes())
        self.assertEqual(state['state'],'UNKNOWN_RETAIN_ORIGINAL')
        self.assertEqual(self.provider.tick(self.record,self.stop),'BACKOFF')
        self.assertFalse((self.root/'live_sources/COMMISSION_CURRENT.json').exists())
        self.assertFalse(list(self.root.rglob('*.sqlite*')))

    def test_pending_capture_cannot_replace_new_source_or_changed_policy(self):
        first=self.provider.capture(self.record);second=self.provider.capture(self.record)
        self.assertEqual(self.provider.publish(first),'RECEIVED')
        self.assertEqual(self.provider.publish(second),'WAIT_CURRENT_SOURCE_CHANGED')
        proposed=copy.deepcopy(self.policy);self.provider.current_policy=lambda:proposed
        third=self.provider.capture(self.record);proposed['max_age_seconds']=7200
        self.assertEqual(self.provider.publish(third),'WAIT_PROVIDER_CONFIGURATION_CHANGED')
        self.assertEqual((self.root/'live_sources/COMMISSION_CURRENT.json').read_bytes(),first['raw'])

    def test_candidate_has_separate_carrier_lock_and_compare_and_swap(self):
        import fcntl
        old=self.provider.capture(self.record)
        self.assertEqual(self.provider.publish(old),'RECEIVED')
        policy=dict(self.policy,reader_source_commit='f'*40)
        candidate=CommissionProvider(self.root,policy,reader_factory=self.provider.reader_factory,
                                     clock=self.provider.clock,candidate=True)
        first=candidate.capture(self.record)
        stale=candidate.capture(self.record)
        source=self.root/'live_sources/COMMISSION_CURRENT.json'
        state=self.root/'live_sources/COMMISSION_STATE.json'
        before_state=state.read_bytes()
        with self.assertRaisesRegex(ReadError,'commission_source_capture_binding'):
            candidate.publish(old)
        altered=copy.deepcopy(first)
        altered['raw']=old['raw']
        with self.assertRaisesRegex(ReadError,'commission_source_capture_binding'):
            candidate.publish(altered)
        with (self.root/'live_sources/COMMISSION_CURRENT.lock').open('rb') as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(candidate.publish(first),'RECEIVED')
        self.assertEqual(source.read_bytes(),old['raw'])
        self.assertEqual(state.read_bytes(),before_state)
        self.assertEqual((self.root/'live_sources/COMMISSION_CANDIDATE.json').read_bytes(),first['raw'])
        self.assertEqual(candidate.publish(stale),'WAIT_CURRENT_SOURCE_CHANGED')
        self.now+=timedelta(seconds=1)
        refreshed=self.provider.capture(self.record)
        self.assertEqual(self.provider.publish(refreshed),'RECEIVED')
        self.assertEqual((self.root/'live_sources/COMMISSION_CANDIDATE.json').read_bytes(),first['raw'])
        with self.assertRaisesRegex(ReadError,'commission_source_candidate_flag'):
            CommissionProvider(self.root,policy,candidate='true')

    def test_invalid_scope_or_missing_explicit_age_never_loads_credentials(self):
        bad=copy.deepcopy(self.policy);bad.pop('max_age_seconds')
        with self.assertRaisesRegex(ReadError,'commission_source_policy'):commission_policy(bad)
        record=copy.deepcopy(self.record);record['account_gate_scope']['account_id']='FOREIGN'
        with self.assertRaisesRegex(ReadError,'commission_source_account_scope'):self.provider.capture(record)
        self.assertEqual(self.calls,[]);self.assertFalse((self.root/'live_sources').exists())

    def test_interrupted_cache_publication_can_retry_without_reusing_fixed_temporary(self):
        first=self.provider.capture(self.record)
        self.assertEqual(self.provider.publish(first),'RECEIVED')
        self.now+=timedelta(seconds=7201)
        second=self.provider.capture(self.record)
        with patch('executor.account_native_client.os.replace',side_effect=OSError('SYNTHETIC_RENAME_FAILURE')):
            with self.assertRaises(OSError):self.provider.publish(second)
        self.assertEqual((self.root/'live_sources/COMMISSION_CURRENT.json').read_bytes(),first['raw'])
        self.assertFalse(list((self.root/'live_sources').glob('.account-*')))
        # A SIGKILL orphan is not a published quote and cannot own future writes.
        orphan=self.root/'live_sources/.account-interrupted';orphan.write_bytes(b'PARTIAL')
        self.assertEqual(self.provider.publish(self.provider.capture(self.record)),'RECEIVED')
        current=(self.root/'live_sources/COMMISSION_CURRENT.json').read_bytes()
        self.assertNotEqual(current,first['raw'])
        self.assertEqual(json.loads(current)['original_sources'][0]['received_at'],'2026-11-15T02:00:01Z')

    def test_parent_observation_continues_while_quote_read_is_in_flight(self):
        self.block=threading.Event();record=copy.deepcopy(self.record)
        (self.root/record['package_sha256']/'control').mkdir(parents=True)
        consumer=NS(directory=self.root,_authoritative=lambda r:r)
        supervisor=N.NativeSupervisor(consumer,NS())
        supervisor._inspect=Mock(return_value={'ActiveState':'active'});supervisor.plan=Mock(return_value={});supervisor._verify_unit=Mock()
        def observed(r):
            self.assertTrue(self.started.wait(1));self.assertTrue(self.provider.thread.is_alive())
            self.stop.set();return {'native_snapshot':None,'control':{}}
        supervisor.observe_once=observed
        try:
            with patch('executor.keyless_test_incident_v1.load_optional',return_value=None),patch.object(N,'_start_identity',return_value='f'*64),\
                 patch('executor.live_account_v1.CommissionProvider',return_value=self.provider):
                started=time.monotonic();supervisor.serve(record,self.stop,local_preflight={},commission_source=self.policy)
                self.assertLess(time.monotonic()-started,1)
            self.assertEqual(self.provider.tick(record,self.stop),'STOPPED')
        finally:self.block.set();self.settle()
        self.assertFalse((self.root/'live_sources/COMMISSION_CURRENT.json').exists())


class NSResponse:
    status=200
    def __init__(self,raw):self.raw=raw
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self,n):return self.raw[:n]
