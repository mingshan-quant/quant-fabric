import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
NEW = load('new', HERE/'candidate/deepseek_harness_canary.py')
OLD = load('old', HERE.parent/'worker128-diagnostic/deepseek_harness_canary.py')
U = dict(inputTokens=1854, outputTokens=8192, totalTokens=10046, cacheReadTokens=0, reasoningTokens=8192)
def chunk(seq=1, **kw):
    return dict(type='assistant/chunk', seq=seq, data=dict(turn=1, step=1, chunk=dict(type='usage', usage={**U, **kw})))
def message(seq=2, **kw):
    return dict(type='assistant/message', seq=seq, sourceEventSeqs=[1],
                data=dict(turn=1, step=1, message=dict(id='m1', role='assistant', content=[]), usage={**U, **kw}))

class UsageTests(unittest.TestCase):
    def run_usage(self, events, parser=NEW):
        with tempfile.TemporaryDirectory(dir=HERE/'proofs') as directory:
            p=Path(directory)/'session.jsonl'
            p.write_text('\n'.join(json.dumps(x) for x in events)+'\n')
            return parser.usage_from_sessions(p.parent)

    def test_legacy_official_shape_reproduces_old_double_count(self):
        events=[chunk(), message()]
        old=self.run_usage(events, OLD);new=self.run_usage(events)
        self.assertEqual((old['usage_records'],old['completion_tokens']),(2,16384))
        self.assertEqual((new['usage_records'],new['completion_tokens']),(1,8192))
        self.assertEqual(new['usage_duplicate_copies_suppressed'],1)
        self.assertFalse(new['usage_attribution_errors'])

    def test_actual_official_compact_shape(self):
        p=next((HERE.parent/'model-completion-repair/proofs/baseline-I1hRWJ').rglob('*.jsonl'))
        events=[json.loads(line) for line in p.read_text().splitlines()]
        new=self.run_usage(events)
        self.assertEqual(new['usage_records'],1)
        self.assertEqual(new['completion_tokens'],8192)
        self.assertFalse(new['usage_attribution_errors'])

    def test_equal_tokens_distinct_message_not_deduped(self):
        second=message(4);second['sourceEventSeqs']=[3];second['data']['message']['id']='m2'
        value=self.run_usage([chunk(),message(),chunk(3),second])
        self.assertEqual(value['usage_records'],2)
        self.assertEqual(value['completion_tokens'],16384)

    def test_legacy_without_explicit_links_unique_coordinate(self):
        msg=message();msg.pop('sourceEventSeqs')
        self.assertEqual(self.run_usage([chunk(),msg])['usage_records'],1)

    def test_ambiguous_coordinate_fails(self):
        msg=message(3);msg.pop('sourceEventSeqs')
        self.assertTrue(self.run_usage([chunk(),chunk(2),msg])['usage_attribution_errors'])

    def test_usage_disagreement_fails(self):
        self.assertTrue(self.run_usage([chunk(),message(inputTokens=1855,totalTokens=10047)])['usage_attribution_errors'])

    def test_stream_copy_disagreement_fails(self):
        msg=message();msg['data']['stream']=[{'type':'chunk','chunk':{'type':'usage','usage':{**U,'totalTokens':1}}}]
        self.assertTrue(self.run_usage([msg])['usage_attribution_errors'])

    def test_replayed_identical_event_not_counted(self):
        self.assertEqual(self.run_usage([chunk(),message(),message()])['usage_records'],1)

    def test_conflicting_same_seq_fails(self):
        self.assertTrue(self.run_usage([message(),message(inputTokens=1855,totalTokens=10047)])['usage_attribution_errors'])

    def test_unsettled_chunk_still_accounts_charge(self):
        self.assertEqual(self.run_usage([chunk()])['completion_tokens'],8192)

    def test_prompt_embedded_usage_ignored(self):
        data=dict(type='user/message',seq=0,data={'usage':U})
        self.assertEqual(self.run_usage([data])['usage_records'],0)

    def test_cache_included_once_reasoning_not_added(self):
        values=NEW._usage_values(dict(inputTokens=1754,cacheReadTokens=100,outputTokens=8192,reasoningTokens=8192,totalTokens=10046))
        self.assertEqual(values['prompt_tokens'],1854)
        self.assertEqual(values['total_tokens'],10046)

    def test_invalid_counts_fail(self):
        for value in [True,-1,'8192',1.5,None]:
            with self.subTest(value=value):
                self.assertTrue(self.run_usage([message(outputTokens=value)])['usage_attribution_errors'])

    def test_same_session_copy_dedup_or_conflict(self):
        with tempfile.TemporaryDirectory(dir=HERE/'proofs') as directory:
            root=Path(directory);raw=json.dumps({'id':'s','version':0})+'\n'+json.dumps(message())+'\n'
            (root/'a.jsonl').write_text(raw);(root/'b.jsonl').write_text(raw)
            self.assertEqual(NEW.usage_from_sessions(root)['usage_records'],1)
            (root/'b.jsonl').write_text(raw+'\n')
            self.assertTrue(NEW.usage_from_sessions(root)['usage_attribution_errors'])

    def test_changed_baseline_not_claimed_as_incremental(self):
        with tempfile.TemporaryDirectory(dir=HERE/'proofs') as directory:
            root=Path(directory);p=root/'s.jsonl';p.write_text(json.dumps(chunk())+'\n')
            baseline=NEW.session_inventory(root)
            self.assertEqual(NEW.usage_from_sessions(root,baseline)['usage_records'],0)
            p.write_text(p.read_text()+json.dumps(message())+'\n')
            self.assertTrue(NEW.usage_from_sessions(root,baseline)['usage_attribution_errors'])

    def test_official_valid_proof_and_mutations(self):
        directory=Path(os.environ.get('QF_OFFICIAL_FIXTURE_PROOF',str(HERE/'proofs/candidate-XPrFTK')))
        proof=json.loads((directory/'valid/profile-proof.json').read_text())
        args=('a'*64,'fixture',proof['prompt_sha256'],proof['response_sha256'])
        self.assertTrue(NEW.profile_proof_valid(proof,*args))
        for key,value in [('finish_kind','max-tokens'),('wire_requests',2),('request_reasoning_effort','max'),
                          ('structured_output_valid',False),('completion_policy_sha256','0'*64),('completed',False)]:
            p=copy.deepcopy(proof);p[key]=value
            with self.subTest(key=key):self.assertFalse(NEW.profile_proof_valid(p,*args))

    def test_exact_extension_pin_addition_preserves_old_entries(self):
        p=HERE/'candidate/qf_research_profile_pins.json'
        before=json.loads((HERE.parent/'model-completion-repair/candidate/qf_research_profile_pins.json').read_bytes())
        after=json.loads(p.read_bytes())
        self.assertEqual(after['packages'][:-1],before['packages'])
        self.assertEqual(after['packages'][-1]['name'],'@deepseek-ai/dsh-deepseek-llm-api-extensions')
        self.assertEqual(after['packages'][-1]['files']['lib/index.js'],'3a8bafed2f2a0d024dbcf6c66552230448a8d62add71cb523fb81e96a4e9a875')

if __name__=='__main__':
    unittest.main(verbosity=2)
