"""Frozen-source disposable test: actual collector, Consumer, Feedback and rotation.

No production, network, systemd, credentials or Freqtrade engine is used. Runtime
preparation, account refresh, market quotes and systemd stop are local fixtures.
The SQL lock, original delivery, pending serialization, selection SQL/config CAS,
successor delivery and explicit old-record replay are the actual source methods.
"""
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import argparse, hashlib, json, os, sqlite3, sys, tempfile

FROZEN_COMMIT = 'bf49c2d0289faf9b133043571f0c9f0e344c8a52'
EXPECTED_SOURCE_SHA256 = {
    'executor/native_test_rotation.py': 'a2f3819233fafedd5f69ce80531ac1cf12ce649a5448829f19a1c0313498997d',
    'executor/read_delivery_v1.py': '729b76140f1b95d06dc9c17a0d7d8c47dbe8fb883af4a766d82ddeae242ccba7',
    'executor/feedback_v1.py': '5a90f8a5287fb33589baf56b49f6c02de1965f40729a3c7f45d04ac5e3f21759',
    'executor/freqtrade_consumer.py': '49e50f2756f126628af3e1fcef10a18589c93cfd68e7e05958a9206397155f9d',
    'executor/freqtrade_supervisor.py': '04a6b556d78424f6fb9700d4b8a6f29ec768fea69a815f6b241bd0b593027a58',
    'executor/intake_v1.py': '9708e566095c7b012b95b27818c8f4d2facc7f3e24f6b294f05d4478c93c8fd7',
}
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--repo-root',required=True,type=Path,
                    help='Checkout of frozen quant-fabric commit '+FROZEN_COMMIT)
parser.add_argument('--output',required=True,type=Path,help='Path for the disposable experiment JSON')
ARGS = parser.parse_args()
SOURCE = ARGS.repo_root.resolve(strict=True)
for relative, expected in EXPECTED_SOURCE_SHA256.items():
    candidate = SOURCE/relative
    actual = hashlib.sha256(candidate.read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit('Frozen source mismatch before imports: '+relative+' expected='+expected+' actual='+actual)
sys.path.insert(0, str(SOURCE))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from producer.contract_v1 import canonical, sha256
from executor.intake_v1 import Intake
from executor.freqtrade_consumer import Consumer, _json
from executor.feedback_v1 import Feedback, native_bytes
from executor import read_delivery_v1 as D, native_test_rotation as T
from executor import freqtrade_native_supervisor as N, freqtrade_supervisor as F
from executor import account_native_root as A

ACTOR = 'research-01'
NOW = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)


class Fixture:
    def __init__(self, root):
        self.root = root
        self.store = Intake(root/'14_ledgers/research_intake_v1')
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(serialization.Encoding.Raw,
                                             serialization.PublicFormat.Raw).hex()
        with self.store.connect() as c:
            c.execute('INSERT INTO producers VALUES(?,?,?)', (ACTOR, public, 'disposable'))
        self.consumer = Consumer(self.store, root/'14_ledgers/research_consumer_v1')
        self.service = Feedback(self.store, {ACTOR:[ACTOR]}, clock=lambda: NOW)
        self.old = self.make_record('a', '1', 3, 'RUNNING')
        self.new = self.make_record('b', '2', 0, 'PREPARED')
        self.cfg = root/'selection.json'
        (self.consumer.directory/'single_bot.lock').touch()

    def make_record(self, letter, run, count, status):
        r = {'package_sha256':letter*64,'run_id':'dry-'+run*32,
             'producer_id':ACTOR,'strategy_class':'DisposableFixture',
             'pairs':['ETH/USDT:USDT'],'mode':'DRYRUN',
             'account_execution_role':'ORIGINAL_STRATEGY',
             'account_gate_scope':{'environment':'TEST','live_enabled':False},
             'expires_at':'2026-12-05T00:00:00Z','params_mode':'NONE',
             'strategy_sha256':sha256(b'# disposable\n'),'config_sha256':sha256(b'{}')}
        base = self.consumer.directory/r['package_sha256']
        (base/'input/strategies').mkdir(parents=True)
        (base/'input/strategies/strategy.py').write_bytes(b'# disposable\n')
        (base/'input/config.json').write_bytes(b'{}')
        (base/'input/binding.json').write_bytes(_json(r))
        (base/'control').mkdir()
        state = base/'state'; state.mkdir()
        (state/'loaded_runtime.json').write_bytes(canonical({'started_at':NOW.isoformat()}))
        with sqlite3.connect(state/'trades.dryrun.sqlite') as c:
            c.execute('CREATE TABLE trades(id INTEGER,strategy TEXT,pair TEXT,is_open INTEGER,is_short INTEGER,open_date TEXT,close_date TEXT,amount REAL,open_rate REAL,leverage REAL,stake_amount REAL,fee_open_cost REAL,fee_close_cost REAL,fee_open_currency TEXT,fee_close_currency TEXT,close_profit_abs REAL,funding_fees REAL,timeframe INTEGER)')
            c.execute('CREATE TABLE orders(id INTEGER,ft_trade_id INTEGER,ft_pair TEXT,order_id TEXT,ft_order_side TEXT,filled REAL,amount REAL,status TEXT,ft_is_open INTEGER,order_date TEXT,average REAL)')
            for i in range(1,count+1):
                c.execute('INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (i,r['strategy_class'],r['pairs'][0],0,0,'2026-12-03T12:00:00Z',
                     '2026-12-03T13:00:00Z',0,100,1,100,.01,.01,'USDT','USDT',.98,0,60))
                for j, side, price, when in [(0,'buy',100,'2026-12-03T12:00:00Z'),(1,'sell',101,'2026-12-03T13:00:00Z')]:
                    c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (2*i+j,i,r['pairs'][0],f'dry_run_{i}_{side}',side,1,1,'closed',0,when,price))
        with self.consumer.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                (r['package_sha256'],r['run_id'],status,NOW.isoformat(),canonical(r)))
        assert self.consumer._authoritative(r) == r
        return r

    def observed(self, r):
        snap = F.collect_native(self.consumer.directory/r['package_sha256']/'state',r)
        return {'native_snapshot':snap, 'control':self.control(r,snap)}

    def control(self, r, snap):
        return {'run_id':r['run_id'],'package_sha256':r['package_sha256'],
                'snapshot_sha256':snap['snapshot_sha256'],'reconciliation':'PASS',
                'observed_at':NOW.isoformat().replace('+00:00','Z'),
                'account_gate':{'live_enabled':False},'new_entries_allowed':True}

    def deliver(self, r):
        obs = self.observed(r)
        return D.persist_feedback_snapshot(self.consumer,r,obs['native_snapshot'],obs['control'])

    def count(self):
        with self.store.connect() as c:
            return c.execute('SELECT COUNT(*) FROM research_feedback_events_v1').fetchone()[0]

    def pending(self, r):
        return self.consumer.directory/r['package_sha256']/'control/feedback_pending_v1.json'


def delivery_case(root):
    f = Fixture(root)
    with patch.dict(os.environ, QF_RESEARCH_FEEDBACK_V1='1'), \
         patch.object(D,'open_delivery',return_value=f.service):
        with f.store.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            first = f.deliver(f.old)
        assert first['state']=='PENDING_RETRY' and first['original_snapshot_retained']
        old_pending = f.pending(f.old).read_bytes()
        error = json.loads(f.pending(f.old).with_suffix('.error.json').read_bytes())
        before = f.count()
        successor = f.deliver(f.new)
        after_successor = f.count()
        old_intact = f.pending(f.old).read_bytes()==old_pending
        repaired = f.deliver(f.old)
        after_old_repair = f.count()
        duplicate = f.deliver(f.old)
    assert before==after_successor==0 and old_intact
    assert after_old_repair==3 and not f.pending(f.old).exists()
    assert duplicate['result']['persisted']==0 and duplicate['result']['duplicates']==3
    return dict(first=first,error=error,events_before=before,successor=successor,
        events_after_successor=after_successor,old_pending_unchanged=old_intact,
        explicit_old_record_repair=repaired,events_after_old_repair=after_old_repair,
        old_pending_removed=not f.pending(f.old).exists(),duplicate=duplicate)


def rotation_case(root):
    f = Fixture(root)
    pins = 'c'*64
    limits = N.NativeLimits(memory_bytes=256*1024**2,cpu_millis=500,pids=32,
        state_bytes=32*1024**2,uid=os.getuid(),python_entry='/never-executed',
        host_python_entry='/never-executed',release_root=str(SOURCE),readonly_runtime_mounts=(),
        hosts_path='/never-read',hosts_sha256=pins,resolv_path='/never-read',resolv_sha256=pins,
        ca_path='/never-read',allowed_binance_ips=(),ipv4_chain='DISPOSABLE',ipv6_chain='DISPOSABLE',
        local_preflight_sha256=pins,collector_source_sha256=pins)
    f.cfg.write_bytes(_json({'selected_package_sha256':f.old['package_sha256'],
                           'limits':asdict(limits),'preflight':{}}))
    supervisor = N.NativeSupervisor(f.consumer,limits)
    supervisor._inspect = Mock(return_value=None)
    observed = f.observed(f.old)
    observed_deliveries=[]
    real_delivery=D.persist_feedback_snapshot
    def record_delivery(*args,**kwargs):
        result=real_delivery(*args,**kwargs);observed_deliveries.append(result);return result
    with ExitStack() as s:
        s.enter_context(patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'))
        s.enter_context(patch.object(D,'open_delivery',return_value=f.service))
        s.enter_context(patch.object(D,'persist_feedback_snapshot',side_effect=record_delivery))
        s.enter_context(patch.object(N,'CONFIG',f.cfg))
        s.enter_context(patch.object(N,'_read',side_effect=lambda p,*a,**kw:Path(p).read_bytes()))
        s.enter_context(patch.object(T,'_candidate',return_value=f.new))
        s.enter_context(patch.object(T,'_prepare_state'))
        s.enter_context(patch.object(T,'_policy',return_value={}))
        s.enter_context(patch.object(N.NativeSupervisor,'plan',return_value={'plan_sha256':pins}))
        stop=s.enter_context(patch.object(T,'command'))
        s.enter_context(patch.object(F,'public_quotes',return_value={}))
        s.enter_context(patch.object(F,'risk_control',side_effect=lambda snap,quotes,r,prev:f.control(r,snap)))
        account=s.enter_context(patch.object(A,'NativeAccountRoot'))
        account.return_value.update.return_value={'live_enabled':False}
        with f.store.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            selected=T.consider(supervisor,f.old,observed,now=NOW)
        with f.consumer.connect() as c:
            status=c.execute('SELECT status FROM runs WHERE digest=?',(f.old['package_sha256'],)).fetchone()[0]
        selection=json.loads(f.cfg.read_bytes())['selected_package_sha256']
        phase=json.loads(T.transition_path(f.consumer.directory).read_bytes())['phase']
        after_rotation=f.count()
        pending=f.pending(f.old).read_bytes()
        successor=f.deliver(f.new)
        after_successor=f.count()
        remained=f.pending(f.old).read_bytes()==pending
        explicit_repair=f.deliver(f.old)
    assert observed_deliveries[0]['state']=='PENDING_RETRY'
    assert selected[0]==f.new and status=='STOPPED' and phase=='SELECTED'
    assert selection==f.new['package_sha256'] and after_rotation==after_successor==0 and remained
    assert f.count()==3
    return dict(final_delivery=observed_deliveries[0],old_run_status=status,
        phase=phase,successor_selected=selection==f.new['package_sha256'],
        simulated_systemd_calls=stop.call_count,events_after_rotation=after_rotation,
        successor_delivery=successor,events_after_successor=after_successor,
        old_pending_unchanged=remained,explicit_old_record_repair=explicit_repair,
        events_after_repair=f.count())


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='qf-cleanup-repro-') as tmp:
        root=Path(tmp)
        report={'frozen_commit':FROZEN_COMMIT,
            'source_sha256_verified_before_import':EXPECTED_SOURCE_SHA256,
            'scope':'Disposable DRYRUN branch; actual SQLite collector, write contention, delivery and rotation methods. Runtime preparation, market/account and OS boundaries use fixtures. No LIVE branch, real engine or trading; no claim that the observed production three trades lost feedback.',
            'repair_result_note':'The old pending snapshot is published first; the reported result belongs to the immediately following current-snapshot publish. Therefore persisted=0, duplicates=3 with total event count 0 -> 3 is expected.',
            'delivery':delivery_case(root/'delivery'), 'rotation':rotation_case(root/'rotation')}
    destination=ARGS.output.resolve()
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
