"""Offline configuration/queue/data contracts. No engine, network or signer."""
from copy import deepcopy
import json
import os
import subprocess
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tests'), str(ROOT), str(ROOT/'core/producer'), str(ROOT/'core/runner'), str(ROOT/'producer')]
import continuing_plan as C
import input_versions as I
import supply_core as S
import loop as L
import node_runtime_v1 as Node
from producer import runtime_context_v1 as R
from test_r55_native_fresh_catalogue import FreshCatalogue


def configuration():
    return json.loads((ROOT/'producer/node_research_v1.json').read_bytes())


class Configuration(unittest.TestCase):
    def test_first_cross_is_opt_in_and_identity_tracks_the_rule(self):
        value = configuration()
        old = next(row for row in value["coordinates"] if row[0] == "trend")
        new = [*old, "fresh_ema_cross"]
        value["coordinates"].append(new)
        C.research_configuration(value)
        ref = {"value": value, "sha256": S.digest(value)}
        ctx = {"research_configuration": value, "input_version": "a"*64,
               "manifest": {"identity": {"research_configuration": ref}}}
        members = C.research_catalogue(ROOT, ctx)["identity"]["members"]
        base, fresh = [next(m for m in members if m["coordinate"] == row) for row in (old, new)]
        self.assertNotIn("entry_rule", base["row"])
        self.assertNotEqual(base["mechanism_semantic_sha256"], fresh["mechanism_semantic_sha256"])
        before, after = [C.research_strategy(m["row"], "Compared", value) for m in (base, fresh)]
        previous = ' & (dataframe["ema_fast"].shift(1) <= dataframe["ema_slow"].shift(1))'
        self.assertEqual(after.count(previous), 1)
        self.assertEqual(after.replace(previous, ""), before)
        value["coordinates"].append([new[0], "PAlias", *new[2:]])
        with self.assertRaisesRegex(ValueError, "duplicate_mechanism"):
            C.research_configuration(value)

    def test_cross_rejects_other_families_and_unspecified_rule_variants(self):
        for family, marker in (("breakout", "fresh_ema_cross"), ("mean_reversion", "fresh_ema_cross"),
                               ("trend", "fresh_ema_cross2"), ("trend", False), ("trend", None)):
            value = configuration()
            next(row for row in value["coordinates"] if row[0] == family).append(marker)
            with self.subTest(family=family, marker=marker), self.assertRaisesRegex(ValueError, "entry_rule"):
                C.research_configuration(value)

    def test_only_proven_unused_breakout_atr_can_be_omitted(self):
        value=configuration();row=C.H.frozen_row('breakout')
        original=C.research_strategy(row,'FrozenIdentity',value)
        value['omit_unused_breakout_atr']=True
        changed=C.research_strategy(row,'FrozenIdentity',value)
        dead='        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)\n'
        self.assertEqual(changed,original.replace(dead,''))
        consumed=original.replace('cond = dataframe["close"] >',
            'cond = dataframe["atr"] >')
        with patch.object(C.S,'render',return_value=consumed),self.assertRaisesRegex(ValueError,'has_consumer'):
            C.research_strategy(row,'FrozenIdentity',value)
        value['omit_unused_breakout_atr']=1
        with self.assertRaisesRegex(ValueError,'unused_indicator'):C.research_configuration(value)

    def test_priority_can_only_order_the_same_three_mechanisms(self):
        for priority in ([], ['breakout'], ['breakout']*3,
                         ['breakout','trend',None], 'breakout,trend,mean_reversion'):
            value=configuration();value['family_priority']=priority
            with self.subTest(priority=priority),self.assertRaisesRegex(ValueError,'family_priority'):
                C.research_configuration(value)
        value=configuration();value['family_priority']=['breakout','trend','mean_reversion']
        self.assertEqual(C.research_configuration(value),value)

    def test_predeclared_windows_cannot_overlap_or_enter_holdout(self):
        for windows in (['20220101-20240101','20230101-20250101'],
                        ['20220101-20240101','20260301-20270301'],
                        ['20220101-20240101','20210101-20210201'],
                        ['20220101-20240101',[]]):
            value=configuration();value.update(training_interval='20220101-20240101',training_intervals=windows)
            with self.subTest(windows=windows),self.assertRaises(ValueError):C.research_configuration(value)

    def test_long_training_full_actual_holdout_and_five_internal_folds(self):
        value=C.research_configuration(configuration());folds=C.research_folds(value)
        self.assertEqual(value['reserved_intervals'],[C.H.OLD_OOS])
        self.assertEqual(C.H.OLD_OOS,'20260301-20260731')
        self.assertEqual(len(folds),5)
        self.assertEqual(folds[-1]['validation_interval'].split('-')[1],'20260228')
        for row in folds:
            self.assertLessEqual(row['train_interval'].split('-')[1],row['validation_interval'].split('-')[0])
            self.assertLess(row['validation_interval'].split('-')[1],'20260301')

    def test_coordinate_grid_is_data_and_not_a_fixed_sixteen_whitelist(self):
        value=configuration();value['coordinates'].append(['trend','P99',17,73,'0.019','-0.031'])
        self.assertEqual(len(C.research_configuration(value)['coordinates']),17)

    def test_fixed_market_source_is_a_version_and_manifest_for_one_window(self):
        ref = {"input_version": "a"*64, "manifest_sha256": "b"*64}
        for invalid in (None, {"input_version": "../data"}, dict(ref, path="local"),
                        dict(ref, manifest_sha256="X"*64)):
            with self.subTest(reference=invalid), self.assertRaisesRegex(ValueError, "market_data_source"):
                C.research_configuration(dict(configuration(), market_data_source=invalid))
        with self.assertRaisesRegex(ValueError, "market_data_source"):
            C.research_configuration(dict(configuration(), market_data_source=ref,
                                          training_intervals=["20220101-20240101", "20240115-20260228"]))

    def test_short_window_holdout_warmup_overlap_or_weakened_samples_refused(self):
        for key,value in [('training_interval','20261001-20261029'),('training_interval','20250301-20260401'),
                          ('reserved_intervals',[]),('preheat_hours',24),('concurrency',2)]:
            changed=configuration();changed[key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):C.research_configuration(changed)
        for key,value in [('minimum_trades',29),('walk_forward_folds',2),('cost_multiplier',1),('funding_required',False)]:
            changed=configuration();changed['criteria'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):C.research_configuration(changed)
        changed=configuration();changed['selected_after_profit']=True
        with self.assertRaisesRegex(ValueError,'schema'):C.research_configuration(changed)

    def test_zero_small_and_negative_outcomes_keep_trial_denominator(self):
        cfg=configuration();job={'research_pair':cfg['pairs'][0],'research_config_sha256':'a'*64,'research_question_sha256':'c'*64,
            'research_criteria':cfg['criteria'],'research_folds':C.research_folds(cfg),
            'data_sha256':{'BTC_USDT_USDT-1h-funding_rate.json':'b'*64}}
        for trades in (0,29,30):
            record={'research_status':'LOCAL_UNSIGNED_COMPLETE','runs':[
                {'metrics':{'trades':trades,'Absolute profit':-1}}for _ in range(7)]}
            result=C.research_result_fields(record,job)
            self.assertTrue(result['counts_as_trial'])
            self.assertEqual(result['counts_as_effective_research'],trades>=30)
            self.assertFalse(result['economic_candidate_criteria_passed'])
            self.assertEqual(result['formal_qualification'],'NOT_EVALUATED')
            if trades<30:self.assertEqual(result['economic_evidence'],'INSUFFICIENT')
        record['research_status']='LOCAL_UNSIGNED_FAILED'
        self.assertFalse(C.research_result_fields(record,job)['counts_as_effective_research'])


class ConfiguredQueue(unittest.TestCase):
    def setUp(self):
        self.original=FreshCatalogue('test_fresh_reserves_original_queue_once_and_keeps_old_D24')
        self.original.setUp();self.addCleanup(self.original.doCleanups)
        self.root=self.original.root;self.config=configuration()
        S.atomic(self.root/C.NODE_RESEARCH_PATH,self.config)
        self.plan=I.make_native_plan(self.root,self.original.at)
        folder=I.stage_path(self.root,self.plan)/'futures';folder.mkdir(parents=True)
        left,right=[int(I.day(v).timestamp()*1000)for v in self.plan['download_timerange'].split('-')]
        for name in I.input_names(self.plan):
            step=8*3600000 if 'funding_rate' in name else 3600000
            rows=[[t,.0001]if 'funding_rate' in name else[t,100.,101.,99.,100.,1.]
                  for t in range(left,right,step)]
            (folder/name).write_bytes(S.canonical(rows)+b'\n')
        self.receipt={'status':'EXITED','exit_code':0,'resource_stop':None,'engine_version':'2026.10',
            'plan_id':self.plan['plan_id'],'execution_id':self.plan['execution_id'],'attempt':1,
            'closed_snapshot':I.freeze_closed_snapshot(self.root,self.plan)}
        self.version=I.publish(self.root,self.plan,self.receipt)

    def test_three_pairs_original_raw_funding_and_configuration_frozen_before_job(self):
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        self.assertEqual(len(context['data_sha256']),9)
        self.assertEqual(len(catalogue['identity']['members']),48)
        self.assertEqual(set(m['pair']for m in catalogue['identity']['members']),set(self.config['pairs']))
        self.assertEqual(set(context['manifest']['identity']['download_raw']),set(I.NAMES))
        self.assertEqual(len(S.jobs(self.root)),97)
        path=self.root/'freeze/research_configs'/(self.plan['identity']['research_configuration']['sha256']+'.json')
        self.assertEqual(path.read_bytes(),(self.root/C.NODE_RESEARCH_PATH).read_bytes())
        self.original.preserved()

    def test_all_windows_frozen_before_download_and_no_implicit_third_window(self):
        value=deepcopy(self.config);windows=['20220101-20240101','20200301-20220101']
        value.update(training_interval=windows[0],training_intervals=windows)
        S.atomic(self.root/C.NODE_RESEARCH_PATH,value)
        plan=I.make_native_plan(self.root,self.original.at)
        first=plan['identity']['research_configuration']
        second=C.next_node_research(self.root,first)
        self.assertEqual(second['value']['training_interval'],windows[1])
        self.assertTrue(C.matches_node_research(self.root,second))
        for ref in (first,second):
            path=self.root/'freeze/research_configs'/(ref['sha256']+'.json')
            self.assertEqual(S.digest(path.read_bytes()),ref['sha256'])
            self.assertEqual(json.loads(path.read_bytes()),ref['value'])
        self.assertIsNone(C.next_node_research(self.root,second))
        self.assertFalse(C.matches_node_research(self.root,dict(first,value=dict(first['value'],fee_per_side=.001))))
        self.assertEqual(C.frozen_research(self.root,plan),first['value'])
        self.original.preserved()

    def test_exhausted_configured_catalogue_uses_existing_input_admission(self):
        # Exhaust a real catalogue through the original queue; no new task
        # dispatcher, copied result or fabricated research outcome is involved.
        for _ in range(49):
            admitted=R.preregister_fresh(self.root,self.version)
            if admitted['state'].startswith('WAIT_'):break
            job=L._local_reserve(self.root,R)
            S.update_job(self.root,job['candidate_hash'],status='FAILED')
        self.assertEqual(admitted['state'],'WAIT_NATIVE_FRESH_EXHAUSTED')
        for job in S.jobs(self.root):
            if job.get('result_sha256'):
                S.atomic(self.root/'outbox'/('fixture-'+job['item']+'.result-queued'),{'item':job['item']})
        import result_delivery as D
        with patch.object(D,'_capacity',return_value=True),patch.object(D,'_budget'),\
             patch.object(I,'advance',return_value={'ready':False,'reason':'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED'})as advance:
            result=L.native_iteration(self.root,python=sys.executable,run=lambda *a: self.fail('no untried window'))
        advance.assert_called_once_with(self.root,sys.executable)
        self.assertEqual(result,'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
        self.original.preserved()

    def test_single_queue_pair_binding_five_folds_and_unknown_attempt_recovery(self):
        first=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        self.assertEqual(len(Node._local_stages(job,None)),7)
        self.assertEqual(len(I.resolve(self.root,job)['data_sha256']),3)
        self.assertEqual(I.resolve(self.root,job)['config']['exchange']['pair_whitelist'],[job['research_pair']])
        self.assertEqual(L._local_reserve(self.root,R),job)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED')
        self.assertEqual(R.preregister_fresh(self.root,self.version)['plan_id'],first['plan_id'])
        self.assertEqual(len(S.jobs(self.root)),98)
        self.original.preserved()

    def test_live_configuration_change_does_not_rewrite_frozen_active_plan(self):
        first=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        frozen=R.native_active_plan(self.root,S.state_locked(self.root))
        changed=deepcopy(self.config);changed['coordinates'].append(['trend','P99',17,73,'0.019','-0.031'])
        S.atomic(self.root/C.NODE_RESEARCH_PATH,changed)
        self.assertEqual(R.native_active_plan(self.root,S.state_locked(self.root)),frozen)
        self.assertEqual(R.preregister_fresh(self.root,self.version)['plan_id'],first['plan_id'])
        self.assertEqual(L._local_reserve(self.root,R),job)
        next_input=I.make_native_plan(self.root,self.original.at)
        self.assertNotEqual(next_input['identity']['research_configuration'],self.plan['identity']['research_configuration'])
        self.original.preserved()

    def test_coordinate_alias_cannot_rename_same_economic_trial(self):
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        member=catalogue['identity']['members'][0]
        one=R._fresh_candidate(self.root,context,catalogue,member,S.state_locked(self.root),{})
        alias=deepcopy(member);alias['row']['param_id']='P999';alias['legacy_param_id']='P999'
        alias['member_id']='f'*64
        two=R._fresh_candidate(self.root,context,catalogue,alias,S.state_locked(self.root),{})
        self.assertEqual(one['plan_id'],two['plan_id'])
        self.assertEqual(one['strategy_source'],two['strategy_source'])
        self.assertFalse(one['first_discovery_countable'])

    def test_completed_prior_plan_stays_bound_when_next_pair_is_reserved(self):
        R.preregister_fresh(self.root,self.version);first=L._local_reserve(self.root,R)
        old=S.update_job(self.root,first['candidate_hash'],status='FAILED')
        R.preregister_fresh(self.root,self.version);second=L._local_reserve(self.root,R)
        self.assertNotEqual(first['research_pair'],second['research_pair'])
        self.assertEqual(L._local_job_binding(self.root,old),old)
        self.assertEqual(R.frozen_job_plan(self.root,S.state_locked(self.root),old)['plan_id'],first['local_plan_id'])

    def test_five_fold_private_config_and_actual_zip_zero_trade_parsing(self):
        R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        plan=R.local_plan(self.root,S.state_locked(self.root));context=I.resolve(self.root,job)
        execution={'context':context,'plan':plan,'loaded':{},'public_cache':{'sha256':'a'*64}}
        for tag,interval in Node._local_stages(job,None):
            spec=Node._stage_spec(self.root,job,execution,tag,interval)
            argv=spec['validation_invocation']['argv']
            self.assertEqual(argv[argv.index('--timerange')+1],interval)
        spec=Node._stage_spec(self.root,job,execution,'main',job['timerange'])
        invocation=spec['validation_invocation'];args=invocation['argv']
        cfg=Node.local_backtest_config(context);path=Path(args[args.index('--config')+1]);S.exclusive(path,S.canonical(cfg)+b'\n')
        folder=Path(args[args.index('--backtest-directory')+1]);folder.mkdir(parents=True)
        strategy='QFThin'+job['param_id'];archive=folder/'inert.zip'
        report={'strategy_name':strategy,'timerange':job['timerange'],'timeframe':'1h','pairlist':[job['research_pair']],
            'total_trades':0,'trades':[],'profit_total_abs':0,'profit_factor':0,'max_drawdown_abs':0,
            'profit_total':0,'starting_balance':1000,'final_balance':1000}
        with zipfile.ZipFile(archive,'w')as zipped:
            zipped.writestr('result.json',S.canonical({'strategy':{strategy:report}}))
            zipped.writestr('result_config.json',S.canonical(cfg))
            zipped.writestr('result_'+strategy+'.py',plan['strategy_source'])
        artifact={'path':str(archive),'bytes':archive.stat().st_size,'sha256':S.file_hash(archive)}
        metric,evidence=Node.exact_backtest_metrics([artifact],invocation)
        self.assertEqual(metric['trades'],0)
        self.assertEqual(evidence['strategy_sha256'],job['strategy_sha256'])
        with self.assertRaises(ValueError):Node._local_result_runs({'research_status':'LOCAL_UNSIGNED_COMPLETE','runs':[{'metrics':metric}]*4},7)

    def test_configured_current_has_no_calendar_extension_or_implicit_redownload(self):
        result=I.make_native_plan(self.root,self.original.at)
        self.assertFalse(result['ready'])
        self.assertEqual(result['reason'],'WAIT_PREREGISTERED_RESEARCH_INPUT_CHANGE')
        (self.root/C.NODE_RESEARCH_PATH).unlink()
        self.assertFalse(I.make_native_plan(self.root,self.original.at)['ready'])
        self.assertEqual(R.local_context(self.root,self.version)['research_configuration'],self.config)

    def test_pinned_market_data_uses_selected_bytes_and_preserves_question_identity(self):
        base = I.version_path(self.root, self.version, native=True)
        ref = {"input_version": self.version, "manifest_sha256": S.file_hash(base/"MANIFEST.json")}
        old = R.local_context(self.root, self.version)
        for change, reason in (({"preheat_hours": self.config["preheat_hours"]+24}, "input_market_source_scope"),
                               ({"market_data_source": dict(ref, manifest_sha256="a"*64)}, "input_market_source_manifest")):
            other = dict(self.config, market_data_source=ref)
            other.update(change)
            S.atomic(self.root/C.NODE_RESEARCH_PATH, other)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, reason):
                I.seed_stage(self.root, I.make_native_plan(self.root, self.original.at))
        S.atomic(self.root/C.NODE_RESEARCH_PATH, dict(self.config, market_data_source=ref))
        plan = I.make_native_plan(self.root, self.original.at)
        self.assertEqual(plan["identity"]["previous_input_version"], self.version)
        seed = I.seed_stage(self.root, plan)
        self.assertEqual(seed["phases"], [])
        self.assertEqual(set(seed["files"]), set(I.NAMES))
        receipt = dict(self.receipt, plan_id=plan["plan_id"], execution_id=plan["execution_id"],
                       closed_snapshot=I.freeze_closed_snapshot(self.root, plan))
        adopted = I.publish(self.root, plan, receipt)
        self.assertNotEqual(adopted, self.version)
        self.assertEqual(R._fresh_input(old), R._fresh_input(R.local_context(self.root, adopted)))

    def test_pinned_market_bytes_must_still_match_at_publication(self):
        base = I.version_path(self.root, self.version, native=True)
        ref = {"input_version": self.version, "manifest_sha256": S.file_hash(base/"MANIFEST.json")}
        S.atomic(self.root/C.NODE_RESEARCH_PATH, dict(self.config, market_data_source=ref))
        plan = I.make_native_plan(self.root, self.original.at)
        I.seed_stage(self.root, plan)
        name = I.NAMES[0]
        staged = I.stage_path(self.root, plan)/"futures"/name
        rows = json.loads(staged.read_bytes())
        rows[0][1] += 1
        staged.write_bytes(S.canonical(rows)+b"\n")
        receipt = dict(self.receipt, plan_id=plan["plan_id"], execution_id=plan["execution_id"],
                       closed_snapshot=I.freeze_closed_snapshot(self.root, plan))
        with self.assertRaisesRegex(ValueError, "input_market_source_changed"):
            I.publish(self.root, plan, receipt)
        (base/"futures"/name).write_bytes(b"[]\n")
        with self.assertRaisesRegex(ValueError, "input_market_source_changed"):
            I.seed_stage(self.root, plan)
        self.assertEqual(S.load(self.root/"state/continuation.json")["input_version_current"], self.version)

    def stage_referenced_input(self):
        base = I.version_path(self.root, self.version, native=True)
        ref = {"input_version": self.version, "manifest_sha256": S.file_hash(base/"MANIFEST.json")}
        S.atomic(self.root/C.NODE_RESEARCH_PATH, dict(self.config, market_data_source=ref))
        plan = I.make_native_plan(self.root, self.original.at)
        I.seed_stage(self.root, plan)
        return plan, dict(self.receipt, plan_id=plan["plan_id"], execution_id=plan["execution_id"],
                          closed_snapshot=I.freeze_closed_snapshot(self.root, plan))

    def test_restore_interrupted_pinned_input_preserves_fresh_and_old_questions(self):
        import shutil
        import tempfile
        import consume_feedback as F
        from producer import macos_backup_v1 as B

        old_context = R.local_context(self.root, self.version)
        origin = I.version_path(self.root, self.version, native=True)
        ref = {"input_version": self.version, "manifest_sha256": S.file_hash(origin/"MANIFEST.json")}
        level = next(c for c in self.config["coordinates"] if c[0] == "trend")
        cross = [*level, "fresh_ema_cross"]
        cfg = dict(self.config, coordinates=[*self.config["coordinates"], cross], market_data_source=ref)
        S.atomic(self.root/C.NODE_RESEARCH_PATH, cfg)
        plan = I.make_native_plan(self.root, self.original.at)
        self.assertEqual(I.seed_stage(self.root, plan)["phases"], [])
        receipt = dict(self.receipt, plan_id=plan["plan_id"], execution_id=plan["execution_id"],
                       closed_snapshot=I.freeze_closed_snapshot(self.root, plan))
        with patch.object(I, "_adopt", side_effect=OSError("interrupted before pointer")):
            with self.assertRaises(OSError):
                I.publish(self.root, plan, receipt)
        self.assertEqual(I.current(self.root)["input_version"], self.version)
        before_jobs = S.jobs(self.root)
        cursor = F.transport_cursor(self.root)
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp).resolve()
            stage, restored = lab/"data", lab/"restored"
            restored.mkdir()
            for name in B.RW:
                target = stage/"runtime"/name
                if (self.root/name).exists():
                    shutil.copytree(self.root/name, target)
            with (lab/"snapshot.gz").open("x+b") as archive:
                B.capture_tree(stage, archive)
                archive.seek(0)
                proof = B.restore_stdin(archive, restored, modules=(S,F))
            self.assertEqual((proof["jobs"], proof["cursor"]), (len(before_jobs), cursor))
            # Use the restored data at the fixture's original mount points.
            for data in (restored/"runtime").iterdir():
                (self.root/data.name).rename(lab/("prior-"+data.name))
                data.rename(self.root/data.name)
            version = I.publish(self.root, plan, receipt)
            self.assertEqual(I.publish(self.root, plan, receipt), version)
            new_context = R.local_context(self.root, version)
            self.assertEqual(C.authorized_reference(new_context["manifest"]["identity"])["value"], cfg)
            self.assertEqual(new_context["data_sha256"], old_context["data_sha256"])
            def questions(ctx):
                catalogue = R._fresh_catalogue(self.root, ctx)
                return {(tuple(m["coordinate"]), m["pair"]): R._fresh_candidate(
                    self.root, ctx, catalogue, m, S.state_locked(self.root), {})["research_question_sha256"]
                    for m in catalogue["identity"]["members"] if m["coordinate"] in (level, cross)}
            old, new = questions(old_context), questions(new_context)
            self.assertEqual({k: new[k] for k in old}, old)
            fresh = [new[(tuple(cross), pair)] for pair in self.config["pairs"]]
            self.assertEqual(len(set(fresh)), len(self.config["pairs"]))
            self.assertFalse(set(fresh) & set(old.values()))
            self.assertEqual(S.jobs(self.root), before_jobs)

    def test_published_input_separates_economics_from_exact_authorization(self):
        plan, receipt = self.stage_referenced_input()
        version = I.publish(self.root, plan, receipt)
        manifest = I.resolve(self.root, {"input_version": version})["manifest"]
        identity = manifest["identity"]
        original = C.node_research(self.root)
        economic = identity["research_configuration"]
        self.assertEqual(economic["value"], self.config)
        self.assertEqual(C.authorized_reference(identity), original)
        self.assertNotEqual(economic["sha256"], original["sha256"])
        self.assertEqual(I.make_native_plan(self.root)["reason"], "WAIT_PREREGISTERED_RESEARCH_INPUT_CHANGE")
        freeze = self.root/"freeze/research_configs"
        for ref in (original, economic):
            path = freeze/(ref["sha256"]+".json")
            raw = path.read_bytes()
            self.assertEqual(S.digest(raw), ref["sha256"])
            path.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError, "research_configuration_original_changed"):
                I.resolve(self.root, {"input_version": version})
            path.write_bytes(raw)
        changed = deepcopy(manifest)
        changed["identity"]["market_data_source"]["input_version"] = "a"*64
        with self.assertRaisesRegex(ValueError, "research_configuration_original_changed"):
            C.frozen_research(self.root, changed)
        self.assertEqual(I.publish(self.root, plan, receipt), version)

    def test_recovery_checks_both_rename_directories_and_rejects_a_misplaced_intent(self):
        plan, receipt = self.stage_referenced_input()
        stage = I.stage_path(self.root, plan)
        versions = I.version_path(self.root, self.version, native=True).parent
        sync = S.sync_directory
        for barrier in (stage.parent, versions):
            def fail_after_rename(path):
                if path == barrier and not stage.exists():
                    raise OSError("interrupted directory sync")
                sync(path)
            with patch.object(S, "sync_directory", side_effect=fail_after_rename):
                with self.assertRaisesRegex(OSError, "interrupted directory sync"):
                    I.publish(self.root, plan, receipt)
            self.assertEqual(S.load(self.root/"state/continuation.json")["input_version_current"], self.version)
        intents = self.root/"state/input_download"
        intent = intents/(plan["plan_id"]+".publish.json")
        genuine = intent.read_bytes()
        old = intents/(self.plan["plan_id"]+".publish.json")
        intent.write_bytes(old.read_bytes())
        with self.assertRaisesRegex(ValueError, "input_publish_conflict"):
            I.publish(self.root, plan, receipt)
        intent.write_bytes(genuine)
        with self.assertRaisesRegex(ValueError, "download_receipt_identity"):
            I.publish(self.root, plan, dict(receipt, wall_seconds=999))
        self.assertEqual(S.load(self.root/"state/continuation.json")["input_version_current"], self.version)
        expected = json.loads(genuine)["version"]
        self.assertEqual(I.publish(self.root, plan, receipt), expected)
        self.assertEqual(I.publish(self.root, plan, receipt), expected)
        self.assertEqual(len(S.jobs(self.root)), 97)

    def test_interrupted_raw_directory_sync_preserves_original_before_selected_file(self):
        base = I.version_path(self.root, self.version, native=True)
        ref = {"input_version": self.version, "manifest_sha256": S.file_hash(base/"MANIFEST.json")}
        S.atomic(self.root/C.NODE_RESEARCH_PATH, dict(self.config, market_data_source=ref))
        plan = I.make_native_plan(self.root, self.original.at)
        I.seed_stage(self.root, plan)
        stage = I.stage_path(self.root, plan)
        sync = S.sync_directory
        def interrupt(path):
            if path == stage/"raw/futures":
                raise OSError("interrupted raw directory sync")
            sync(path)
        with patch.object(S, "sync_directory", side_effect=interrupt):
            with self.assertRaisesRegex(OSError, "interrupted raw directory sync"):
                I.freeze_closed_snapshot(self.root, plan)
        name = I.input_names(plan)[0]
        self.assertFalse((stage/"futures"/name).exists())
        self.assertEqual(S.file_hash(stage/"raw/futures"/name), S.file_hash(base/"futures"/name))
        self.assertEqual(S.load(self.root/"state/continuation.json")["input_version_current"], self.version)
        snapshot = I.freeze_closed_snapshot(self.root, plan)
        self.assertEqual(snapshot["files"][name]["selected_sha256"], S.file_hash(base/"futures"/name))

    def test_later_attempt_recovers_prior_committed_attempt_only_with_original_receipt(self):
        plan, receipt = self.stage_referenced_input()
        with patch.object(I, "_adopt", side_effect=OSError("interrupted after rename")):
            with self.assertRaises(OSError):
                I.publish(self.root, plan, receipt)
        later = I.make_native_plan(self.root, self.original.at, attempt=2)
        retry = dict(receipt, attempt=2, execution_id=later["execution_id"])
        original = self.root/"state/input_download"/(plan["execution_id"]+".receipt.json")
        for raw in (None, S.canonical(receipt)+b" \n"):
            if raw:
                original.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "download_receipt_identity"):
                I.publish(self.root, later, retry)
        S.atomic(original, receipt)
        expected = S.load(original.with_name(plan["plan_id"]+".publish.json"))["version"]
        self.assertEqual(I.publish(self.root, later, retry), expected)
        self.assertEqual(I.current(self.root)["input_version"], expected)

    def test_inflight_recovery_stays_with_the_recorded_plan_and_attempt(self):
        plan, receipt = self.stage_referenced_input()
        config = S.load(self.root/C.NODE_RESEARCH_PATH)
        config["criteria"]["minimum_trades"] += 1
        S.atomic(self.root/C.NODE_RESEARCH_PATH, config)
        other = I.make_native_plan(self.root, self.original.at)
        I.seed_stage(self.root, other)
        other_receipt = dict(receipt, plan_id=other["plan_id"], execution_id=other["execution_id"],
                             closed_snapshot=I.freeze_closed_snapshot(self.root, other))
        directory = self.root/"state/input_download"
        S.atomic(directory/(other["execution_id"]+".plan.json"), other)
        S.atomic(directory/(other["execution_id"]+".receipt.json"), other_receipt)
        with patch.object(I, "_adopt", side_effect=OSError("interrupted after rename")):
            with self.assertRaises(OSError):
                I.publish(self.root, other, other_receipt)
        self.assertEqual(plan["identity"]["previous_input_version"], other["identity"]["previous_input_version"])
        path = directory/(plan["execution_id"]+".plan.json")
        # Older continuations may record only execution_id.
        pending = {"state":"DOWNLOAD_RUNNING", "execution_id":plan["execution_id"]}
        S.observe(self.root, input_update=pending)
        S.atomic(directory/(plan["execution_id"]+".receipt.json"), receipt)
        for changed in (other, dict(plan, attempt=2), dict(plan, identity=other["identity"])):
            S.atomic(path, changed)
            with patch.object(I, "publish", side_effect=AssertionError("foreign publication called")):
                held = I.advance(self.root, "unused", run=lambda *args: self.fail("second child"))
            self.assertEqual((held["state"], held["reason"], held["execution_id"]),
                             ("DOWNLOAD_RECONCILE_REQUIRED", "input_pending_plan_identity", plan["execution_id"]))
            self.assertEqual(I.current(self.root)["input_version"], self.version)
        S.atomic(path, plan)
        S.observe(self.root, input_update=dict(pending, plan_id=other["plan_id"]))
        self.assertEqual(I.advance(self.root, "unused")["state"], "DOWNLOAD_RECONCILE_REQUIRED")
        S.observe(self.root, input_update=pending)
        result = I.advance(self.root, "unused", run=lambda *args: self.fail("second child"))
        self.assertEqual(result["state"], "PUBLISHED")
        restored = I.current(self.root)["manifest"]
        self.assertEqual(restored["download_receipt"], receipt)
        self.assertEqual(len(S.jobs(self.root)), 97)

    def test_single_pair_source_requires_and_copies_exactly_that_pairs_three_files(self):
        source = I.version_path(self.root, self.version, native=True)
        profile = dict(self.config, pairs=self.config["pairs"][:1])
        ref = {"input_version": self.version, "manifest_sha256": S.file_hash(source/"MANIFEST.json")}
        S.atomic(self.root/C.NODE_RESEARCH_PATH, dict(profile, market_data_source=ref))
        with self.assertRaisesRegex(ValueError, "input_market_source_scope"):
            I.seed_stage(self.root, I.make_native_plan(self.root, self.original.at))
        S.atomic(self.root/C.NODE_RESEARCH_PATH, profile)
        plan = I.make_native_plan(self.root, self.original.at)
        for name in I.input_names(plan):
            S.exclusive(I.stage_path(self.root, plan)/"futures"/name, (source/"futures"/name).read_bytes())
        receipt = dict(self.receipt, plan_id=plan["plan_id"], execution_id=plan["execution_id"],
                       closed_snapshot=I.freeze_closed_snapshot(self.root, plan))
        version = I.publish(self.root, plan, receipt)
        manifest = I.version_path(self.root, version, native=True)/"MANIFEST.json"
        S.atomic(self.root/C.NODE_RESEARCH_PATH, dict(profile, market_data_source={
            "input_version": version, "manifest_sha256": S.file_hash(manifest)}))
        pin_plan = I.make_native_plan(self.root, self.original.at)
        seed = I.seed_stage(self.root, pin_plan)
        self.assertEqual(seed["phases"], [])
        self.assertEqual(set(seed["files"]), set(I.input_names(plan)))
        self.assertEqual(len(seed["files"]), 3)

    def test_threshold_edit_does_not_recount_an_existing_economic_question(self):
        R.preregister_fresh(self.root,self.version);first=L._local_reserve(self.root,R)
        old=S.update_job(self.root,first['candidate_hash'],status='FAILED')
        changed=deepcopy(self.config);changed['criteria']['minimum_trades']=31
        S.atomic(self.root/C.NODE_RESEARCH_PATH,changed);plan=I.make_native_plan(self.root,self.original.at)
        previous=I.resolve(self.root,{'input_version':self.version})
        folder=I.stage_path(self.root,plan)/'futures';folder.mkdir(parents=True)
        for name in I.input_names(plan):(folder/name).write_bytes((Path(previous['config']['datadir'])/'raw/futures'/name).read_bytes())
        receipt=dict(self.receipt,plan_id=plan['plan_id'],execution_id=plan['execution_id'],
            closed_snapshot=I.freeze_closed_snapshot(self.root,plan))
        version=I.publish(self.root,plan,receipt)
        R.preregister_fresh(self.root,version);second=L._local_reserve(self.root,R)
        self.assertNotEqual(second['research_pair'],old['research_pair'])
        self.assertNotEqual(second['research_question_sha256'],old['research_question_sha256'])
        self.assertEqual(S.jobs(self.root)[-2],old)
        self.assertEqual(L._local_job_binding(self.root,old),old)

    def test_priority_changes_the_next_family_without_recounting_old_questions(self):
        R.preregister_fresh(self.root,self.version);first=L._local_reserve(self.root,R)
        old_plan=S.load(self.root/'freeze/native_plans'/(first['local_plan_id']+'.json'))
        old=S.update_job(self.root,first['candidate_hash'],status='FAILED')
        old_context=R.local_context(self.root,self.version)
        old_catalogue=R._fresh_catalogue(self.root,old_context)
        changed=deepcopy(self.config);changed['family_priority']=['breakout','trend','mean_reversion']
        changed['omit_unused_breakout_atr']=True
        S.atomic(self.root/C.NODE_RESEARCH_PATH,changed);plan=I.make_native_plan(self.root,self.original.at)
        previous=I.resolve(self.root,{'input_version':self.version})
        folder=I.stage_path(self.root,plan)/'futures';folder.mkdir(parents=True)
        for name in I.input_names(plan):(folder/name).write_bytes((Path(previous['config']['datadir'])/'raw/futures'/name).read_bytes())
        receipt=dict(self.receipt,plan_id=plan['plan_id'],execution_id=plan['execution_id'],
            closed_snapshot=I.freeze_closed_snapshot(self.root,plan))
        version=I.publish(self.root,plan,receipt);context=R.local_context(self.root,version)
        catalogue=R._fresh_catalogue(self.root,context)
        self.assertEqual(catalogue['identity']['members'][0]['family'],'breakout')
        self.assertEqual({m['member_id']for m in catalogue['identity']['members']},
                         {m['member_id']for m in old_catalogue['identity']['members']})
        bo=next(m for m in old_catalogue['identity']['members']if m['family']=='breakout')
        old_bo=R._fresh_candidate(self.root,old_context,old_catalogue,bo,S.state_locked(self.root),{})
        new_bo=R._fresh_candidate(self.root,context,catalogue,bo,S.state_locked(self.root),{})
        self.assertEqual(old_bo['research_question_sha256'],new_bo['research_question_sha256'])
        self.assertNotEqual(old_bo['strategy_source'],new_bo['strategy_source'])
        self.assertNotIn('dataframe["atr"]',new_bo['strategy_source'])
        same=next(m for m in catalogue['identity']['members']if
            m['mechanism_semantic_sha256']==old_plan['identity']['mechanism_semantic_sha256']and m['pair']==first['research_pair'])
        probe=R._fresh_candidate(self.root,context,catalogue,same,S.state_locked(self.root),{})
        self.assertEqual(probe['research_question_sha256'],first['research_question_sha256'])
        R.preregister_fresh(self.root,version);second=L._local_reserve(self.root,R)
        selected=S.load(self.root/'freeze/native_plans'/(second['local_plan_id']+'.json'))
        member=next(m for m in catalogue['identity']['members']if m['member_id']==selected['member_id'])
        self.assertEqual(member['family'],'breakout')
        self.assertEqual(S.jobs(self.root)[-2],old);self.original.preserved()

    def test_installed_configured_node_is_in_the_real_loaded_source_closure(self):
        R.preregister_fresh(self.root,self.version)
        for name in ('node_runtime_v1.py','public_market_proxy_v1.py'):
            (self.root/'producer'/name).write_bytes((ROOT/'producer'/name).read_bytes())
        (self.root/'producer/analysis_gate_v1.py').write_bytes((ROOT/'core/producer/analysis_gate_v1.py').read_bytes())
        names=set(R.EXECUTION_MODULES)|{'producer/__init__.py','runner/research_item.py','producer/node_runtime_v1.py','producer/analysis_gate_v1.py'}
        manifest={'source_commit':'1'*40,'source_tag':'r53-mini-inert-b1','fixture':'NOT_ADOPTION',
            'files':{name:{'bytes':(self.root/name).stat().st_size,'sha256':S.file_hash(self.root/name),'mode':'100644'}for name in names}}
        S.atomic(self.root/'NODE_SOURCE_MANIFEST.json',manifest)
        os.environ.update(QF_NATIVE_SOURCE_COMMIT=manifest['source_commit'],QF_NATIVE_SOURCE_TAG=manifest['source_tag'],
            QF_NODE_SOURCE_MANIFEST_SHA256=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json'),QF_NATIVE_ENGINE_IMAGE=R.ENGINE_IMAGE)
        policy=S.load(self.root/'freeze/native_test_adoption.json');policy['source_manifest_sha256']=os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']
        S.atomic(self.root/'freeze/native_test_adoption.json',policy)
        os.environ['QF_NATIVE_TEST_POLICY_SHA256']=S.file_hash(self.root/'freeze/native_test_adoption.json')
        code="""import json,pathlib,sys
root=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(root),str(root/'producer'),str(root/'runner')]
from producer import runtime_context_v1 as R
import research_item as core
loaded=R.loaded_execution(root,core)
if 'producer/node_runtime_v1.py'not in loaded['loaded_files']:raise AssertionError('Node not measured')
if 'producer/analysis_gate_v1.py'not in loaded['loaded_files']:raise AssertionError('Analysis dependency not measured')
print(json.dumps({'loaded_node':True,'source_manifest_sha256':loaded['manifest_sha256']}))
"""
        result=subprocess.run([sys.executable,'-B','-c',code,str(self.root)],capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertTrue(json.loads(result.stdout)['loaded_node'])


if __name__=='__main__':unittest.main(verbosity=2)
