"""Isolated production-byte replay. No SSH, paid calls, or economic admission."""
import base64
import ast
import copy
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE/'candidate'))
import research_development_supply_contract as C
import research_development_supply as S
import research_development_material_reopen as M
import research_material_projection as P
import research_development_governance as G

INITIAL = json.loads((HERE/'successor-initial.json').read_bytes())
SUPPORT = json.loads((HERE/'successor-support.json').read_bytes())
MATERIAL = json.loads((HERE/'material-source.json').read_bytes())
RUNTIME = json.loads((HERE/'runtime-fixture.json').read_bytes())
OLD = json.loads((HERE.parent/'abstention-authority-correction/actual-authority-fixture.json').read_bytes())
POLICY_PATH = '11_packages/research_supply/economic-loop-c01-governed-successor-01/policy.json'


class SuccessorTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        for rel, item in {**OLD['files'], **MATERIAL['files']}.items():
            raw = base64.b64decode(item['base64'])
            self.assertEqual(C.sha(raw), item['sha256'])
            self.write(rel, raw)
        for records in (INITIAL['files'], SUPPORT, RUNTIME['files']):
            for rel, item in records.items():
                raw = item['text'].encode()
                self.assertEqual(C.sha(raw), item['sha256'])
                self.write(rel, raw)
        review_root = HERE/'independent-r55-review/fixtures/hub'
        for p in (review_root/'03_evidence/inbox').glob('*.json'):
            self.write(str(p.relative_to(review_root)),p.read_bytes())
        self.registry = copy.deepcopy(RUNTIME['registry'])
        self.registry['development_supply']['enabled'] = True
        self.put(str(S.REGISTRY), self.registry)
        self.policy = S.load(self.root/POLICY_PATH)
        old_sop=(HERE.parent/'SOP-2.14.6.received.md').read_bytes()
        self.assertEqual(C.sha(old_sop),self.policy['sop_source']['sha256'])
        self.write(self.policy['sop_source']['path'],old_sop)
        self.directory = S.round_root(self.root, self.policy)/'001'
        self.request = S.load(self.directory/'request.json')
        self.original = (self.directory/'request.json').read_bytes()
        self.db = self.root/'14_ledgers/v8_canonical_core.sqlite3'
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE outbox(payload_json TEXT,commit_seq INTEGER,ledger_path TEXT,ordinal INTEGER)')
            for i, row in enumerate(INITIAL['successor_rows']):
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (
                    json.dumps(row['payload']), row['seq'],
                    str(self.root/'14_ledgers'/Path(row['ledger']).name), i))
        runtime = types.ModuleType('research_program_controller')
        runtime.program_runtime = lambda *a, **kw: (copy.deepcopy(RUNTIME['selection']), {})
        runtime.digest = C.digest
        self.patch(sys.modules, 'research_program_controller', runtime, mapping=True)
        # Economic-program behavior is separately checked by the R55 reviewer.
        # This test exercises its captured terminal result, not a new economic verdict.
        self.patch(S, 'observed_execution_keys', lambda *a, **kw: set())

    def patch(self, obj, key, value, mapping=False):
        p = patch.dict(obj, {key: value}) if mapping else patch.object(obj, key, value)
        p.start()
        self.addCleanup(p.stop)

    def write(self, name, raw):
        p = self.root/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return {'path': name, 'sha256': C.sha(raw)}

    def put(self, name, value):
        return self.write(name, C.encoded(value))

    def ref(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': C.sha(path.read_bytes())}

    def settle(self):
        self.assertIsNone(S.observer_candidate(self.root))
        d = S.load(self.directory/'decision.json')
        self.assertEqual(d['status'], 'HONEST_ABSTAIN')
        self.assertEqual(d['source_reference']['commit_seq'], 4655)
        self.assertEqual(d['source_reference']['usage']['model_requests']
                         if 'model_requests' in d['source_reference']['usage'] else
                         d['source_reference']['usage']['usage_records'], 1)
        self.assertEqual((self.directory/'request.json').read_bytes(), self.original)
        return d

    def material(self, initial=False):
        d = self.settle() if not initial else None
        origin = MATERIAL['descriptor']
        spec = M.json_reference(self.root, origin['specification_reference'])
        spec['authority_reference'] = copy.deepcopy(self.policy['mission_source'])
        projection = P.build_material_projection(
            *(M.read_reference(self.root, origin['source_inputs'][k]) for k in ('bundle','manifest','task')), spec)
        descriptor = {'schema_version': M.INITIAL_SCHEMA if initial else M.METADATA_SCHEMA,
            'policy_reference': self.ref(self.root/POLICY_PATH),
            'policy_sha256': C.digest(self.policy),
            'authority_reference': self.policy['mission_source'],
            'expires_at': self.policy['expires_at'],
            'source_inputs': origin['source_inputs'],
            'specification_reference': self.put('fixture/specification.json', spec),
            'projection_reference': self.put('fixture/projection.json', projection),
            'material_fingerprint': P.material_fingerprint(projection)}
        if initial:
            descriptor['material_role'] = 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'
        else:
            descriptor.update(max_new_requests=1, source_sequence=1, target_sequence=2,
                prior_request=self.ref(self.directory/'request.json'),
                prior_decision=self.ref(self.directory/'decision.json'),
                prior_evidence_sha256=d['source_reference']['sha256'],
                addressed_limitation_sha256=M.limitation_digest(d['reopen_if'][0]),
                relevance_basis='NEW_MODEL_VISIBLE_PER_BAR_OHLCV', request_contract=M.REQUEST_CONTRACT,
                previous_material_fingerprint=C.digest({'schema_version':'legacy_model_visible_observations_v1',
                    'observations':self.request['task']['params']['input_artifact']['observations']}))
        ref = self.put('fixture/material-descriptor.json', descriptor)
        self.registry['development_supply']['initial_material' if initial else 'material_reopen'] = ref
        self.put(str(S.REGISTRY), self.registry)
        return descriptor, ref, projection

    def test_floor_never_excludes_own_authenticated_result(self):
        histories = [S.canonical_request(self.root, self.request['task']['task_id'], n)
                     for n in (0, 4660, 999999)]
        self.assertEqual(histories[0], histories[1])
        self.assertEqual(histories[0], histories[2])
        self.assertEqual(S.received_proposal(self.root,self.request,histories[2])['status'],'RECEIVED')
        self.assertEqual(S.canonical_request(self.root,'unrelated-task',0),{'tasks':[],'evidence_index':[]})

    def test_query_prefilter_is_not_substring_ownership(self):
        task_id=self.request['task']['task_id']
        before=S.canonical_request(self.root,task_id,0)
        decoy={'task_id':'unrelated-task','params':{'prior_task':task_id}}
        with closing(sqlite3.connect(self.db)) as db,db:
            for name in ('tasks','evidence_index'):
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)',(json.dumps(decoy),9999,
                    str(self.root/'14_ledgers'/(name+'.jsonl')),0))
        self.assertEqual(before,S.canonical_request(self.root,task_id,999999))

    def test_terminal_consumed_once_no_charge_or_dispatch_replay(self):
        self.settle()
        before = (self.directory/'decision.json').read_bytes()
        for _ in range(3): self.assertIsNone(S.observer_candidate(self.root))
        self.assertEqual(before,(self.directory/'decision.json').read_bytes())
        self.assertFalse((self.directory.parent/'002').exists())
        self.assertEqual(S.load(self.root/S.STATE)['status'],'WAIT_MATERIAL_INPUT_OR_GOVERNANCE')

    def test_paused_result_read_not_new_execution_authority(self):
        self.registry['development_supply']['enabled'] = False
        self.put(str(S.REGISTRY),self.registry)
        S.validate_request(self.request['task'],self.root,for_admission=False)
        with self.assertRaises(ValueError): S.validate_request(self.request['task'],self.root)

    def test_wrong_nonce_and_claim_fail_closed(self):
        history=S.canonical_request(self.root,self.request['task']['task_id'],999999)
        history['tasks'][-1]['params']['challenge_nonce']='foreign'
        with self.assertRaises(ValueError): S.received_proposal(self.root,self.request,history)
        history=S.canonical_request(self.root,self.request['task']['task_id'],999999)
        history['evidence_index'][0]['producer_attestation']['lineage']['claim_id']='foreign'
        with self.assertRaises(ValueError): S.received_proposal(self.root,self.request,history)

    def test_real_material_full_request_preflight_and_replay(self):
        self.material()
        candidate=S.observer_candidate(self.root)
        self.assertIsNotNone(candidate)
        request=S.load(self.directory.parent/'002/request.json')
        S.validate_request(candidate['planned_task'],self.root)
        proof=P.request_transport_proof(candidate['planned_task'])
        visible=candidate['planned_task']['params']['input_artifact']['observations'][-1]['projection']
        self.assertEqual(len(visible['ohlcv']['rows']),241)
        self.assertLess(proof['prompt_utf8_bytes'],P.MAX_PROMPT_UTF8)
        self.assertEqual(S.observer_candidate(self.root)['planned_task'],candidate['planned_task'])
        self.assertEqual(request,S.load(self.directory.parent/'002/request.json'))
        self.assertFalse((self.directory.parent/'003').exists())

    def test_material_mutation_source_and_authority_fail_closed(self):
        descriptor,ref,_=self.material()
        for field,value in [('authority_reference',self.policy['sop_source']),
                            ('material_fingerprint','f'*64),
                            ('policy_sha256','0'*64)]:
            bad=copy.deepcopy(descriptor);bad[field]=value
            badref=self.put('fixture/bad-'+field+'.json',bad)
            with self.assertRaises(ValueError): M.resolve(self.root,self.policy,badref)
        target=self.root/descriptor['projection_reference']['path']
        target.write_bytes(target.read_bytes()+b' ')
        with self.assertRaises(ValueError): M.resolve(self.root,self.policy,ref)
        self.assertFalse((self.directory.parent/'002').exists())

    def test_transport_overflow_fails_before_reservation(self):
        self.material()
        original=S.compact_context
        def oversized(*a,**kw):
            context=original(*a,**kw);context['necessary_feedback']='x'*30000
            return context
        self.patch(S,'compact_context',oversized)
        with self.assertRaises(ValueError): S.observer_candidate(self.root)
        self.assertFalse((self.directory.parent/'002').exists())

    def test_corrected_lessons_reach_worker_without_rewriting_history(self):
        descriptor,ref,_=self.material()
        correction=json.loads((HERE/'feedback-correction-r2.json').read_bytes())
        review_root=HERE/'independent-r55-review/fixtures/hub'
        capture=json.loads((review_root.parent/'hub-capture.json').read_bytes())
        with closing(sqlite3.connect(self.db)) as db,db:
            for ledger,rows in [('tasks',capture['tasks']),('evidence_index',capture['evidence_index'])]:
                for i,row in enumerate(rows):
                    db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps(row),row['_v8_commit_seq'],
                        str(self.root/'14_ledgers'/(ledger+'.jsonl')),i))
        for source in correction['source_references']:
            raw=(review_root/source['path']).read_bytes()
            self.assertEqual(C.sha(raw),source['sha256'])
            self.write(source['path'],raw)
        descriptor['feedback_correction_reference']=self.put('fixture/lesson-correction.json',correction)
        self.put(ref['path'],descriptor)
        self.registry['development_supply']['material_reopen']=self.ref(self.root/ref['path'])
        self.put(str(S.REGISTRY),self.registry)
        original=(self.root/self.policy['template']['path']).read_bytes()
        candidate=S.observer_candidate(self.root)
        S.validate_request(candidate['planned_task'],self.root)
        text=json.dumps(candidate['planned_task']['params']['input_artifact']['observations'])
        self.assertIn('-848.99891419',text)
        self.assertNotIn('-849.7347',text)
        visible=candidate['planned_task']['params']['input_artifact']['observations'][-1]['projection']
        grid=visible['transport_view']['timestamp_ms']
        reconstructed=[[grid['start_ms']+i*grid['cadence_ms']]+row for i,row in enumerate(visible['ohlcv']['rows'])]
        source=S.load(self.root/descriptor['projection_reference']['path'])
        self.assertEqual(reconstructed,source['ohlcv']['rows'])
        self.assertEqual(original,(self.root/self.policy['template']['path']).read_bytes())
        P.request_transport_proof(candidate['planned_task'])
        source=correction['source_references'][0]
        self.write(source['path'],b'changed')
        with self.assertRaises(ValueError):S.validate_request(candidate['planned_task'],self.root)

    def test_review_context_replacement_fails_closed(self):
        program=RUNTIME['program'];selection=RUNTIME['selection']
        S.compact_context(program,selection,{},[],self.root)
        ref=selection['review_disposition'];v=S.load(self.root/ref['path'])
        v['covered_trials'][0]['trial_id']='different'
        self.put(ref['path'],v)
        with self.assertRaises(ValueError):S.compact_context(program,selection,{},[],self.root)

    def test_initial_material_has_no_paid_abstention_precondition(self):
        _,ref,projection=self.material(initial=True)
        proof=M.initial_material(self.root,self.policy,ref)
        context=copy.deepcopy(RUNTIME['context'])
        context.update(material_initial=proof['context'],material_projection=projection)
        M.verify_initial_context(self.root,self.policy,context)
        task=C.model_request(self.policy,1,context,
             M.json_reference(self.root,self.policy['template'])['model_observations'])
        self.assertEqual(len(task['params']['input_artifact']['observations'][-1]['projection']['ohlcv']['rows']),241)
        P.request_transport_proof(task)

    def test_legacy_request_reconstruction_unchanged(self):
        template=M.json_reference(self.root,self.policy['template'])
        self.assertEqual(C.model_request(self.policy,1,self.request['context'],template['model_observations']),
                         self.request['task'])

    def test_worker132_prompt_and_input_validator_parity(self):
        self.material()
        task=S.observer_candidate(self.root)['planned_task']
        proof=P.request_transport_proof(task)
        source=(HERE/'source/deepseek_harness_canary.py').read_text()
        tree=ast.parse(source)
        func=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='real_research')
        expr=next(n.value for n in func.body if isinstance(n,ast.Assign)
                  and any(isinstance(t,ast.Name) and t.id=='prompt' for t in n.targets))
        params=task['params']
        actual=eval(compile(ast.Expression(expr),'worker132_prompt','eval'),
                    {'json':json,'request':params,'request_sha':proof['input_sha256'],
                     'artifact':params['input_artifact'],'observations':params['input_artifact']['observations'],
                     'nonce':params['challenge_nonce'],'research_request':params['research_request'].strip()})
        self.assertEqual(C.sha(actual.encode()),proof['prompt_sha256'])
        validator=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='real_research_input_errors')
        import re
        ns={'re':re,'json':json}
        exec(compile(ast.Module(body=[validator],type_ignores=[]),'worker132_input','exec'),ns)
        self.assertEqual(ns['real_research_input_errors'](params),[])

    def test_window_future_and_duplicate_rows_fail_before_call(self):
        descriptor,_,_=self.material()
        spec=M.json_reference(self.root,descriptor['specification_reference'])
        spec['selector']['end_exclusive_ms']+=3600000
        with self.assertRaises(ValueError):
            P.build_material_projection(*(M.read_reference(self.root,descriptor['source_inputs'][k])
                                          for k in ('bundle','manifest','task')),spec)
        projection=M.json_reference(self.root,descriptor['projection_reference'])
        projection['ohlcv']['rows'][1]=projection['ohlcv']['rows'][0]
        bad=copy.deepcopy(descriptor)
        bad['projection_reference']=self.put('fixture/duplicate-projection.json',projection)
        ref=self.put('fixture/duplicate-descriptor.json',bad)
        with self.assertRaises(ValueError): M.resolve(self.root,self.policy,ref)

    def test_generic_parent_verdict_keeps_all_resource_constraints(self):
        ref=self.registry['development_governance']
        envelope=G.read(self.root,{k:ref[k] for k in ('path','sha256')})
        native=G.read(self.root,envelope['governance_decision'])
        native['schema_version']='bounded_research_allocation_decision_v1'
        native['verdict']='ADOPT_BOUNDED_RESEARCH_ALLOCATION'
        envelope['governance_decision']=self.put('fixture/new-governance.json',native)
        G.parent_envelope(self.root,envelope)
        for field in ('max_model_calls','max_total_worker_seconds','max_economic_runs'):
            bad=copy.deepcopy(envelope)
            bad['parent_limits'][field]+=1
            with self.assertRaises(ValueError): G.parent_envelope(self.root,bad)
        bad=copy.deepcopy(envelope);bad['old_reserved_worker_seconds']-=1
        with self.assertRaises(ValueError): G.parent_envelope(self.root,bad)

    def test_expired_admission_cannot_be_reopened_by_reader_fix(self):
        self.policy['expires_at']='2026-09-21T16:10:00+00:00'
        with self.assertRaises(ValueError):
            C.decision(self.policy,[], 'BUDGET_COMPLETE',datetime.now(timezone.utc))


if __name__ == '__main__':
    unittest.main(verbosity=2)
