import copy
import importlib.util
import json
from pathlib import Path
import unittest

B=Path(__file__).resolve().parent
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
NEW=load('candidate130',B/'candidate/deepseek_harness_canary.py')
OLD=load('frozen129',B.parent/'model-completion-repair/candidate/deepseek_harness_canary.py')
U={'inputTokens':1966,'outputTokens':8192,'totalTokens':10158,'cacheReadTokens':0,'reasoningTokens':8192}
def events(sources):
    return [{'seq':8201,'type':'assistant/chunk','data':{'turn':1,'step':1,'chunk':{'type':'usage','usage':U}}},
      {'seq':8203,'type':'assistant/message','sourceEventSeqs':sources,
       'data':{'turn':1,'step':1,'message':{'id':'fixture','role':'assistant','content':[]},'usage':U}}]

class ProvenanceTests(unittest.TestCase):
    def test_actual_shape_numbers_and_released_codec_family(self):
        root=B/'proofs/released-v0-family'
        old=OLD.usage_from_sessions(root);new=NEW.usage_from_sessions(root)
        self.assertEqual(old['usage_attribution_errors'][0]['error'],'invalid_usage_provenance')
        self.assertEqual(old['usage_attribution_errors'][0]['seq'],8203)
        self.assertEqual(new['usage_attribution_errors'],[])
        self.assertEqual(new['usage_records'],1)
        self.assertEqual(new['completion_tokens'],8192)
        self.assertEqual(new['reasoning_tokens'],8192)
        self.assertEqual(new['total_tokens'],10158)
        self.assertEqual(new['usage_record_refs'][0]['type'],'assistant/message')

    def test_mixed_ranges_and_integers_and_plain_unordered(self):
        for source in ([[0,8200],8201,8202],[8201],[[8201,8201]],[8202,8201]):
            rec,n,errors=NEW._session_usage_records(events(source))
            self.assertEqual(errors,[]);self.assertEqual(len(rec),1);self.assertEqual(n,1)

    def test_future_overlap_duplicate_reverse_bool_and_malformed_fail(self):
        cases=[[[0,8203]],[[8202,8201]],[[0,8201],8201],[[8000,8202],[1,2]],
               [8201,8201],[True],[[0,True]],[[0,'8201']],{},[[-1,8201]],[[0,8201,8202]]]
        for source in cases:
            with self.subTest(source=source):
                self.assertTrue(NEW._session_usage_records(events(source))[2])

    def test_large_range_does_not_allocate_or_escape_future_limit(self):
        self.assertEqual(NEW._usage_provenance_links([[0,9007199254740990]],9007199254740991,{8201:{}}),[8201])
        with self.assertRaises(ValueError):NEW._usage_provenance_links([[0,9007199254740991]],9007199254740991,{})

    def test_range_does_not_hide_different_attempt(self):
        e=events([[0,8202]]);e[1]['data']['step']=2
        self.assertTrue(NEW._session_usage_records(e)[2])

    def test_range_does_not_hide_usage_conflict(self):
        e=events([[0,8202]]);e[1]['data']['usage']={**U,'inputTokens':1967,'totalTokens':10159}
        self.assertTrue(NEW._session_usage_records(e)[2])

    def test_range_duplicate_event_replay_counts_once(self):
        e=events([[0,8202]]);rec,n,err=NEW._session_usage_records(e+[copy.deepcopy(e[1])])
        self.assertEqual(err,[]);self.assertEqual(len(rec),1)

    def test_explicit_zero_total_is_not_absent(self):
        with self.assertRaises(ValueError):NEW._usage_values({**U,'totalTokens':0})
        value=dict(U);value.pop('totalTokens');self.assertEqual(NEW._usage_values(value)['total_tokens'],10158)

    def test_nonzero_reasoning_cannot_become130_success(self):
        p=json.loads((B/'proofs/last-candidate.json').read_bytes())
        proof=json.loads((Path(p['directory'])/'valid/profile-proof.json').read_bytes())
        args=('a'*64,'fixture',proof['prompt_sha256'],proof['response_sha256'])
        self.assertTrue(NEW.profile_proof_valid(proof,*args))
        for field,value in [('reasoningTokens',1),('reasoningTokens',True)]:
            q=copy.deepcopy(proof);q['usage'][field]=value;self.assertFalse(NEW.profile_proof_valid(q,*args))
        for key,value in [('wire_effort_fields',0),('adapter_reasoning_effort','none')]:
            q=copy.deepcopy(proof);q[key]=value;self.assertFalse(NEW.profile_proof_valid(q,*args))

if __name__=='__main__':unittest.main(verbosity=2)
