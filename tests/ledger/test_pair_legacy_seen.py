"""Independent legacy-alias negatives; synthetic private inputs/engine only."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'),str(ROOT/'producer'),str(ROOT)]
import test_r41_pair_context_runtime as T
S,H,C=T.S,T.H,T.C

class LegacyPairSeen(unittest.TestCase):
    def setUp(self):
        self.case=T.RuntimePairContext('test_legacy_btc_binding_has_original_hash_fields_and_no_context')
        self.case.setUp();self.addCleanup(self.case.doCleanups)
        self.root=self.case.root
    def spec(self,pair=None,param='KnownLegacyAlias'):
        spec=self.case.spec(pair or H.PAIRS[1],param=param)
        spec['row']['ema_fast']+=1
        raw=S.render(spec['row'],param).encode();spec['source_sha256']=S.digest(raw)
        spec['mechanism_semantic_sha256']=H.mechanism_semantic_hash(raw.decode())
        return spec,raw
    def old(self,spec,raw,*,ledger=False):
        row={'item':'9999','param_id':spec['reuse_param_id'],'stage':'IS','timerange':H.IS_RANGE,
             'research_status':'COMPLETE','input_binding':{'strategy_sha256':S.digest(raw)}}
        path=self.root/'items/9999/result.json'
        if ledger:
            row.update(classification='RESEARCH_ITEM',package_id='synthetic-old-BTC')
            S.append_once(self.root/'records/qfthin_research.jsonl',row,'package_id',row['package_id'])
        else:S.atomic(path,row)
        (self.root/('strategies/qfthin_'+spec['reuse_param_id'].lower()+'.py')).write_bytes(raw)
        return row
    def key(self,pair,spec):return H.candidate_identity_key(pair,spec['mechanism_semantic_sha256'])
    def test_existing_BTC_item_is_not_erased_by_new_ETH_same_alias(self):
        spec,raw=self.spec();row=self.old(spec,raw)
        btc=self.key(H.PAIRS[0],spec);eth=self.key(H.PAIRS[1],spec)
        self.assertIn(btc,C._seen(self.root,S.jobs(self.root)))
        before=(self.root/'items/9999/result.json').read_bytes()
        self.case.replenish([spec]);seen=C._seen(self.root,S.jobs(self.root))
        self.assertIn(btc,seen);self.assertIn(eth,seen)
        self.assertEqual(before,(self.root/'items/9999/result.json').read_bytes())
    def test_quarantined_item_BTC_ledger_and_new_ETH_both_remain_seen(self):
        spec,raw=self.spec();self.old(spec,raw,ledger=True)
        self.case.replenish([spec]);before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        seen=C._seen(self.root,S.jobs(self.root))
        self.assertIn(self.key(H.PAIRS[0],spec),seen);self.assertIn(self.key(H.PAIRS[1],spec),seen)
        self.assertEqual(before,(self.root/'records/qfthin_research.jsonl').read_bytes())
    def test_actual_new_ETH_result_and_ledger_do_not_invent_BTC(self):
        spec,raw=self.spec();job=self.case.replenish([spec])[0]
        _,_,result=self.case.run_job(job)
        row={'classification':'RESEARCH_ITEM','package_id':'synthetic-new-ETH','item':job['item'],
             'param_id':job['param_id'],'stage':'IS','timerange':H.IS_RANGE,
             **{k:job[k] for k in ('pair','pair_context_id','pair_context_manifest_sha256')}}
        S.append_once(self.root/'records/qfthin_research.jsonl',row,'package_id',row['package_id'])
        seen=C._seen(self.root,[job]);self.assertEqual(seen,{self.key(H.PAIRS[1],spec)})
    def test_actual_ETH_and_BNB_same_alias_results_remain_distinct(self):
        specs=[self.spec(pair)[0] for pair in H.PAIRS[1:]];jobs=self.case.replenish(specs)
        for job in jobs:self.case.run_job(job)
        seen=C._seen(self.root,jobs)
        self.assertEqual(seen,{self.key(p,specs[0]) for p in H.PAIRS[1:]})
        self.assertNotIn(self.key(H.PAIRS[0],specs[0]),seen)
    def test_known_new_item_missing_ref_is_unresolved_not_BTC(self):
        spec,raw=self.spec();job=self.case.replenish([spec])[0]
        path=self.root/'items'/job['item']/'result.json'
        S.atomic(path,{'item':job['item'],'param_id':job['param_id'],'stage':'IS','timerange':H.IS_RANGE})
        before=path.read_bytes()
        with self.assertRaisesRegex(ValueError,'reference_missing'):C._seen(self.root,[job])
        self.assertEqual(path.read_bytes(),before)
    def test_unknown_pair_bad_ref_and_identity_conflict_are_preserved_not_guessed(self):
        spec,raw=self.spec();job=self.case.replenish([spec])[0];base=self.old(spec,raw)
        path=self.root/'items/9999/result.json'
        for mutation in ('unknown_pair','bad_ref','conflict','unknown_item','unknown_history_pair'):
            row=deepcopy(base)
            if mutation=='unknown_pair':row['pair']=H.PAIRS[1]
            elif mutation=='bad_ref':row.update(pair=H.PAIRS[1],pair_context_id='',pair_context_manifest_sha256='0'*64)
            elif mutation=='conflict':
                row.update({k:job[k] for k in ('pair','pair_context_id','pair_context_manifest_sha256')})
                row['input_binding']['pair']=H.PAIRS[2]
            elif mutation=='unknown_item':row['item']='different-item'
            else:row['stage']='HISTORICAL_IS'  # No original H ref: do not guess a market.
            S.atomic(path,row);before=path.read_bytes()
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):C._seen(self.root,[job])
            self.assertEqual(path.read_bytes(),before)

    def mixed_jobs(self):
        eth,raw=self.spec();btc=deepcopy(eth)
        for key in ('pair','pair_context_id','pair_context_manifest_sha256'):btc.pop(key)
        return self.case.replenish([btc,eth]),eth,raw

    def test_current_BTC_job_cannot_mask_unknown_historical_same_alias(self):
        jobs,spec,raw=self.mixed_jobs();row=self.old(spec,raw)
        path=self.root/'items/9999/result.json';row['stage']='HISTORICAL_IS';S.atomic(path,row)
        before=path.read_bytes()
        with self.assertRaisesRegex(ValueError,'legacy_pair_unresolved'):C._seen(self.root,S.jobs(self.root))
        self.assertEqual(path.read_bytes(),before)

    def test_current_BTC_ETH_jobs_cannot_hide_retained_BNB_ledger_reference(self):
        jobs,spec,raw=self.mixed_jobs();bnb,_=self.spec(H.PAIRS[2])
        row={'classification':'RESEARCH_ITEM','package_id':'synthetic-retained-BNB','item':'9998',
             'param_id':spec['reuse_param_id'],'stage':'IS','timerange':H.IS_RANGE,
             'input_binding':{'strategy_sha256':S.digest(raw)},
             **{k:bnb[k] for k in ('pair','pair_context_id','pair_context_manifest_sha256')}}
        T.I.resolve(self.root,dict(row,stage='IS',timerange=H.IS_RANGE))
        S.append_once(self.root/'records/qfthin_research.jsonl',row,'package_id',row['package_id'])
        before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        self.assertIn(self.key(H.PAIRS[2],spec),C._seen(self.root,S.jobs(self.root)))
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)

if __name__=='__main__':unittest.main(verbosity=2)
