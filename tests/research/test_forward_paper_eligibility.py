"""Hermetic synthetic original rows/SQLite/captures, not SDK or live evidence."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
import base64,copy,hashlib,json,sqlite3,sys,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import forward_paper_eligibility as M


def stamp(minute):return(datetime(2026,11,12,tzinfo=timezone.utc)+timedelta(minutes=minute)).isoformat()
def digest(body,core=False):
    kw=dict(sort_keys=True,allow_nan=False)
    if core:kw.update(ensure_ascii=False,separators=(',',':'))
    return hashlib.sha256(json.dumps(body,**kw).encode()).hexdigest()


class LegacyNativeFunding(unittest.TestCase):
    def test_supported_reader_does_not_change_capture_provenance(self):
        registration = "original-comparison"
        original = {"native_engine": "2026.10", "as_of": stamp(30)}
        funding = {"status": "COMPLETE", "registration_record_id": registration,
                   "capture_asof": original["as_of"]}
        mismatch = dict(original, native_engine="2026.11")
        for version, supported in (("2026.10", True), ("2026.11", True), ("2026.12", False)):
            with self.subTest(version=version), patch.dict(
                    sys.modules, freqtrade=SimpleNamespace(__version__=version)):
                self.assertIs(M._bound_native_paper_funding(
                    original, original, original, funding, registration), supported)
                self.assertFalse(M._bound_native_paper_funding(
                    original, mismatch, original, funding, registration))


class ForwardEligibility(unittest.TestCase):
    def write(self,name,value):
        path=self.root/name;path.write_text(json.dumps(value,sort_keys=True,allow_nan=False));return path
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name).resolve()
        self.pairs=['ETH/USDT:USDT','SOL/USDT:USDT'];self.rows=[];self.algorithms={}
        policy=dict(kind='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION',minimum_completed_paper_rounds=10,
            net_after_cost_positive=True,beats_same_input_rule_baseline=True,cost_complete=True,
            maximum_drawdown_source='existing_account_drawdown_fraction')
        original=self.row(M.EXPERIMENT,dict(classification='FORWARD_PREREGISTRATION',experiment_id=M.EXPERIMENT,
            at=stamp(0),pairs=self.pairs,targets_minutes=[5,15,60,240],simulation_seed={'equity':'100'},promotion=policy),core=True)
        self.addCleanup(patch.stopall);patch.object(M,'ORIGIN',original['record_id']).start()
        self.budget=dict(dry_run_wallet=100.,max_open_trades=2,stake_amount='unlimited',tradable_balance_ratio=1)
        base=self.row(M.BASELINE,dict(parent_experiment=M.EXPERIMENT,budget=self.budget,hold_minutes=60))
        method=dict(registered_at=stamp(.5),start=stamp(1),end=stamp(14*24*60))
        last=self.row(M.BASELINE,dict(parent_experiment=M.EXPERIMENT,budget=self.budget,prospective_comparison=method),parent=base['record_id'])
        self.ledger=self.write('ledger.json',{'rows':self.rows})
        self.registration=self.write('registration.json',dict(method=method,original_ledger_record=last))
        sources=[]
        for pair in self.pairs:
            raw=json.dumps(dict(symbol=pair.split('/')[0]+'USDT',makerCommissionRate='.0002',takerCommissionRate='.0005')).encode()
            sources.append(dict(body_base64=base64.b64encode(raw).decode(),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
        self.commission=self.write('commission.json',dict(original_sources=sources))
        self.fee_sha=hashlib.sha256(self.commission.read_bytes()).hexdigest();self.accounts={}
        for i,arm in enumerate(M.ARMS):
            path=self.root/f'arm{i}.sqlite'
            with sqlite3.connect(path)as db:
                db.execute('CREATE TABLE trades(id INTEGER PRIMARY KEY,pair TEXT,timeframe INTEGER,strategy TEXT,is_open INTEGER,is_short INTEGER,open_date TEXT,close_date TEXT,fee_open REAL,fee_close REAL,fee_open_cost REAL,fee_close_cost REAL,funding_fees REAL,close_profit_abs REAL)')
                db.execute('CREATE TABLE orders(ft_trade_id INTEGER,ft_pair TEXT,order_id TEXT,filled REAL,ft_is_open INTEGER,status TEXT,average REAL,ft_order_side TEXT)')
                for n in range(1,11 if i==0 else 3):
                    pair=self.pairs[n%2];opened=stamp(n-1);closed=stamp(n-.5);profit=.1 if i==0 else 0
                    db.execute('INSERT INTO trades VALUES(?,?,1,?,0,0,?,?,.0005,.0005,.05,.05,0,?)',(n,pair,'QFMinuteMultiTarget',opened,closed,profit))
                    for side in('buy','sell'):db.execute('INSERT INTO orders VALUES(?,?,?,1,0,?,100,?)',(n,pair,f'dry_run_{side}_{n}','closed',side))
            self.accounts[arm]=dict(snapshot_path=str(path),snapshot_bytes=path.stat().st_size,
                snapshot_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),pairs=self.pairs,
                public_config=dict(self.budget,dry_run=True,timeframe='1m',qf_freqai=dict(trade_horizon=60,rule_baseline=(i==1))))
        self.public=self.write('public.json',dict(at=stamp(12),accounts=self.accounts))
        self.start=self.write('start.json',self.snapshot(1))
        self.end=self.write('end.json',self.snapshot(12))
        self.risk=self.write('risk.json',dict(drawdown_fraction='.20'))
        self.history=self.write('history.json',dict(observations=[self.snapshot(i)for i in range(13)]))
        self.args=dict(ledger_path=self.ledger,record_digest_algorithms=self.algorithms,registration_path=self.registration,
            start_path=self.start,end_path=self.end,public_sources_path=self.public,commission_path=self.commission,
            risk_path=self.risk,equity_history_path=self.history)
    def row(self,experiment,result,core=False,parent=None):
        body=dict(classification='FREQAI_EXPERIMENT_CORRECTION'if parent else'FREQAI_EXPERIMENT',experiment_id=experiment,result=result)
        if parent:body['correction_of']=parent
        body['record_id']=digest(body,core);self.rows.append(body)
        self.algorithms[body['record_id']]='CORE_CANONICAL_V1'if core else'FREQAI_DEFAULT_JSON_V1';return body
    def snapshot(self,minute):
        arms={}
        for i,arm in enumerate(M.ARMS):
            arms[arm]=dict(initial_wallet=100.,closed_profit_abs=min(minute,10)*.1 if i==0 else 0.,open_positions=[],source_ref='TEST_NATIVE',
                cost_source=dict(complete=True,as_of=stamp(minute),fee_source_ref='TEST_COMMISSION#'+self.fee_sha,funding_source_ref='TEST_FUNDING_ASOF'))
        return dict(as_of=stamp(minute),price_at=stamp(minute),price_timeframe='1m',prices={p:100 for p in self.pairs},price_source_ref='TEST_COMMON_PRICES',arms=arms)
    def evaluate(self,**kw):return M.read_plan(**dict(self.args,**kw))
    def change_db(self,sql):
        account=self.accounts[M.ARMS[0]];path=Path(account['snapshot_path'])
        with sqlite3.connect(path)as db:db.execute(sql)
        account.update(snapshot_bytes=path.stat().st_size,snapshot_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts))

    def test_derives_TEST_only_from_raw_rows_without_writes_or_equal_entry_pairing(self):
        before={p:p.read_bytes()for p in self.root.iterdir()};result=self.evaluate()
        self.assertEqual(result['state'],'READY_TEST_VALIDATION',result)
        q=result['validation'];self.assertEqual(q['completed_paper_rounds'],10)
        self.assertEqual(q['decision'],'TEST');self.assertFalse(q['counts_as_trial'])
        self.assertEqual(q['economic_qualification'],'NOT_GRANTED');self.assertGreater(q['relative_return_difference'],0)
        self.assertEqual({p:p.read_bytes()for p in self.root.iterdir()},before)

    def test_nine_real_rounds_never_take_producer_PASS_or_forecast_count(self):
        self.change_db('DELETE FROM trades WHERE id=10')
        end=json.loads(self.end.read_text());end.update(status='PASS',completed_rounds=1000)
        self.write('end.json',end);result=self.evaluate()
        self.assertEqual(result['metrics']['completed_paper_rounds'],9)
        self.assertFalse(result['checks']['sample_sufficient']);self.assertIsNone(result['validation'])
        self.assertIn('endpoint_and_database_differ',result['missing'])

    def test_full_rows_and_explicit_original_digest_algorithm_required(self):
        for defect in('algorithm','changed','parent'):
            with self.subTest(defect=defect):
                rows=copy.deepcopy(self.rows);algs=dict(self.algorithms)
                if defect=='algorithm':algs[rows[0]['record_id']]='AUTO'
                elif defect=='changed':rows[0]['result']['status']='PASS'
                else:rows.pop(1)
                path=self.write('bad_ledger.json',{'rows':rows})
                self.assertEqual(self.evaluate(ledger_path=path,record_digest_algorithms=algs)['state'],'WAIT')
        journal=self.root/'original.jsonl';journal.write_text(''.join(json.dumps(r)+'\n'for r in self.rows))
        self.assertEqual(self.evaluate(ledger_path=journal)['state'],'READY_TEST_VALIDATION')

    def test_missing_fills_or_native_cost_is_unknown_even_with_valid_snapshot_hash(self):
        self.change_db("DELETE FROM orders WHERE ft_trade_id=1 AND ft_order_side='sell'")
        self.assertIn('native_round_not_closed',self.evaluate()['missing'])
        self.change_db('UPDATE trades SET funding_fees=NULL WHERE id=2')
        self.assertIsNone(self.evaluate()['validation'])

    def test_hash_without_original_commission_body_or_changed_DB_cannot_pass(self):
        original=self.commission.read_bytes()
        self.write('commission.json',dict(original_sources=[{'sha256':'a'*64,'bytes':123}]))
        self.assertEqual(self.evaluate()['state'],'WAIT')
        self.commission.write_bytes(original)
        with sqlite3.connect(self.accounts[M.ARMS[0]]['snapshot_path'])as db:db.execute('UPDATE trades SET close_profit_abs=999 WHERE id=1')
        self.assertIn('native_snapshot_changed',self.evaluate()['missing'])

    def test_missing_or_two_endpoint_DD_is_not_closed_balance_drawdown(self):
        result=self.evaluate(equity_history_path=None)
        self.assertEqual(result['state'],'WAIT');self.assertNotIn('drawdown_fraction',result['metrics'])
        self.write('history.json',dict(observations=[self.snapshot(0),self.snapshot(12)],drawdown=0,status='PASS'))
        self.assertIn('equity_minute_missing',self.evaluate()['missing'])

    def test_declared_risk_original_rejects_new_bytes_even_with_fresh_observations(self):
        expected=hashlib.sha256(self.risk.read_bytes()).hexdigest()
        self.assertEqual(self.evaluate(risk_original_sha256=expected)['state'],'READY_TEST_VALIDATION')
        self.write('risk.json',dict(drawdown_fraction='.99'))
        changed=self.evaluate(risk_original_sha256=expected)
        self.assertEqual(changed['missing'],['original_drawdown_policy_changed'])
        self.assertIsNone(changed['validation'])

    def test_paper_analysis_profile_passes_its_declared_risk_original(self):
        from qf.research.paper_forward_comparison import _observe_qualification
        expected=hashlib.sha256(self.risk.read_bytes()).hexdigest()
        profile=self.write('profile.json',dict(
            {name:str(value) if isinstance(value,Path) else value for name,value in self.args.items()},
            risk_original_sha256=expected))
        self.write('risk.json',dict(drawdown_fraction='.99'))
        output=self.root/'analysis.json'
        current=self.write('current.json',dict(json.loads(self.public.read_bytes()),
            **json.loads(self.end.read_bytes())))
        _observe_qualification(profile,self.registration,self.start,current,output,stamp(12))
        report=json.loads(output.read_bytes())
        self.assertEqual(report['missing'],['original_drawdown_policy_changed'])
        self.assertEqual(report['signing_authorization'],'NOT_GRANTED')

    def test_interior_open_loss_exceeds_original_DD_despite_positive_endpoints(self):
        history=[self.snapshot(i)for i in range(13)];middle=history[5]
        middle['arms'][M.ARMS[0]]['open_positions']=[dict(trade_id=6,pair=self.pairs[0],rate=100,native_total_profit_abs=-40,
            native_profit_abs=-40,native_realized_profit_abs=0,native_fee_open_cost=.05,native_fee_close_rate=.0005,native_funding_fees=0)]
        self.write('history.json',dict(observations=history));result=self.evaluate()
        self.assertGreater(result['metrics']['drawdown_fraction'],.39)
        self.assertFalse(result['checks']['drawdown_within_original_limit']);self.assertIsNone(result['validation'])

    def test_endpoint_and_budget_are_read_not_accepted_as_aggregate_PASS(self):
        self.accounts[M.ARMS[0]]['public_config']['max_open_trades']=20
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts,status='PASS'))
        self.assertIn('comparable_risk_budget_missing',self.evaluate()['missing'])
        self.accounts[M.ARMS[0]]['public_config']['max_open_trades']=2
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts))
        end=self.snapshot(12);end['arms'][M.ARMS[0]]['closed_profit_abs']=999;self.write('end.json',end)
        self.assertIn('endpoint_and_database_differ',self.evaluate()['missing'])

    def test_rule_baseline_is_bound_to_original_public_configuration(self):
        self.accounts[M.ARMS[1]]['public_config']['qf_freqai']['rule_baseline']=False
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts,status='PASS'))
        self.assertIn('original_rule_baseline_missing',self.evaluate()['missing'])

    def bound_inputs(self):
        for arm,account in self.accounts.items():
            path=Path(account.get('snapshot_path') or account['active_db_path'])
            with sqlite3.connect(path)as db:
                for declaration in ('amount REAL DEFAULT 1','open_rate REAL DEFAULT 100',
                        'close_rate REAL DEFAULT 100','interest_rate REAL DEFAULT 0',
                        'trading_mode TEXT DEFAULT "FUTURES"','realized_profit REAL DEFAULT 0'):
                    db.execute('ALTER TABLE trades ADD COLUMN '+declaration)
                db.execute('UPDATE trades SET close_rate=100+close_profit_abs,realized_profit=close_profit_abs')
                db.execute('ALTER TABLE orders ADD COLUMN remaining REAL DEFAULT 0')
            if 'snapshot_path' in account:
                account.update(snapshot_bytes=path.stat().st_size,snapshot_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        public=json.loads(self.public.read_bytes())
        self.write('public.json',dict(public,accounts=self.accounts))
        prices=self.write('prices.json',dict(pairs={p:[dict(date=stamp(n),high=100.2,low=99.9)for n in range(12)]for p in self.pairs}))
        funding=self.write('funding.json',{p:dict(query=dict(symbol=p.split('/')[0]+'USDT',limit=1000,
            startTime=int(datetime.fromisoformat(stamp(0)).timestamp()*1000),
            endTime=int(datetime.fromisoformat(stamp(12)).timestamp()*1000)),result=[])for p in self.pairs})
        def fake_native(row,rate):
            value=round(rate-row['open_rate'],8)
            return SimpleNamespace(profit_abs=value,total_profit=value+(row.get('realized_profit')or 0))
        return dict(price_path=prices,funding_history_path=funding,equity_history_path=None,profit_for=fake_native)

    def test_original_extrema_can_bound_DD_without_inventing_equity_history(self):
        inputs=self.bound_inputs();result=self.evaluate(**inputs)
        self.assertEqual(result['state'],'READY_TEST_VALIDATION',result)
        self.assertLess(result['metrics']['drawdown_upper_bound'],.20)
        self.assertNotIn('drawdown_fraction',result['metrics'])
        self.assertEqual(result['metrics']['drawdown_mark_granularity'],'completed_1m_HIGH_LOW_ENVELOPE')

    def test_forged_open_native_profit_is_not_accepted_from_endpoint_aggregate(self):
        inputs=self.bound_inputs();account=self.accounts[M.ARMS[0]]
        with sqlite3.connect(account['snapshot_path'])as db:
            db.execute('INSERT INTO trades SELECT 11,pair,timeframe,strategy,1,is_short,?,NULL,fee_open,fee_close,fee_open_cost,NULL,funding_fees,NULL,amount,open_rate,NULL,interest_rate,trading_mode,0 FROM trades WHERE id=1',(stamp(10),))
        path=Path(account['snapshot_path']);account.update(snapshot_bytes=path.stat().st_size,snapshot_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts))
        end=self.snapshot(12);end['arms'][M.ARMS[0]]['open_positions']=[dict(trade_id=11,pair=self.pairs[1],
            rate=100,native_total_profit_abs=999,native_fee_open_cost=.05,native_fee_close_rate=.0005,native_funding_fees=0)]
        self.write('end.json',end)
        self.assertIn('endpoint_native_profit_changed',self.evaluate(**inputs)['missing'])

    def active(self):
        self.writers={}
        for arm,a in self.accounts.items():
            path=a.pop('snapshot_path');a.pop('snapshot_sha256');a.pop('snapshot_bytes')
            db=sqlite3.connect(path);db.execute('PRAGMA journal_mode=WAL');self.addCleanup(db.close);self.writers[arm]=db
            a.update(source_kind='ACTIVE_NATIVE_SQLITE',active_db_path=path)
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts))

    def test_active_WAL_uses_real_ro_transactions_and_no_primary_file_hash(self):
        self.active();read=Path.read_bytes;connect=sqlite3.connect;uris=[]
        def no_db_hash(path):
            self.assertNotIn(str(path),[a['active_db_path']for a in self.accounts.values()]);return read(path)
        def ro(*a,**kw):uris.append(a[0]);return connect(*a,**kw)
        with patch.object(Path,'read_bytes',no_db_hash),patch.object(M.sqlite3,'connect',side_effect=ro):result=self.evaluate()
        self.assertEqual(result['state'],'READONLY_ANALYSIS_READY',result)
        self.assertTrue(all(u.endswith('?mode=ro')for u in uris));self.assertEqual(len(uris),4)
        refs=[r for r in result['source_refs']if r.get('source_kind')=='ACTIVE_NATIVE_SQLITE']
        self.assertEqual(len(refs),2);self.assertTrue(all(r['mutable']and 'logical_sha256'in r and 'sha256'not in r for r in refs))
        self.assertTrue(result['requires_fresh_freeze_before_signing']);self.assertIsNone(result['validation'])
        self.assertEqual(result['signing_authorization'],'NOT_GRANTED');self.assertTrue(result['not_frozen'])
        self.assertEqual(result['source_custody'],'ACTIVE_READ_ONLY_TRANSACTION_NOT_FROZEN')

    def test_active_later_WAL_commit_changes_logic_not_main_hash_and_stale_end_WAIT(self):
        self.active();a=self.accounts[M.ARMS[0]];path=Path(a['active_db_path']);before=path.read_bytes()
        first=self.evaluate();self.writers[M.ARMS[0]].execute('UPDATE trades SET close_profit_abs=2 WHERE id=1');self.writers[M.ARMS[0]].commit()
        self.assertEqual(path.read_bytes(),before)
        later=self.evaluate();self.assertIn('endpoint_and_database_differ',later['missing'])
        dig=lambda r:next(x['logical_sha256']for x in r['source_refs']if x.get('path')==str(path))
        self.assertNotEqual(dig(first),dig(later));self.assertIsNone(later['validation'])

    def test_active_commit_during_or_after_read_is_WAIT(self):
        self.active()
        for hook in('_table_rows','compare'):
            original=getattr(M,hook);fired=[]
            def change(*a,**kw):
                result=original(*a,**kw)
                if not fired:
                    fired.append(True);db=self.writers[M.ARMS[0]]
                    db.execute('UPDATE trades SET funding_fees=funding_fees+1 WHERE id=1');db.commit()
                return result
            with patch.object(M,hook,side_effect=change):result=self.evaluate()
            self.assertIn('native_active_changed',result['missing']);self.assertIsNone(result['validation'])

    def test_active_nine_rounds_stale_asof_and_window_are_not_sample_only(self):
        self.active();db=self.writers[M.ARMS[0]];db.execute('DELETE FROM trades WHERE id=10');db.commit()
        self.write('public.json',dict(at=stamp(13),accounts=self.accounts))
        result=self.evaluate();self.assertEqual(result['state'],'WAIT')
        self.assertIn('active_source_asof_mismatch',result['missing'])
        self.write('public.json',dict(at=stamp(12),accounts=self.accounts));self.write('start.json',self.snapshot(13))
        result=self.evaluate();self.assertEqual(result['state'],'WAIT')
        self.assertIn('comparison_outside_original_window',result['missing'])

    def test_active_asof_kind_and_native_None_cannot_pass(self):
        self.active();self.write('public.json',dict(at=stamp(13),accounts=self.accounts))
        self.assertIn('active_source_asof_mismatch',self.evaluate()['missing'])
        self.accounts[M.ARMS[0]]['source_kind']='UNKNOWN';self.write('public.json',dict(at=stamp(12),accounts=self.accounts))
        self.assertIn('native_source_kind',self.evaluate()['missing'])
        self.accounts[M.ARMS[0]]['source_kind']='ACTIVE_NATIVE_SQLITE';self.write('public.json',dict(at=stamp(12),accounts=self.accounts))
        db=self.writers[M.ARMS[0]];db.execute('UPDATE orders SET filled=NULL WHERE ft_trade_id=1');db.commit()
        self.assertEqual(self.evaluate()['state'],'WAIT');self.assertIsNone(self.evaluate()['validation'])

    def test_active_merged_current_supports_WAIT_SAMPLE_and_None_state(self):
        self.active();db=self.writers[M.ARMS[0]];db.execute('DELETE FROM trades WHERE id=10');db.commit()
        current=self.snapshot(12);current.update(at=stamp(12),accounts=self.accounts);self.write('end.json',current)
        result=self.evaluate(public_sources_path=self.end,equity_history_path=None)
        self.assertEqual(result['state'],'WAIT_SAMPLE');self.assertIsNone(result['validation']);self.assertTrue(result['missing'])
        db.execute('UPDATE trades SET is_open=NULL WHERE id=1');db.commit()
        self.assertIn('native_trade_state_unknown',self.evaluate(public_sources_path=self.end)['missing'])


if __name__=='__main__':unittest.main()
