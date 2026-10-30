"""Synthetic selection/context tests; never real ETH/BNB execution or cost use.

The 10000 operators/315-block fixture has synthetic counts. Original native
S/H semantic mappings and existing PC byte contracts are exercised unchanged.
"""
from copy import deepcopy
import importlib
import shutil
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/'tests'),str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'),str(ROOT/'producer')]
import l0_pair_selector_v1 as P
import l0_downstream_selector_v2 as V
import l0_vectorized_v1 as L
import l0_refinement_v1 as R
import l0_run_files_v1 as F
import supply_core as S
import historical_research_v1 as H
import continuing_plan as C
import input_versions as I
import pair_context_v1 as PC
import test_r41_l0_downstream_selector_v2 as old_tests
import r53_fixed_science_fixture as fixed_science
CURRENT_MODULES=dict(P=P,V=V,L=L,R=R,F=F,S=S,H=H,C=C,I=I,PC=PC)
_fixed=fixed_science.modules()
P,V,L,R,F,S,H,C,I,PC=(_fixed[n]for n in ('l0_pair_selector_v1','l0_downstream_selector_v2',
    'l0_vectorized_v1','l0_refinement_v1','l0_run_files_v1','supply_core','historical_research_v1',
    'continuing_plan','input_versions','pair_context_v1'))


class PairSelector(unittest.TestCase):
    """Old71-positive pair science is fixed R51, not current-source adoption."""
    def setUp(self):
        scope=fixed_science.scientific_import_scope();scope.__enter__()
        self.addCleanup(scope.__exit__,None,None,None)
    @classmethod
    def setUpClass(cls):
        old_tests.Downstream.setUpClass(); cls.addClassCleanup(old_tests.Downstream.tearDownClass)
        cls.old = deepcopy(old_tests.Downstream.old)
        cls.v2 = V.freeze_policy(cls.old); cls.policy = P.freeze_policy(cls.old,cls.v2)
        cls.rows = old_tests.Downstream.rows; cls.native = old_tests.Downstream.native
        cls.binding = old_tests.Downstream.binding
        cls.keys = {(f,p):{cls.native[r['candidate_id']]['native_mechanism_pair_key'] for r in cls.rows
                          if r['family']==f and r['pair']==p} for f in L.FAMILIES for p in L.PAIRS}
        cls.bases = {p:dict(old_tests.Downstream.basis,pair=p) for p in L.PAIRS}
        cls.refs = {p:{'pair':p,'pair_context_id':S.digest(['SYNTHETIC_CONTEXT',p]),
                       'pair_context_manifest_sha256':S.digest(['SYNTHETIC_MANIFEST',p])} for p in L.PAIRS[1:]}

    def select(self,*,seen=(),rows=None,parent='6'*64,bases=None,refs=None,policy=None,binding=None):
        with patch.object(R,'native_identity',side_effect=lambda r,**kw:deepcopy(self.native[r['candidate_id']])):
            return P._select(self.rows if rows is None else rows,self.policy if policy is None else policy,self.old,
                seen_native_pair_keys=seen,supply=S,history=H,actual_parent_plan_id=parent,
                bases=self.bases if bases is None else bases,refs=self.refs if refs is None else refs,
                unavailable_by_pair={},source_binding=self.binding if binding is None else binding)

    def test_new_frozen_policy_preserves_BTC_V2_and_original_scope_without_TTL(self):
        before=Path(V.__file__).read_bytes(); old=deepcopy(self.old)
        self.assertEqual(P.freeze_policy(self.old,self.v2),self.policy)
        self.assertEqual(importlib.import_module('producer.l0_pair_selector_v1').freeze_policy(self.old,self.v2),self.policy)
        self.assertEqual(S.digest(before),P.BTC_V2_SHA256)
        self.assertEqual(before,Path(V.__file__).read_bytes());self.assertEqual(old,self.old)
        policy=self.policy['policy'];self.assertEqual(policy['pairs'],list(L.PAIRS))
        self.assertEqual(policy['parent_scope_sha256'],self.old['policy']['parent_scope_sha256'])
        self.assertNotIn('expires_at',policy);self.assertNotIn('owner_envelope',policy)
        wrong=deepcopy(self.v2);wrong['policy']['safe_concurrency']=2
        with self.assertRaisesRegex(ValueError,'BTC_V2_changed'):P.freeze_policy(self.old,wrong)
        wrong=deepcopy(self.policy);wrong['policy']['batch_size']=3
        with self.assertRaisesRegex(ValueError,'changed_after_freeze'):self.select(policy=wrong)

    def test_three_pair_family_blocks_native_source_and_exact_twenty_percent(self):
        body=self.select()['proposal']
        self.assertEqual(body['candidate_count'],15);self.assertEqual(body['exploration_count'],3)
        self.assertEqual({x['family'] for x in body['candidates']},set(L.FAMILIES))
        self.assertEqual({x['pair'] for x in body['candidates']},set(L.PAIRS))
        for f in L.FAMILIES:
            for p in L.PAIRS:
                items=[r for r in body['candidates'] if r['family']==f and r['pair']==p]
                if items:self.assertEqual(len(items),5);self.assertEqual(sum(r['selection']=='EXPLORE' for r in items),1)
        for item in body['candidates']:
            self.assertEqual(item['native_mechanism_pair_key'],H.candidate_identity_key(item['pair'],item['native_mechanism_semantic_sha256']))
            self.assertEqual(item['source_sha256'],S.digest(S.render(item['frozen_row'],item['param_id']).encode()))
            self.assertEqual(item['timerange'],H.IS_RANGE)
            if item['pair']!=L.PAIRS[0]:
                self.assertEqual(item['pair_context_ref'],self.refs[item['pair']])
                self.assertEqual(item['pair_context_id'],self.refs[item['pair']]['pair_context_id'])
            else:self.assertIsNone(item['pair_context_ref'])
        self.assertLessEqual(len(L._raw(body)),50000);self.assertFalse(body['economic_or_bandit_winner'])

    def test_seen_is_pair_specific_and_fresh_parent_plan_never_repeats(self):
        first=self.select();keys={x['native_mechanism_pair_key'] for x in first['proposal']['candidates']}
        second=self.select(seen=keys,parent=first['proposal_sha256'])
        self.assertFalse(keys & {x['native_mechanism_pair_key'] for x in second['proposal']['candidates']})
        self.assertEqual(second['proposal']['parent_plan_id'],first['proposal_sha256'])
        one=next(iter(self.keys[L.FAMILIES[0],L.PAIRS[0]]))
        body=self.select(seen={one})['proposal'];self.assertNotIn(one,{r['native_mechanism_pair_key'] for r in body['candidates']})
        self.assertEqual(self.select(seen=list(reversed(sorted(keys))),parent=first['proposal_sha256']),second)

    def test_only_resolved_pairs_can_select_and_small_pools_are_five_quantized(self):
        for p in L.PAIRS:
            body=self.select(bases={p:self.bases[p]},refs={} if p==L.PAIRS[0] else {p:self.refs[p]})['proposal']
            self.assertEqual({x['pair'] for x in body['candidates']},{p})
        all_keys=set().union(*self.keys.values());keep=sorted(self.keys[L.FAMILIES[0],L.PAIRS[1]])
        for remain,size in ((14,10),(9,5),(4,0),(0,0)):
            result=self.select(seen=all_keys-set(keep[:remain]))
            if size:self.assertEqual(result['proposal']['candidate_count'],size)
            else:self.assertEqual(result['state'],'WAIT_NO_COMPLETE_FIVE_ITEM_RESOLVED_PAIR_BLOCK')

    def test_late_truncated_duplicate_or_unknown_source_cannot_emit_partial_batch(self):
        with self.assertRaisesRegex(ValueError,'complete_result_count'):self.select(rows=self.rows[:-1])
        with self.assertRaisesRegex(ValueError,'duplicate'):self.select(rows=self.rows[:-1]+[self.rows[0]])
        def broken():
            yield from self.rows[:-1];raise OSError('SYNTHETIC_LAST_BLOCK_MISSING')
        with self.assertRaisesRegex(OSError,'LAST_BLOCK_MISSING'):self.select(rows=broken())
        with self.assertRaisesRegex(ValueError,'source_binding'):self.select(binding=dict(self.binding,inputs_sha256='f'*64))
        with self.assertRaisesRegex(ValueError,'seen_unknown'):self.select(seen={'UNKNOWN'})

    def context_fixture(self,case):
        # One row per kind is an explicit synthetic metadata fixture, not real
        # complete IS data; the original source/coverage validator owns reality.
        cfg={'datadir':str(case.root/'source'),'timeframe':'1h','trading_mode':'futures','margin_mode':'isolated',
             'exchange':{'pair_whitelist':[H.PAIRS[0]]},'fee':0.0005}
        rules={'ranges':{'in_sample':H.IS_RANGE,'out_of_sample_reserved':H.OLD_OOS},
               'engine':{'version_expected':'2026.9'},'costs':{'fee_declared':0.0005,'funding':'UNKNOWN'},'keep_rules':{'min_trades':20}}
        cfgraw=S.canonical(cfg)+b'\n';rulesraw=S.canonical(rules)+b'\n'
        contexts={};bindings={};requests={};payloads={}
        for pair in L.PAIRS:
            names=PC._names(pair,H);data={};binding={'pair':pair,'timeframe':'1h','interval':H.IS_RANGE,'preheat_hours':240}
            requests[pair]={}
            for k,name in names.items():
                raw=S.canonical([[L.IS_START-240*L.HOUR_MS,1,2,1,2,3]])+b'\n';data[name]=raw
                binding[k]={'interval_sha256':S.digest(raw),'rows':1,'complete':True,'closed':True,'fabricated':False}
                requests[pair][name]={'sha256':S.digest(raw),'bytes':len(raw)}
            old=case.header['inputs']['data'][pair]
            requests[pair][names['futures']]={'sha256':old['sha256'],'bytes':old['bytes']}
            bindings[pair]=binding;payloads[pair]=data
            contexts[pair]={'relative':'data/historical_versions/SYNTHETIC/'+pair.split('/')[0],
                            'data_sha256':{n:S.digest(raw) for n,raw in data.items()}}
        producer=case.root/'producer';producer.mkdir(exist_ok=True)
        historyraw=((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer/history_runtime.py').read_bytes()
        (producer/'history_runtime.py').write_bytes(historyraw)
        identity={'request':{'pairs':requests},'data':bindings,'strategy_module_sha256':S.file_hash(Path(H.__file__)),
                  'source_module_sha256':S.digest(historyraw)}
        version=S.digest(identity);h={'version':version,'identity':identity,'contexts':contexts}
        hraw=S.canonical(h)+b'\n';p=case.root/'freeze/history';p.mkdir(parents=True)
        (p/(version+'.json')).write_bytes(hraw)
        state={'historical_research':{'version':version,'manifest_sha256':S.digest(hraw),'used_cpu_seconds':7200}}
        bases={L.PAIRS[0]:dict(self.bases[L.PAIRS[0]],data_sha256={n:v['sha256'] for n,v in requests[L.PAIRS[0]].items()})}
        refs={};resolved={}
        for pair in L.PAIRS[1:]:
            plan=PC.prepare_context(root=str(case.root),pair=pair,config_raw=cfgraw,rules_raw=rulesraw,
                selected_data=payloads[pair],data_binding=bindings[pair],history=H,
                lineage={'parent_plan_id':'6'*64,'parent_scope_sha256':self.policy['policy']['parent_scope_sha256'],
                         'l0_run_id':F.LEGACY_71_RUN,'selector_version':P.VERSION,'selector_sha256':self.policy['policy_sha256']},
                input_provenance={'kind':'HISTORY_SELECTED_INPUTS_V1','history_manifest_version':version,
                    'manifest_ref':'freeze/history/'+version+'.json','manifest_sha256':S.digest(hraw),
                    'context_relative':contexts[pair]['relative']})
            ref=plan['job_context'];refs[pair]=ref
            resolved[pair]=PC.resolve_context(root=str(case.root),manifest_raw=plan['manifest_raw'],files=plan['files'],
                job=dict(ref,stage='IS',timerange=H.IS_RANGE),history=H)
            value=resolved[pair]
            bases[pair]={'pair':pair,'timeframe':'1h','timerange':H.IS_RANGE,'engine_version':'2026.9',
                'data_sha256':value['data_sha256'],'config_sha256':value['manifest']['config_sha256'],
                'evaluation_sha256':S.digest(value['rules']),'costs_sha256':S.digest(value['rules']['costs'])}
        def resolver(root,job):
            if any(job.get(k)!=refs[job['pair']][k] for k in P.REF_KEYS):raise ValueError('SYNTHETIC_BAD_REF')
            return deepcopy(resolved[job['pair']])
        return state,bases,refs,resolved,resolver

    def case(self):
        item=old_tests.Downstream('test_full_original315_chain_is_readonly_input_no_scan_no_state_or_7200_change')
        item.setUp();self.addCleanup(item.doCleanups)
        return item.fixture_case()

    def contexts(self,case,state,bases,refs,resolver):
        return P._contexts(case.root,state,self.policy,bases,refs,history=H,supply=S,resolver=resolver)

    def test_actual_PC_bytes_and_original_H_three_coin_data_resolve_pair_specific_costs(self):
        case=self.case();state,bases,refs,resolved,resolver=self.context_fixture(case)
        before=deepcopy(state);actual,valid,wait=self.contexts(case,state,bases,refs,resolver)
        self.assertEqual(actual,bases);self.assertEqual(valid,refs);self.assertEqual(wait,{})
        self.assertEqual(state,before);self.assertEqual(state['historical_research']['used_cpu_seconds'],7200)
        self.assertNotEqual(valid[L.PAIRS[1]]['pair_context_id'],valid[L.PAIRS[2]]['pair_context_id'])

    def test_bad_or_missing_eth_ref_never_falls_back_to_BTC_or_borrowed_cost(self):
        case=self.case();state,bases,refs,resolved,resolver=self.context_fixture(case)
        for mutate in ('missing','wrong_pair','wrong_cost','wrong_engine','old_oos','wrong_lineage','wrong_H_data'):
            b,r,out=deepcopy(bases),deepcopy(refs),deepcopy(resolved);eth=L.PAIRS[1]
            if mutate=='missing':r.pop(eth)
            elif mutate=='wrong_pair':r[eth]['pair']=L.PAIRS[0]
            elif mutate=='wrong_cost':b[eth]['costs_sha256']=b[L.PAIRS[0]]['costs_sha256']
            elif mutate=='wrong_engine':b[eth]['engine_version']='2026.8'
            elif mutate=='old_oos':b[eth]['timerange']=H.OLD_OOS
            else:
                identity=out[eth]['manifest']['identity']
                if mutate=='wrong_lineage':identity['lineage']['selector_sha256']='0'*64
                else:identity['data_binding']=deepcopy(identity['data_binding']);identity['data_binding']['futures']['interval_sha256']='0'*64
            def changed(root,job):return out[job['pair']]
            actual,valid,wait=self.contexts(case,state,b,r,changed)
            self.assertNotIn(eth,actual);self.assertNotIn(eth,valid);self.assertIn(eth,wait)
            body=self.select(bases=actual,refs=valid)['proposal']
            self.assertNotIn(eth,{x['pair'] for x in body['candidates']})
            self.assertTrue(all(x['pair']!=L.PAIRS[0] or x['pair_context_ref'] is None for x in body['candidates']))

    def test_broken_global_history_is_not_downgraded_to_empty_valid_input(self):
        case=self.case();state,bases,refs,resolved,resolver=self.context_fixture(case)
        state['historical_research']['manifest_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'H_manifest_binding'):self.contexts(case,state,bases,refs,resolver)
        state['historical_research']['manifest_sha256']=S.digest(next((case.root/'freeze/history').glob('*.json')).read_bytes())
        with self.assertRaisesRegex(OSError,'DISK'):
            self.contexts(case,state,bases,refs,lambda *a:(_ for _ in ()).throw(OSError('SYNTHETIC_DISK')))

    def full(self):
        helper=old_tests.Downstream('test_full_original315_chain_is_readonly_input_no_scan_no_state_or_7200_change')
        helper.setUp();self.addCleanup(helper.doCleanups);case=helper.fixture_case()
        state,parent=helper.full_state(case);ctx,bases,refs,resolved,resolver=self.context_fixture(case)
        state['historical_research']=ctx['historical_research']
        # Install a real old-R proposal and terminal original native jobs.
        with patch.object(S,'process_alive',return_value=False):
            proposal=R.select_next(F.result_rows(case.root,F.LEGACY_71_RUN,legacy_proof=case.proof,supply=S),self.old,
                seen_native_pair_keys=(),supply=S,history=H,actual_parent_plan_id=parent,basis=bases[L.PAIRS[0]],
                l0_run_id=F.LEGACY_71_RUN,source_kind='PRODUCTION_HISTORY')
        parent=proposal['proposal_sha256'];folder=case.root/'freeze/l0/plans';folder.mkdir(parents=True)
        (folder/(parent+'.json')).write_bytes(L._raw(proposal)+b'\n')
        for index,item in enumerate(proposal['proposal']['candidates']):
            source=S.render(item['frozen_row'],item['param_id']).encode()
            S.exclusive(case.root/('strategies/qfthin_'+item['param_id'].lower()+'.py'),source)
            state['supply']['jobs'].append({'item':str(10000+index),'param_id':item['param_id'],
                'candidate_hash':S.digest(['SYNTHETIC_TERMINAL',item['native_mechanism_pair_key']]),'strategy_sha256':S.digest(source),
                'status':'FAILED','continuing_plan_id':parent,'mechanism_semantic_sha256':item['native_mechanism_semantic_sha256']})
        state['l0_refinement'].update(active_proposal=parent,last_closed_plan=parent)
        return case,state,parent,bases,refs,resolver

    def call(self,case,state,parent,bases,refs,resolver,seen=None):
        if seen is None:seen=C._seen(case.root,state['supply']['jobs'])
        with patch.object(I,'resolve',side_effect=resolver),patch.object(C,'_basis',return_value=({}, {},bases[L.PAIRS[0]])),\
             patch.object(S,'process_alive',return_value=False):
            return P.propose(case.root,state,self.policy,actual_parent_plan_id=parent,seen_native_pair_keys=seen,
                supply=S,history=H,basis_by_pair=bases,pair_context_refs=refs)

    def test_completed315_read_only_prior_terminal_forward_switch_without_new_scan(self):
        case,state,parent,bases,refs,resolver=self.full();before=deepcopy(state)
        hashes={p.name:S.file_hash(p) for p in case.folder.iterdir()}
        with patch.object(F,'run_files',side_effect=AssertionError('NO_RESCAN')),\
             patch.object(L,'scan_blocks',side_effect=AssertionError('NO_SCAN')),\
             patch.object(L,'_block',side_effect=AssertionError('NO_RECALC')):
            result=self.call(case,state,parent,bases,refs,resolver)
        self.assertEqual(result['proposal']['candidate_count'],15)
        self.assertEqual(result['proposal']['source_binding']['summary_sha256'],case.proof['summary_sha256'])
        self.assertEqual(before,state);self.assertEqual(hashes,{p.name:S.file_hash(p) for p in case.folder.iterdir()})
        self.assertFalse(any(p.name==result['proposal_sha256']+'.json' for p in (case.root/'freeze/l0/plans').iterdir()))

    def test_pending_unknown_parent_or_incomplete_old_science_reject_no_rescan(self):
        case,state,parent,bases,refs,resolver=self.full()
        for mutate in ('not_closed','pending','running','unknown_exit','missing_block','seen_missing','raw_archived_control'):
            s=deepcopy(state)
            if mutate=='not_closed':s['l0_refinement'].pop('last_closed_plan')
            elif mutate=='pending':s['supply']['pending_batch']={'UNKNOWN':True}
            elif mutate=='running':s['supply']['jobs'][-1]['status']='RUNNING'
            elif mutate=='unknown_exit':s['l0_refinement'].pop('execution_sha256')
            elif mutate=='raw_archived_control':s['supply']['closed_jobs_v1']={'archived_count':15}
            block=None
            if mutate=='missing_block':
                block=case.folder/'block-00314.result.json';raw=block.read_bytes();block.unlink()
            try:
                with self.assertRaises((ValueError,FileNotFoundError)),patch.object(F,'run_files',side_effect=AssertionError('NO_RESCAN')):
                    self.call(case,s,parent,bases,refs,resolver,seen=set() if mutate=='seen_missing' else None)
            finally:
                if block is not None:block.write_bytes(raw)


class CurrentPairRefusal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old_tests.fixture.Legacy.setUpClass()
        cls.addClassCleanup(old_tests.fixture.Legacy.tearDownClass)
    def test_current_pair_source_refuses_old71_without_scan_or_rebind(self):
        case=old_tests.fixture.Legacy("test_storage_source_changed_old_completed_10000_is_read_only_reused")
        case.use_fixed_scope=False
        case.setUp();self.addCleanup(case.doCleanups)
        current=CURRENT_MODULES
        for name in current['F'].PINS:
            shutil.copyfile(ROOT/'core/producer'/name,case.root/'producer'/name)
        state={'continuing_research':{'plan_id':'6'*64,'state':'EXHAUSTED'},'supply':{'jobs':[]},
            'l0_refinement':dict(case.proof,state='NATIVE_PLAN_ACTIVE',active_proposal='6'*64,last_closed_plan='6'*64)}
        before=deepcopy(state);originals={p.name:p.read_bytes()for p in case.folder.iterdir()}
        prior=case.header['selector'];policy=current['P'].freeze_policy(prior,current['V'].freeze_policy(prior))
        with patch.object(current['L'],'_block',side_effect=AssertionError('old science recalculated')):
            with self.assertRaisesRegex(ValueError,'l0_legacy_native_mapping_changed'):
                current['P'].propose(case.root,state,policy,actual_parent_plan_id='6'*64,
                    seen_native_pair_keys=set(),supply=current['S'],history=current['H'],basis_by_pair={},pair_context_refs={})
        self.assertEqual(state,before)
        self.assertEqual(originals,{p.name:p.read_bytes()for p in case.folder.iterdir()})


if __name__=='__main__':unittest.main(verbosity=2)
