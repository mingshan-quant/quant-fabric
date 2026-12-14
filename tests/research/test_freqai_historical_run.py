"""Native backend uses the real existing journal/claims; engine is a boundary."""
from copy import deepcopy
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'core/producer'), str(ROOT/'core/runner'), str(ROOT)]
from producer import freqai_research as F
from producer import freqai_historical_run as N


class HistoricalDelisting(unittest.TestCase):
    def setUp(self):
        self.pair = '1000000BOB/USDT:USDT'
        self.cutoff = 1791189000000
        self.identity = {
            'pairs': [self.pair, '1000BONK/USDT:USDT'],
            'timerange': '20260201-20260228',
            'historical_delisted_entry_cutoffs_ms': {self.pair: self.cutoff},
        }
        self.markets = [
            dict(symbol='1000000BOBUSDT', contractType='PERPETUAL', quoteAsset='USDT',
                 marginAsset='USDT', status='SETTLING', onboardDate=1749112200000,
                 deliveryDate=1791190800000),
            dict(symbol='1000BONKUSDT', contractType='PERPETUAL', quoteAsset='USDT',
                 marginAsset='USDT', status='TRADING', onboardDate=1700661600000,
                 deliveryDate=4133404800000),
        ]

    def test_frozen_past_window_can_include_the_inactive_market(self):
        self.assertEqual(
            N._delisted_panel_pairlists(self.identity, N.PANEL_WARMUP_BARS, self.markets),
            [{'method': 'StaticPairList', 'allow_inactive': True}])

    def test_window_must_precede_last_entry_and_follow_listing_for_warmup(self):
        self.identity['timerange'] = '20261001-20261006'
        with self.assertRaisesRegex(ValueError, 'historical_panel_market_window'):
            N._delisted_panel_pairlists(self.identity, N.PANEL_WARMUP_BARS, self.markets)
        self.identity['timerange'] = '20261001-20261005'
        self.identity['historical_delisted_entry_cutoffs_ms'][self.pair] = 1791158399999
        with self.assertRaisesRegex(ValueError, 'historical_panel_delisted_entry_cutoff'):
            N._delisted_panel_pairlists(self.identity, N.PANEL_WARMUP_BARS, self.markets)
        self.identity['timerange'] = '20250615-20250701'
        with self.assertRaisesRegex(ValueError, 'historical_panel_market_window'):
            N._delisted_panel_pairlists(self.identity, N.PANEL_WARMUP_BARS, self.markets)

    def test_refuses_an_unlisted_market_or_an_extra_inactive_market(self):
        with self.assertRaisesRegex(ValueError, 'historical_panel_market_identity'):
            N._delisted_panel_pairlists(self.identity, N.PANEL_WARMUP_BARS, self.markets[:1])
        self.markets[1]['status'] = 'SETTLING'
        with self.assertRaisesRegex(ValueError, 'historical_panel_undeclared_inactive_pair'):
            N._delisted_panel_pairlists(self.identity, N.PANEL_WARMUP_BARS, self.markets)


class NativeRegistered(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        # Admission reads the runner's cgroup; a hybrid (v1) host would answer
        # WAIT_RESOURCE before the engine is reached. Model no cgroup limit.
        import throughput
        cgroup = patch.object(throughput, '_cgroup', return_value=None); cgroup.start(); self.addCleanup(cgroup.stop)
        self.base = Path(self.tmp.name).resolve()
        self.root = self.base/'runtime'; (self.root/'state').mkdir(parents=True)
        self.plan = self.base/'plan.json'
        self.body = dict(schema='QF_NATIVE_FREQAI_HISTORY_V1', recipe_identity=dict(
            pair='BTC/USDT:USDT', model_recipe=dict(identifier='location-independent', alpha=1),
            threshold_multiple=1))
        self.write_plan()

    def write_plan(self):
        self.plan.write_text(json.dumps(self.body))
        self.spec = dict(backend='NATIVE_FREQAI_BACKTEST', hypothesis='A native training question',
            data_use='SEEN_DEVELOPMENT', source_sha256=F.digest(Path(F.__file__).read_bytes()),
            as_of='2026-11-18T00:00:00Z', ready_at='2026-11-18T00:00:00Z',
            inputs={'plan':dict(path=str(self.plan),bytes=self.plan.stat().st_size,
                sha256=F.digest(self.plan.read_bytes()))})

    def register(self, name, spec=None):
        return F.append_trial(self.root, name, dict(kind=F.OFFLINE_BATCH_KIND,
            state='READY', spec=spec or self.spec))

    def test_native_result_decision_and_retry_reuses_original_journal_without_fit(self):
        self.register('native')
        with patch.object(N,'execute',return_value=dict(scope='NATIVE_FREQAI_COST_SCENARIO', fits=365)) as engine:
            result = F.run_registered_batch(self.root,['native'])
            self.assertEqual(result['fits'],365)
            self.assertEqual(result['experiments'][0]['state'],'DECIDED')
            self.assertEqual(F.run_registered_batch(self.root,['native'])['fits'],0)
            self.assertEqual(engine.call_count,1)
        rows = [json.loads(s) for s in (self.root/'records/qfthin_research.jsonl').read_text().splitlines()]
        self.assertEqual([r['result']['state'] for r in rows],['READY','RUNNING','RESULT','DECIDED'])
        self.assertFalse(rows[-1]['result']['decision']['ranking_eligible'])

    def test_other_engine_registration_stays_ready_and_does_not_block_selection(self):
        from producer import node_runtime_v1 as node

        self.register('old')
        self.plan = self.base/'new-plan.json'
        self.body['recipe_identity'].update(
            engine_version='2026.11', engine_manifest_digest=node.LOCAL_ENGINE_11['manifest_digest'])
        self.write_plan()
        self.register('new')
        journal = self.root/'records/qfthin_research.jsonl'
        before = journal.read_bytes()

        for image, matching, waiting in ((node.LOCAL_IMAGE, 'old', 'new'),
                                         (node.LOCAL_IMAGE_11, 'new', 'old')):
            with (self.subTest(image=image),
                  patch.dict(os.environ, {'QF_NATIVE_ENGINE_IMAGE': image}),
                  patch.object(N, 'execute') as execute):
                notes = []
                selected = F.next_registered_evaluation(self.root, observations=notes)
                self.assertEqual(selected['experiment_id'], matching)
                self.assertIn('WAIT_NATIVE_HISTORY_ENGINE', [note['state'] for note in notes])
                outcome = F.run_registered_batch(self.root, [waiting])
                self.assertEqual(outcome['experiments'][0]['state'], 'WAIT_NATIVE_HISTORY_ENGINE')
                self.assertEqual(journal.read_bytes(), before)
                execute.assert_not_called()

    def test_unknown_child_keeps_running_and_never_claims_or_repeats_a_second_child(self):
        self.register('unknown')
        with patch.object(N,'execute',side_effect=N.InspectRunning('inspect original Core receipt')) as engine:
            a=F.run_registered_batch(self.root,['unknown']); b=F.run_registered_batch(self.root,['unknown'])
            self.assertEqual(engine.call_count,1)
            self.assertEqual(a['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
            self.assertEqual(b['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        rows,_=F._offline_records(self.root,['unknown'])
        self.assertEqual(rows['unknown']['latest']['result']['state'],'RUNNING')

    def test_failed_engine_is_not_a_zero_trade_result(self):
        self.register('failure')
        before = datetime.now(timezone.utc)
        with patch.object(N, 'execute', side_effect=ValueError('historical_engine_failed:original')) as engine:
            r = F.run_registered_batch(self.root, ['failure'])
        self.assertEqual(r['experiments'][0]['state'], 'FAILED')
        engine.assert_called_once()
        records, _ = F._offline_records(self.root, ['failure'])
        failure = records['failure']['latest']['result']
        self.assertIsNone(records['failure']['result'])
        observed = datetime.fromisoformat(failure['failure_observed_at'])
        self.assertLessEqual(before, observed)
        self.assertLessEqual(observed, datetime.now(timezone.utc))
        journal = self.root / 'records/qfthin_research.jsonl'
        original = journal.read_bytes()
        with patch.object(N, 'execute', side_effect=AssertionError('known failure must not run again')):
            self.assertEqual(F.run_registered_batch(self.root, ['failure'])['experiments'][0]['state'], 'FAILED')
        self.assertEqual(journal.read_bytes(), original)

    def test_host_failure_keeps_exit_evidence_and_records_when_collected(self):
        origin = self.register('earlier-session')
        started = F.append_trial(self.root, 'earlier-session', dict(kind=F.OFFLINE_BATCH_KIND,
            state='RUNNING', registration_record_id=origin['record_id'], recipe_key=F._offline_spec_key(self.spec)),
            correction_of=origin['record_id'])
        host_exit = {'exited_at': '2026-11-19T00:00:00Z', 'returncode': 2}
        error = N.KnownExitedFailure('historical child original failure')
        error.host_execution = host_exit
        receipt = dict(phase='EXITED', experiment_id='earlier-session',
            registration_record_id=origin['record_id'], running_record_id=started['record_id'])
        before = datetime.now(timezone.utc)
        with patch.object(N, 'read_host_request', return_value=receipt), \
                patch.object(N, 'collect', side_effect=error) as collect, \
                patch.object(N, 'execute', side_effect=AssertionError('original child must not restart')):
            report = F.run_registered_batch(self.root, ['earlier-session'])
        collect.assert_called_once_with(self.root, receipt)
        self.assertEqual(report['experiments'][0]['state'], 'FAILED')
        records, _ = F._offline_records(self.root, ['earlier-session'])
        failure = records['earlier-session']['latest']['result']
        self.assertEqual(failure['host_execution'], host_exit)
        self.assertLessEqual(before, datetime.fromisoformat(failure['failure_observed_at']))

    def test_unknown_other_native_registration_fences_a_new_child_across_calls(self):
        origin=self.register('uncertain')
        F.append_trial(self.root,'uncertain',dict(kind=F.OFFLINE_BATCH_KIND,state='RUNNING',
            registration_record_id=origin['record_id'],recipe_key=F._offline_spec_key(self.spec)),
            correction_of=origin['record_id'])
        import research_item as Core
        with patch.object(Core,'run_freqtrade',side_effect=AssertionError('second child')) as child:
            with self.assertRaisesRegex(N.InspectRunning,'prior_native_stage'):
                N.execute(self.root,'another',self.spec)
            child.assert_not_called()

    def test_waiting_for_other_child_does_not_falsely_claim_ready_work(self):
        a=self.register('a')
        a=F.append_trial(self.root,'a',dict(kind=F.OFFLINE_BATCH_KIND,state='RUNNING',
            registration_record_id=a['record_id'],recipe_key=F._offline_spec_key(self.spec)),
            correction_of=a['record_id'])
        plan=self.base/'second.json'; body=deepcopy(self.body)
        body['recipe_identity']['threshold_multiple']=2;plan.write_text(json.dumps(body))
        b=deepcopy(self.spec);b['inputs']['plan']=dict(path=str(plan),bytes=plan.stat().st_size,
            sha256=F.digest(plan.read_bytes()))
        self.register('b',b)
        with patch.object(N,'execute',return_value=dict(scope='NATIVE_FREQAI_COST_SCENARIO',fits=0)) as child:
            r=F.run_registered_batch(self.root,['b'])
            self.assertEqual(r['experiments'][0]['state'],'WAIT_PRIOR_NATIVE_RUNNING')
            child.assert_not_called()
            rows,_=F._offline_records(self.root,['b'])
            self.assertEqual(rows['b']['latest']['result']['state'],'READY')
            F.append_trial(self.root,'a',dict(a['result'],state='FAILED',error='original inspected'),
                correction_of=a['record_id'])
            self.assertEqual(F.run_registered_batch(self.root,['b'])['experiments'][0]['state'],'DECIDED')
            self.assertEqual(child.call_count,1)

    def test_pin_mutation_rejected_and_identifiers_names_paths_do_not_defeat_dedup(self):
        key=F._offline_spec_key(self.spec)
        self.body['recipe_identity']['model_recipe']['identifier']='a different runtime cache name'
        self.write_plan()
        self.assertEqual(F._offline_spec_key(self.spec),key)
        first=self.register('first')
        with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):
            self.register('renamed')
        self.assertEqual(F._offline_records(self.root,['first'])[0]['first']['origin'],first)
        self.plan.write_text('unbound mutation')
        with self.assertRaisesRegex(ValueError,'historical_input_changed'):
            F._offline_spec_key(self.spec)

    def test_unreadable_prior_plan_still_blocks_exact_bytes_and_attempted_recipe(self):
        original = self.register('first')
        key = F._offline_spec_key(self.spec)
        frozen = self.plan.read_bytes()
        relocated = self.base/'relocated.json'
        relocated.write_bytes(frozen)
        alias = deepcopy(self.spec)
        alias['inputs']['plan'] = dict(path=str(relocated), bytes=len(frozen), sha256=F.digest(frozen))
        self.plan.unlink()
        with self.assertRaisesRegex(ValueError, 'offline_recipe_already_registered'):
            self.register('same-plan-other-path', alias)
        running = F.append_trial(self.root, 'first', dict(kind=F.OFFLINE_BATCH_KIND,
            state='RUNNING', registration_record_id=original['record_id'], recipe_key=key),
            correction_of=original['record_id'])
        F.append_trial(self.root, 'first', dict(running['result'], state='FAILED'),
            correction_of=running['record_id'])
        decorated = json.loads(frozen)
        decorated['ignored_note'] = 'new description, identical scientific recipe'
        raw = json.dumps(decorated).encode()
        relocated.write_bytes(raw)
        alias['inputs']['plan'] = dict(path=str(relocated), bytes=len(raw), sha256=F.digest(raw))
        self.assertEqual(F._offline_spec_key(alias), key)
        with self.assertRaisesRegex(ValueError, 'offline_recipe_already_registered'):
            self.register('same-attempted-recipe-other-bytes', alias)

    def test_historical_raw_funding_requires_a_paired_data_identity(self):
        original = N.recipe_key(self.spec)
        self.body['raw_funding_manifest'] = dict(path=str(self.base/'MANIFEST.json'), bytes=1, sha256='f'*64)
        self.write_plan()
        with self.assertRaisesRegex(ValueError, 'historical_raw_funding_identity'):
            N.recipe_key(self.spec)
        self.body['recipe_identity']['raw_funding_manifest_sha256'] = 'f'*64
        self.write_plan()
        self.assertNotEqual(original, N.recipe_key(self.spec))
        del self.body['raw_funding_manifest']
        self.write_plan()
        with self.assertRaisesRegex(ValueError, 'historical_raw_funding_identity'):
            N.recipe_key(self.spec)
        del self.body['recipe_identity']['raw_funding_manifest_sha256']
        self.write_plan()
        self.assertEqual(original, N.recipe_key(self.spec))

    def test_historical_delisting_cannot_be_requested_for_a_model_recipe(self):
        self.body['recipe_identity']['historical_delisted_entry_cutoffs_ms'] = {'BTC/USDT:USDT': 1}
        self.write_plan()
        with self.assertRaisesRegex(ValueError, 'historical_panel_delisted_scope'):
            N.recipe_key(self.spec)

    def test_rule_backend_uses_same_journal_without_a_model_or_economic_promotion(self):
        self.body=dict(schema='QF_NATIVE_RULE_HISTORY_V1',recipe_identity=dict(
            pair='BTC/USDT:USDT',timeframe='4h',fast=20,slow=80))
        self.write_plan();self.spec['backend']='NATIVE_RULE_BACKTEST'
        self.register('rule')
        with patch.object(N,'execute',return_value=dict(scope='NATIVE_RULE_COST_SCENARIO',fits=0)) as child:
            result=F.run_registered_batch(self.root,['rule'])
            self.assertEqual(result['experiments'][0]['state'],'DECIDED')
            self.assertEqual(F.run_registered_batch(self.root,['rule'])['fits'],0)
            self.assertEqual(child.call_count,1)
        rows,_=F._offline_records(self.root,['rule'])
        self.assertFalse(rows['rule']['latest']['result']['decision']['ranking_eligible'])

    def test_commission_stress_changes_only_fee_against_the_pinned_rule_plan(self):
        parent = dict(recipe_identity=dict(fee_per_side=.0007, stake_amount=75),
                      data_files={'name': 'pinned'}, source_files={'strategy': 'pinned'})
        N._validate_fee(parent, backend='NATIVE_FREQAI_BACKTEST')
        self.plan.write_text(json.dumps(parent))
        stressed = deepcopy(parent)
        stressed['recipe_identity']['fee_per_side'] = .0014
        stressed['validation_stage'] = 'IS_COMMISSION_STRESS_2X'
        stressed['commission_stress_base'] = dict(path=str(self.plan),
            bytes=self.plan.stat().st_size, sha256=F.digest(self.plan.read_bytes()))
        N._validate_fee(stressed, backend='NATIVE_RULE_BACKTEST')
        with self.assertRaisesRegex(ValueError,'historical_frozen_recipe'):
            N._validate_fee(stressed, backend='NATIVE_FREQAI_BACKTEST')
        for name, replacement, error in (
                ('recipe_identity', dict(fee_per_side=.0014, stake_amount=76), 'stress_identity'),
                ('data_files', {'name': 'replacement'}, 'stress_inputs'),
                ('source_files', {'strategy': 'replacement'}, 'stress_sources')):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError,error):
                N._validate_fee(dict(stressed, **{name: replacement}), backend='NATIVE_RULE_BACKTEST')

    def test_trend_fee_stress_retains_parent_data_and_frozen_parameters(self):
        parent = dict(schema='QF_NATIVE_RULE_HISTORY_V1', recipe_identity=dict(
            strategy='QFHistoricalTrend', timeframe='4h', fast=20, slow=80,
            stake_amount=75, fee_per_side=.0007),
            data_files={'prices': 'original'}, source_files={'strategy': 'original'})
        self.plan.write_text(json.dumps(parent))
        stressed = deepcopy(parent)
        stressed['recipe_identity']['fee_per_side'] = .0014
        stressed.update(validation_stage='IS_COMMISSION_STRESS_2X',
            commission_stress_base=dict(path=str(self.plan),
                bytes=self.plan.stat().st_size, sha256=F.digest(self.plan.read_bytes())))
        N._validate_fee(stressed, backend='NATIVE_RULE_BACKTEST')
        changed = deepcopy(stressed)
        changed['recipe_identity']['slow'] = 200
        with self.assertRaisesRegex(ValueError,'stress_identity'):
            N._validate_fee(changed, backend='NATIVE_RULE_BACKTEST')
        changed = deepcopy(stressed)
        changed['data_files']['prices'] = 'replacement'
        with self.assertRaisesRegex(ValueError,'stress_inputs'):
            N._validate_fee(changed, backend='NATIVE_RULE_BACKTEST')

    def test_missing_or_empty_dependency_directory_keeps_host_model_ready(self):
        from producer import runtime_context_v1 as R
        self.register('missing-deps');journal=self.root/'records/qfthin_research.jsonl'
        before=journal.read_bytes();empty=self.base/'empty-deps';empty.mkdir()
        link=self.base/'linked-deps';link.symlink_to(empty,target_is_directory=True)
        for directory in (self.base/'absent',empty,link):
            with self.subTest(directory=directory),patch.object(N,'_host_mode',return_value=True), \
                    patch.object(N,'FREQAI_DEPS',directory),patch.object(R,'execution_guard')as guard:
                notes=[];self.assertIsNone(F.next_registered_evaluation(self.root,observations=notes))
                self.assertEqual(notes[0]['state'],'WAIT_NATIVE_HOST_FREQAI_DEPS')
                self.assertEqual(F.run_registered_batch(self.root,['missing-deps'])['experiments'][0]['state'],notes[0]['state'])
                guard.assert_not_called()
                self.assertEqual(journal.read_bytes(),before)
                self.assertFalse((self.root/'records/missing-deps/native_history').exists())

    def test_host_model_maturity_and_source_checks_precede_dependency_wait(self):
        self.spec['ready_at']='2999-01-01T00:00:00Z';self.register('future')
        with patch.object(N,'_host_mode',return_value=True), \
                patch.object(N,'_freqai_deps_ready',side_effect=AssertionError('premature dependency probe')):
            self.assertEqual(F.run_registered_batch(self.root,['future'])['experiments'][0]['state'],'WAIT_MATURITY')
        # A different semantic recipe avoids introducing a duplicate registration in this fixture.
        self.plan=self.base/'changed-plan.json'
        self.body['recipe_identity']['threshold_multiple']=2;self.write_plan();self.spec['source_sha256']='0'*64
        self.register('changed')
        with patch.object(N,'_host_mode',return_value=True), \
                patch.object(N,'_freqai_deps_ready',side_effect=AssertionError('changed source dependency probe')):
            self.assertEqual(F.run_registered_batch(self.root,['changed'])['experiments'][0]['state'],'INSPECT_SOURCE_CHANGED')



class CoarseReplay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.question, self.block = '1'*64, '2'*64
        self.pool = ['BTCUSDT', 'ETHUSDT']
        self.pairs = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
        self.start, self.end = 1768435200000, 1768521600000
        self.hour = 3_600_000
        self.spec = dict(window=['2026-01-15T00:00:00Z', '2026-01-16T00:00:00Z'],
                         warmup_hours=5, capital=600, fee_bps=35, pool=self.pool)
        self.receipt = dict(block_id=self.block, status='DONE', qualification='NOT_GRANTED',
                            spec=self.spec, effective_ids=[self.question],
                            output={'families': [{'best': dict(id=self.question, expr='rank(ret_1h)', rebalance=24)}],
                                    'rows': [dict(id=self.question, expr='rank(ret_1h)', rebalance=24,
                                                  status='COMPLETE', periods=1)]})
        self.origins = {f'{symbol[:-4]}_USDT_USDT-1h-{kind}.json': dict(bytes=1,sha256='3'*64)
                        for symbol in self.pool for kind in ('futures', 'mark', 'funding_rate')}
        self.points = [dict(decision_candle_open_ms=self.start-self.hour,executable_open_ms=self.start,
                            long=self.pool[:1],short=self.pool[1:]),
                       dict(decision_candle_open_ms=self.end-self.hour,executable_open_ms=self.end,
                            long=[],short=[])]
        self.packet = dict(scope='NEW_CANDIDATE_DEVELOPMENT_SDK_REPLAY',coarse_original_block=self.block,
                           expression='rank(ret_1h)',question_id=self.question,capital=600,
                           source_fee_per_side=.0035,period_hours=24,pool=self.pool, path_members=self.origins,
                           data_start_ms=self.start-5*self.hour,data_end_ms=self.end,rebalance_points=self.points,
                           maximum_open_symbols=2)
        tape = [dict(decision_candle_open_ms=self.start-self.hour,long=self.pairs[:1],short=self.pairs[1:]),
                dict(decision_candle_open_ms=self.end-self.hour,long=[],short=[])]
        self.body = dict(counts_as_new_hypothesis=False,
                         recipe_identity=dict(strategy='QFHistoricalPanel',timeframe='1h',pairs=self.pairs,
                            timerange=f'{(self.start-self.hour)//1000}-{self.end//1000}',capital=600,
                            stake_amount=240.,fee_per_side=.0035,engine_version='2026.11',
                            coarse_replay_sha256=N._generated_digest(tape)),
                         data_files={**self.origins,**{key.replace('-1h-','-8h-'):value
                           for key,value in self.origins.items() if key.endswith('-funding_rate.json')}})

    def pinned(self, name, value):
        path = self.root/name
        body = json.dumps(value,sort_keys=True).encode()
        path.write_bytes(body)
        return dict(path=str(path),bytes=len(body),sha256=F.digest(body))

    def plan(self):
        receipt = self.pinned('receipt.json', self.receipt)
        packet = self.pinned('packet.json', dict(self.packet,coarse_original_receipt=receipt['sha256']))
        return dict(self.body,coarse_replay=dict(receipt=receipt,packet=packet,fee_multiplier=1))

    def test_exact_receipt_retains_direction_capital_and_sdk_window(self):
        result=N.coarse_panel_replay(self.plan())
        self.assertEqual(result['maximum'],2)
        self.assertEqual(result['settings']['frozen_book']['points'][0]['short'],self.pairs[1:])
        self.assertEqual((result['span'][0].isoformat(),result['span'][1].isoformat()),
                         ('2026-01-12T19:00:00+00:00','2026-01-16T01:00:00+00:00'))

    def test_fee_evidence_survives_expiry_and_rejects_missing_or_tampered_originals(self):
        canonical=lambda value:json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        self.spec['fee_bps']=5;self.packet['source_fee_per_side']=.0005
        sources=[]
        for symbol in self.pool:
            body=canonical({'symbol':symbol,'makerCommissionRate':'0.0002','takerCommissionRate':'0.0005'})
            sources.append({'body_base64':base64.b64encode(body).decode(),'bytes':len(body),'sha256':F.digest(body),
                'endpoint':'/fapi/v1/commissionRate','http_status':200,'received_at':'2026-01-14T23:59:59Z'})
        source=canonical({'schema_version':1,'producer_id':'fixture','account_scope':['LIVE','binance','fixture'],
            'reader_source_commit':'a'*40,'valid_until':'2026-01-15T00:10:00Z','original_sources':sources})
        quote={'state':'QUOTE_BRIDGE','source_base64':base64.b64encode(source).decode(),
               'source_sha256':F.digest(source),'source_bytes':len(source),'base_fee_bps':'5',
               'pairs':self.pairs,'authorized_pairs':self.pairs}
        binding=canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':quote});fee_pin=F.digest(binding)
        child='qf-coarse-'+'1'*32
        state=canonical({'pit_archive':{'coarse_blocks':{'status':'RUNNING','pid':123,'child_identity':child,
                                                           'research_fee_binding_sha256':fee_pin}}})
        host_pin=F.digest(state)
        attempt={'schema':'QF_RESEARCH_BLOCK_RUN_V1_ATTEMPT','block_id':self.block,'spec':self.spec,
                 'input_fingerprint':'f'*64,'started_utc':'2026-01-15T00:00:00Z','pid':123,
                 'log_prefix_bytes':0,'log_prefix_sha256':'e'*64,'fee_binding_sha256':fee_pin,
                 'fee_host_state_sha256':host_pin}
        attempt['attempt_id']=F.digest(canonical(attempt));attempt.pop('spec')
        self.receipt['attempt_start']=attempt
        fee=self.root/'FEE_BINDING.json';host=self.root/'FEE_HOST_STATE.json';fee.write_bytes(binding);host.write_bytes(state)
        origin=self.plan()['coarse_replay'];self.assertEqual(N.coarse_panel_inputs(origin)['recipe']['fee_per_side'],.0005)
        fee.unlink()
        with self.assertRaisesRegex(ValueError,'historical_coarse_fee_evidence_invalid'):N.coarse_panel_inputs(origin)
        fee.write_bytes(binding+b' ')
        with self.assertRaisesRegex(ValueError,'historical_coarse_fee_evidence_invalid'):N.coarse_panel_inputs(origin)
        fee.write_bytes(binding);host.write_bytes(state+b' ')
        with self.assertRaisesRegex(ValueError,'historical_coarse_fee_evidence_invalid'):N.coarse_panel_inputs(origin)

    def test_development_scope_cannot_take_the_legacy_recipe_id(self):
        from producer.generated_history_supply import _coarse_panel_recipes

        legacy = N.coarse_panel_replay(self.plan())
        scope = 'DEVELOPMENT_FINE_ONLY'
        self.packet.update(selection_scope=scope, input_source='coarse-original')
        self.receipt['input_fingerprint'] = self.packet['input_source']
        self.spec['funding_mark_source'] = 'EXACT_SETTLEMENT_INDEX'
        self.receipt['output']['families'][0]['family'] = 'returns'
        self.receipt['output']['rows'][0].update(family='returns', redundancy='NEW')
        with self.assertRaisesRegex(ValueError, 'historical_coarse_recipe'):
            N.coarse_panel_replay(self.plan())
        self.body['recipe_identity']['selection_scope'] = scope
        development = N.coarse_panel_replay(self.plan())
        self.assertEqual(development['recipe']['selection_scope'], scope)
        with patch.dict(os.environ, QF_PUBLIC_METADATA_SHA256='a'*64):
            self.assertFalse(set(_coarse_panel_recipes(legacy)) & set(_coarse_panel_recipes(development)))

    def test_refuses_receipt_reselection_or_retimed_executable_open(self):
        self.receipt['effective_ids'] = []
        with self.assertRaisesRegex(ValueError,'historical_coarse_question'):
            N.coarse_panel_replay(self.plan())
        self.receipt['effective_ids'] = [self.question]
        self.points[1]['executable_open_ms'] -= self.hour
        with self.assertRaisesRegex(ValueError,'historical_coarse_replay_clock'):
            N.coarse_panel_replay(self.plan())

    def test_complete_receipt_rejects_rehashed_tape_cut_short(self):
        self.spec['window'][1] = '2026-01-18T03:00:00Z'
        self.packet['data_end_ms'] = self.start + 75*self.hour
        self.receipt['output']['rows'][0]['periods'] = 3
        self.points[:] = [
            dict(executable_open_ms=self.start+i*24*self.hour,
                 decision_candle_open_ms=self.start+(i*24-1)*self.hour,
                 long=self.pool[:1] if i<3 else [], short=self.pool[1:] if i<3 else [])
            for i in range(4)
        ]
        result = N.coarse_panel_inputs(self.plan()['coarse_replay'])
        points = result['settings']['frozen_book']['points']
        self.assertEqual(len(points), 4)
        original = self.plan()['coarse_replay']['receipt']['sha256']
        # Keep the coarse receipt pinned while resealing a shorter packet.
        self.points[1]['long'] = self.points[1]['short'] = []
        del self.points[2:]
        origin = self.plan()['coarse_replay']
        self.assertEqual(origin['receipt']['sha256'], original)
        with self.assertRaisesRegex(ValueError, 'historical_coarse_incomplete_tape'):
            N.coarse_panel_inputs(origin)

    def test_same_tape_does_not_silently_change_stake_or_any_funding_alias(self):
        plan = deepcopy(self.plan())
        plan['recipe_identity']['stake_amount'] = 2500.
        with self.assertRaisesRegex(ValueError,'historical_coarse_recipe'):
            N.coarse_panel_replay(plan)
        plan = deepcopy(self.plan())
        plan['data_files']['BTC_USDT_USDT-8h-funding_rate.json'] = dict(bytes=1,sha256='4'*64)
        with self.assertRaisesRegex(ValueError,'historical_coarse_original_data'):
            N.coarse_panel_replay(plan)

if __name__=='__main__':unittest.main()
