"""Independent offline successor/correction tests. All cases remain on disk."""
import ast
import base64
import copy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import traceback
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent
HUB = PRIOR / 'fixtures/hub'
sys.dont_write_bytecode = True
os.environ['QF_ROOT'] = str(HERE / 'unused-root')
sys.path[:0] = [str(HERE / 'frozen-candidate'), str(HUB / '10_scripts')]


def boundary(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system'}:
        raise PermissionError('offline review boundary')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        if str(path).startswith('/opt/quant-fabric'):
            raise PermissionError('no production root')
        mode, flags = args[1:3]
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
            path.relative_to(HERE)
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod'} and isinstance(args[0], (str, bytes, os.PathLike)):
        Path(os.fsdecode(args[0])).resolve().relative_to(HERE)
    if event in {'os.rename', 'os.link', 'os.symlink'}:
        for path in args[:2]:
            Path(os.fsdecode(path)).resolve().relative_to(HERE)


sys.addaudithook(boundary)
import research_development_supply_contract as C
import research_development_supply as S
import research_development_material_reopen as M
import research_material_projection as P
import research_development_governance as G
import research_program_controller as R


def load(path):
    return json.loads(path.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


INITIAL = load(HERE / 'provided/successor-initial.json')
SUPPORT = load(HERE / 'provided/successor-support.json')
MATERIAL = load(HERE / 'provided/material-source.json')
RUNTIME = load(HERE / 'provided/runtime-fixture.json')
OLD = load(HERE / 'provided/actual-authority-fixture.json')
CHILD = load(PRIOR / 'fixtures/hub-capture.json')
CHILD_RESULT = load(PRIOR / 'fixtures/hub-runtime.json')
CORRECTION_PATH = HERE / 'provided/feedback-correction-r2.json'
CORRECTION_SHA = '5b09f77e9f99f33810bf78792a25dd3f13b8186c815db98694e20e6250f8caf6'
CORRECTION = load(CORRECTION_PATH)
POLICY = '11_packages/research_supply/economic-loop-c01-governed-successor-01/policy.json'
RUN = HERE / 'successor-runs' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
RUN.mkdir(parents=True)


class IndependentSuccessorTests(unittest.TestCase):
    def setUp(self):
        self.root = RUN / self._testMethodName
        self.root.mkdir()
        for rel, item in {**OLD['files'], **MATERIAL['files']}.items():
            raw = base64.b64decode(item['base64'])
            self.assertEqual(sha(raw), item['sha256'])
            self.write(rel, raw)
        for records in (INITIAL['files'], SUPPORT, RUNTIME['files']):
            for rel, item in records.items():
                raw = item['text'].encode()
                self.assertEqual(sha(raw), item['sha256'])
                self.write(rel, raw)
        for sub in ('03_evidence', '11_packages', '14_ledgers'):
            shutil.copytree(HUB / sub, self.root / sub, dirs_exist_ok=True)
        self.registry = copy.deepcopy(RUNTIME['registry'])
        self.registry['development_supply']['enabled'] = True
        # Exact active-program replay, not a claim to have all historical
        # programs' outcomes available in this bounded fixture database.
        self.registry['programs'] = [r for r in self.registry['programs'] if r.get('enabled')]
        self.put(str(S.REGISTRY), self.registry)
        self.policy = load(self.root / POLICY)
        sop = (HERE / 'provided/SOP-2.14.6.received.md').read_bytes()
        self.assertEqual(sha(sop), self.policy['sop_source']['sha256'])
        self.write(self.policy['sop_source']['path'], sop)
        self.directory = S.round_root(self.root, self.policy) / '001'
        self.request = load(self.directory / 'request.json')
        self.original = (self.directory / 'request.json').read_bytes()
        self.db = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE outbox(payload_json TEXT,commit_seq INTEGER,ledger_path TEXT,ordinal INTEGER)')
            db.execute('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,created_at TEXT)')
            for i, row in enumerate(INITIAL['successor_rows']):
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps(row['payload']), row['seq'],
                    str(self.root / '14_ledgers' / Path(row['ledger']).name), i))
                db.execute('INSERT OR IGNORE INTO commits VALUES (?,?)', (row['seq'], row['payload'].get('timestamp')))
            for name, rows in (('tasks', CHILD['tasks']), ('evidence_index', CHILD['evidence_index']), ('results', CHILD_RESULT['results'])):
                for row in rows:
                    payload = copy.deepcopy(row)
                    seq = payload.pop('_v8_commit_seq')
                    ordinal = payload.pop('_review_ordinal', 0)
                    db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps(payload), seq,
                        str(self.root / '14_ledgers' / (name + '.jsonl')), ordinal))
                    db.execute('INSERT OR IGNORE INTO commits VALUES (?,?)', (seq, CHILD_RESULT['commit_times'][str(seq)]))
        self.baseline_request_hash = sha(self.original)
        self.baseline_db_hash = sha(self.db.read_bytes())
        self.template_before = (self.root / self.policy['template']['path']).read_bytes()
        self.disposition_path = self.root / RUNTIME['selection']['review_disposition']['path']
        self.disposition_before = self.disposition_path.read_bytes()

    def tearDown(self):
        self.assertEqual(self.original, (self.directory / 'request.json').read_bytes())
        self.assertEqual(self.template_before, (self.root / self.policy['template']['path']).read_bytes())
        self.assertEqual(self.disposition_before, self.disposition_path.read_bytes())
        self.put('review-case-outcome.json', {'baseline_request_sha256': self.baseline_request_hash,
            'current_request_sha256': sha((self.directory / 'request.json').read_bytes()),
            'template_preserved': True, 'original_disposition_preserved': True,
            'canonical_db_unchanged_by_target': sha(self.db.read_bytes()) == self.baseline_db_hash})

    def write(self, name, raw):
        path = self.root / name
        path.resolve().relative_to(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return {'path': name, 'sha256': sha(raw)}

    def put(self, name, value):
        return self.write(name, C.encoded(value))

    def ref(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': sha(path.read_bytes())}

    def settle(self):
        selection, refs = R.program_runtime(RUNTIME['program'], self.root)
        self.assertEqual(selection, RUNTIME['selection'])
        self.assertEqual(refs, {})
        self.assertIsNone(S.observer_candidate(self.root))
        decision = load(self.directory / 'decision.json')
        self.assertEqual(decision['status'], 'HONEST_ABSTAIN')
        self.assertEqual(decision['source_reference']['commit_seq'], 4655)
        return decision

    def material(self, *, initial=False, correction=False):
        decision = None if initial else self.settle()
        origin = MATERIAL['descriptor']
        spec = M.json_reference(self.root, origin['specification_reference'])
        spec['authority_reference'] = copy.deepcopy(self.policy['mission_source'])
        projection = P.build_material_projection(*(M.read_reference(self.root, origin['source_inputs'][k])
            for k in ('bundle', 'manifest', 'task')), spec)
        descriptor = {'schema_version': M.INITIAL_SCHEMA if initial else M.METADATA_SCHEMA,
            'policy_reference': self.ref(self.root / POLICY), 'policy_sha256': C.digest(self.policy),
            'authority_reference': self.policy['mission_source'], 'expires_at': self.policy['expires_at'],
            'source_inputs': origin['source_inputs'], 'specification_reference': self.put('fixture/spec.json', spec),
            'projection_reference': self.put('fixture/projection.json', projection),
            'material_fingerprint': P.material_fingerprint(projection)}
        if initial:
            descriptor['material_role'] = 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'
        else:
            descriptor.update(max_new_requests=1, source_sequence=1, target_sequence=2,
                prior_request=self.ref(self.directory / 'request.json'),
                prior_decision=self.ref(self.directory / 'decision.json'),
                prior_evidence_sha256=decision['source_reference']['sha256'],
                addressed_limitation_sha256=M.limitation_digest(decision['reopen_if'][0]),
                relevance_basis='NEW_MODEL_VISIBLE_PER_BAR_OHLCV', request_contract=M.REQUEST_CONTRACT,
                previous_material_fingerprint=C.digest({'schema_version': 'legacy_model_visible_observations_v1',
                    'observations': self.request['task']['params']['input_artifact']['observations']}))
        if correction:
            descriptor['feedback_correction_reference'] = self.write('fixture/correction.json',
                CORRECTION_PATH.read_bytes())
        ref = self.put('fixture/descriptor.json', descriptor)
        self.registry['development_supply']['initial_material' if initial else 'material_reopen'] = ref
        self.put(str(S.REGISTRY), self.registry)
        return descriptor, ref, projection

    def test_B01_exact_history_floor_and_no_cross_task(self):
        task = self.request['task']['task_id']
        histories = [S.canonical_request(self.root, task, n) for n in (0, 4660, 999999)]
        self.assertEqual(histories[0], histories[1]); self.assertEqual(histories[1], histories[2])
        self.assertEqual(S.received_proposal(self.root, self.request, histories[2])['status'], 'RECEIVED')
        self.assertEqual(S.canonical_request(self.root, 'foreign-task', 0), {'tasks': [], 'evidence_index': []})
        for invalid in ('../task', 'x', 'a' * 162):
            with self.assertRaises(ValueError): S.canonical_request(self.root, invalid, 0)

    def test_B02_nonce_claim_and_digest_fail_closed(self):
        for mutation in ('nonce', 'claim', 'hash'):
            history = S.canonical_request(self.root, self.request['task']['task_id'], 999999)
            if mutation == 'nonce': history['tasks'][-1]['params']['challenge_nonce'] = 'wrong'
            elif mutation == 'claim': history['evidence_index'][0]['producer_attestation']['lineage']['claim_id'] = 'wrong'
            else: history['evidence_index'][0]['content_sha256'] = '0' * 64
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                S.received_proposal(self.root, self.request, history)

    def test_B01b_query_prefilter_retains_exact_ownership(self):
        task_id = self.request['task']['task_id']
        before = S.canonical_request(self.root, task_id, 0)
        decoys = [
            {'task_id': 'unrelated-task', 'params': {'prior_task': task_id}},
            {'task_id': task_id + '-suffix'},
            {'task_id': 'prefix-' + task_id},
            {'params': {'task_id': task_id}, 'note': task_id},
        ]
        original_db = self.db.read_bytes()
        self.put('review-query-decoys.json', decoys)
        try:
            with sqlite3.connect(self.db) as db:
                for name in ('tasks', 'evidence_index'):
                    for ordinal, payload in enumerate(decoys):
                        db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps(payload),
                            9999, str(self.root / '14_ledgers' / (name + '.jsonl')), ordinal))
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps({'task_id': task_id}),
                    9999, str(self.root / '14_ledgers/results.jsonl'), 0))
            seeded_hash = sha(self.db.read_bytes())
            after = S.canonical_request(self.root, task_id, 999999)
            self.assertEqual(before, after)
            self.assertEqual(sha(self.db.read_bytes()), seeded_hash)
            self.assertEqual([r['_v8_commit_seq'] for r in after['tasks']], [4652, 4654, 4654, 4656])
            self.assertEqual([r['_v8_commit_seq'] for r in after['evidence_index']], [4655])
            self.assertEqual(S.received_proposal(self.root, self.request, after)['status'], 'RECEIVED')
            self.put('review-query-exact-result.json', after)
        finally:
            self.db.write_bytes(original_db)

    def test_B03_paused_reader_not_admission(self):
        self.registry['development_supply']['enabled'] = False
        self.put(str(S.REGISTRY), self.registry)
        S.validate_request(self.request['task'], self.root, for_admission=False)
        with self.assertRaises(ValueError): S.validate_request(self.request['task'], self.root)

    def test_B04_settlement_replay_keeps_reservation(self):
        self.settle(); before = (self.directory / 'decision.json').read_bytes()
        for _ in range(3): self.assertIsNone(S.observer_candidate(self.root))
        self.assertEqual(before, (self.directory / 'decision.json').read_bytes())
        self.assertFalse((self.directory.parent / '002').exists())
        self.assertEqual(load(self.root / S.STATE)['status'], 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE')

    def test_B05_full_reopen_correction_prompt_and_replay(self):
        _, _, projection = self.material(correction=True)
        candidate = S.observer_candidate(self.root)
        task = candidate['planned_task']; S.validate_request(task, self.root)
        observations = task['params']['input_artifact']['observations']
        self.assertEqual(observations[:-1], CORRECTION['corrected_observations'])
        self.assertEqual(len(observations[-1]['projection']['ohlcv']['rows']), 241)
        visible = observations[-1]['projection']
        clock = visible['transport_view']['timestamp_ms']
        reconstructed = [[clock['start_ms'] + i * clock['cadence_ms'], *row]
            for i, row in enumerate(visible['ohlcv']['rows'])]
        self.assertEqual(reconstructed, projection['ohlcv']['rows'])
        self.assertEqual(visible['transport_view']['omitted_rows'], 0)
        self.assertEqual(visible['transport_view']['omitted_values'], 0)
        self.assertIn('Explicit source-bound correction', task['params']['research_request'])
        self.assertIn(CORRECTION_SHA, task['params']['research_request'])
        proof = P.request_transport_proof(task)
        self.assertLessEqual(proof['prompt_utf8_bytes'], P.MAX_PROMPT_UTF8)
        self.assertEqual(S.observer_candidate(self.root)['planned_task'], task)
        self.assertFalse((self.directory.parent / '003').exists())
        self.assertEqual(self.policy['budget']['max_proposals'], 2)
        self.assertEqual(self.policy['budget']['max_economic_executions'], 1)
        self.put('review-prompt-proof.json', proof)

    def test_B06_reopen_reconstruction_and_revocation(self):
        self.material(correction=True)
        task = S.observer_candidate(self.root)['planned_task']
        request2 = load(self.directory.parent / '002/request.json')
        bad = copy.deepcopy(request2); bad['context']['feedback_correction']['corrected_observations'][1]['records'][1]['native'] = '99'
        with self.assertRaises(ValueError): M.reconstruct(self.root, self.policy, bad)
        self.registry['development_supply']['material_reopen_admission_enabled'] = False
        self.put(str(S.REGISTRY), self.registry)
        with self.assertRaises(ValueError): S.validate_request(task, self.root)
        S.validate_request(task, self.root, for_admission=False)

    def test_B07_material_policy_authority_source_mutations(self):
        descriptor, ref, _ = self.material()
        for field, value in (('policy_sha256', '0' * 64), ('authority_reference', self.policy['sop_source']),
                ('material_fingerprint', 'f' * 64), ('target_sequence', 3), ('max_new_requests', 2)):
            bad = copy.deepcopy(descriptor); bad[field] = value
            badref = self.put('fixture/bad-' + field + '.json', bad)
            with self.subTest(field=field), self.assertRaises(ValueError): M.resolve(self.root, self.policy, badref)
        path = self.root / descriptor['projection_reference']['path']
        path.write_bytes(path.read_bytes() + b' ')
        with self.assertRaises(ValueError): M.resolve(self.root, self.policy, ref)
        self.assertFalse((self.directory.parent / '002').exists())

    def test_B08_second_proposal_exhaustion_no_third(self):
        self.material(correction=True)
        S.observer_candidate(self.root)
        self.put(str((self.directory.parent / '002/decision.json').relative_to(self.root)),
            {'status': 'PROPOSAL_REJECTED', 'reason': 'synthetic rejected second reservation'})
        self.assertIsNone(S.observer_candidate(self.root))
        self.assertEqual(load(self.root / S.STATE)['status'], 'WAIT_BOUNDED_ALLOCATION_REVIEW')
        self.assertFalse((self.directory.parent / '003').exists())

    def test_B09_economic_cap_precedes_material_reopen(self):
        rounds = [{'sequence': 1, 'decision': {'status': 'PROGRAM_PUBLISHED'}}]
        decision = C.decision(self.policy, rounds, 'BUDGET_COMPLETE', datetime.now(timezone.utc))
        self.assertEqual(decision['status'], 'WAIT_BOUNDED_ALLOCATION_REVIEW')
        self.assertIsNone(M.eligible(self.root, self.policy, self.registry, rounds, decision, datetime.now(timezone.utc)))

    def test_B10_initial_material_authority_and_revocation(self):
        _, ref, projection = self.material(initial=True)
        proof = M.initial_material(self.root, self.policy, ref)
        context = copy.deepcopy(RUNTIME['context']); context.update(material_initial=proof['context'], material_projection=projection)
        M.verify_initial_context(self.root, self.policy, context)
        task = C.model_request(self.policy, 2, context, M.json_reference(self.root, self.policy['template'])['model_observations'])
        frozen = {'schema_version': C.SCHEMA, 'policy_sha256': C.digest(self.policy), 'sequence': 2,
            'created_at': self.request['created_at'], 'task': task, 'context': context, 'context_sha256': C.digest(context)}
        self.put(str((self.directory.parent / '002/request.json').relative_to(self.root)), frozen)
        S.validate_request(task, self.root)
        self.registry['development_supply'].pop('initial_material')
        self.put(str(S.REGISTRY), self.registry)
        with self.assertRaises(ValueError): S.validate_request(task, self.root)
        S.validate_request(task, self.root, for_admission=False)

    def test_B11_generic_parent_caps_authority_history(self):
        ref = self.registry['development_governance']
        envelope = G.read(self.root, {k: ref[k] for k in ('path', 'sha256')})
        native = G.read(self.root, envelope['governance_decision'])
        native.update(schema_version='bounded_research_allocation_decision_v1', verdict='ADOPT_BOUNDED_RESEARCH_ALLOCATION')
        envelope['governance_decision'] = self.put('fixture/native.json', native)
        G.parent_envelope(self.root, envelope)
        for field in ('max_model_calls', 'max_total_worker_seconds', 'max_economic_runs'):
            bad = copy.deepcopy(envelope); bad['parent_limits'][field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError): G.parent_envelope(self.root, bad)
        for field, value in (('old_reserved_worker_seconds', envelope['old_reserved_worker_seconds'] - 1),
                ('no_refund', False), ('history_policies', []), ('owner_source', self.policy['mission_source'])):
            bad = copy.deepcopy(envelope); bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): G.parent_envelope(self.root, bad)

    def test_B12_worker132_ast_prompt_and_complete_feedback(self):
        self.material(correction=True); task = S.observer_candidate(self.root)['planned_task']
        proof = P.request_transport_proof(task)
        source = (HERE / 'provided/deepseek_harness_canary.py').read_bytes()
        self.assertTrue(sha(source).startswith('095aba'))
        tree = ast.parse(source)
        func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'real_research')
        expr = next(n.value for n in func.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'prompt' for t in n.targets))
        params = task['params']
        actual = eval(compile(ast.Expression(expr), 'worker132_prompt', 'eval'), {'json': json, 'request': params,
            'request_sha': proof['input_sha256'], 'artifact': params['input_artifact'],
            'observations': params['input_artifact']['observations'], 'nonce': params['challenge_nonce'],
            'research_request': params['research_request'].strip()})
        self.assertEqual(sha(actual.encode()), proof['prompt_sha256'])
        validator = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'real_research_input_errors')
        namespace = {'re': re, 'json': json}
        exec(compile(ast.Module(body=[validator], type_ignores=[]), 'worker132_input', 'exec'), namespace)
        self.assertEqual(namespace['real_research_input_errors'](params), [])
        self.assertRegex(actual, r'5(?:\.0+)?bp/side'); self.assertRegex(actual, r'10(?:\.0+)?bp/side')

    def test_B13_expiry_and_oversized_prompt_no_reservation(self):
        with self.assertRaises(ValueError):
            C.decision(self.policy, [], 'BUDGET_COMPLETE', C.timestamp(self.policy['expires_at']))
        descriptor, ref, projection = self.material(initial=True)
        proof = M.initial_material(self.root, self.policy, ref)
        context = copy.deepcopy(RUNTIME['context'])
        context.update(material_initial=proof['context'], material_projection=projection, required_feedback='x' * 30000)
        with self.assertRaises(ValueError): C.model_request(self.policy, 1, context, [])
        self.assertFalse((self.directory.parent / '002').exists())

    def test_B14_governed_correction_retains_decodable_timestamps(self):
        _, ref, projection = self.material(initial=True)
        material = M.initial_material(self.root, self.policy, ref)
        correction_descriptor = {'feedback_correction_reference': self.write('fixture/correction.json',
            CORRECTION_PATH.read_bytes())}
        correction = M.feedback_correction(self.root, self.policy, correction_descriptor)
        envelope = {'path': 'fixture/governed-envelope.json', 'sha256': '1' * 64}
        policy = copy.deepcopy(self.policy)
        policy.update(prompt_contract=G.PROMPT, delegated_allocation={'envelope': envelope,
            'parent_resource_allocation': envelope})
        context = copy.deepcopy(RUNTIME['context'])
        context.update(feedback_correction=correction, material_projection=projection,
            governed_material={'schema_version': G.CONTEXT, 'request_contract': G.PROMPT,
                'envelope_reference': envelope, 'projection_reference': material['context']['projection_reference'],
                'authority_reference': self.policy['mission_source'],
                'material_fingerprint': projection['material_fingerprint'],
                'material_role': 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'})
        observations = M.json_reference(self.root, self.policy['template'])['model_observations']
        task = P.build_governed_material_request(policy, 1, context, observations, C.typed_dsl_guidance_v2())
        visible = task['params']['input_artifact']['observations'][-1]['projection']
        self.put('review-governed-visible.json', visible)
        if visible['ohlcv']['columns'][0] == 'timestamp_ms':
            rows = visible['ohlcv']['rows']
        else:
            clock = visible['transport_view'].get('timestamp_ms')
            self.assertIsNotNone(clock, 'OHLCV timestamps removed, but grid decoder metadata overwritten')
            rows = [[clock['start_ms'] + i * clock['cadence_ms'], *row]
                for i, row in enumerate(visible['ohlcv']['rows'])]
        self.assertEqual(rows, projection['ohlcv']['rows'][-len(rows):])
        self.assertEqual(visible['ohlcv']['first_ms'], rows[0][0])

    def test_B15_direct_review_requires_matching_canonical_tasks(self):
        tasks, evidence = R.canonical_program_rows(RUNTIME['program'], self.root)
        import research_program_review as V
        self.assertIsNotNone(V.reviewed_termination(self.root, RUNTIME['program'], tasks, {}))
        changed = copy.deepcopy(tasks); changed[-1]['status'] = 'failed'
        self.assertIsNone(V.reviewed_termination(self.root, RUNTIME['program'], changed, {}))

    def test_B16_missing_database_explicit_failure_not_settlement(self):
        tasks, _ = R.canonical_program_rows(RUNTIME['program'], self.root)
        import research_program_review as V
        original_db = self.db.read_bytes()
        self.db.unlink()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                V.reviewed_termination(self.root, RUNTIME['program'], tasks, {})
        finally:
            self.db.write_bytes(original_db)

    def test_F601_correction_exact_native_recomputation(self):
        raw = CORRECTION_PATH.read_bytes()
        self.assertEqual(sha(raw), CORRECTION_SHA)
        row = next(r for r in CHILD['evidence_index'] if r['evidence_type'] == 'freqtrade_native_execution_sources')
        raw = (HUB / '03_evidence/inbox' / row['stored_as']).read_bytes()
        self.assertEqual(sha(raw), row['content_sha256'])
        self.assertEqual(CORRECTION['canonical_source'], {'task_id': row['task_id'], 'claim_id': row['producer_attestation']['lineage']['claim_id'],
            'commit_seq': row['_v8_commit_seq'], 'evidence_id': row['evidence_id']})
        with zipfile.ZipFile(io.BytesIO(raw)) as archive: stats_raw = archive.read('stats.json')
        strategy = next(iter(json.loads(stats_raw, parse_float=Decimal)['strategy'].values()))
        trades = strategy['trades']; zero = Decimal(0)
        native = sum((t['profit_abs'] for t in trades), zero)
        funding = sum((t['funding_fees'] for t in trades), zero)
        fees = sum((t['amount'] * (t['open_rate'] * t['fee_open'] + t['close_rate'] * t['fee_close']) for t in trades), zero)
        leg = sum((t['amount'] * (t['open_rate'] + t['close_rate']) for t in trades), zero)
        totals = dict(native=native, funding=funding, fees=fees, leg_notional=leg, pure_price_pnl=native + fees - funding,
            net=native - leg * Decimal('.0005'), stress=native - leg * Decimal('.001'))
        self.assertEqual(CORRECTION['recomputation']['totals'], {k: str(v) for k, v in totals.items()})
        self.assertEqual(CORRECTION['recomputation']['stats_sha256'], sha(stats_raw))
        self.assertEqual(native, strategy['profit_total_abs']); self.assertEqual(len(trades), 4935)
        original = M.json_reference(self.root, self.policy['template'])['model_observations']
        self.assertEqual(original[0], CORRECTION['corrected_observations'][0])
        self.assertEqual(original[1]['records'][0], CORRECTION['corrected_observations'][1]['records'][0])

    def correction_probe(self, mutation):
        descriptor, _, _ = self.material(correction=True)
        bad = copy.deepcopy(CORRECTION); mutation(bad)
        descriptor['feedback_correction_reference'] = self.put('fixture/negative-correction.json', bad)
        self.put('fixture/negative-descriptor.json', descriptor)
        return descriptor

    def test_F602_correction_cannot_change_market_or_class(self):
        descriptor, _, _ = self.material(correction=True)
        for mode in ('market', 'class', 'hash', 'independent'):
            bad = copy.deepcopy(CORRECTION)
            if mode == 'market': bad['corrected_observations'][0]['start_close'] = 1
            elif mode == 'class': bad['sample_class'] = 'INDEPENDENT_OOS'
            elif mode == 'hash': bad['source_references'][0]['sha256'] = '0' * 64
            else: bad['independent_economic_evidence'] = True
            descriptor['feedback_correction_reference'] = self.put('fixture/bad-' + mode + '.json', bad)
            with self.subTest(mode=mode), self.assertRaises(ValueError): M.feedback_correction(self.root, self.policy, descriptor)

    def test_F603_correction_must_reject_fabricated_profit(self):
        descriptor = self.correction_probe(lambda bad: bad['corrected_observations'][1]['records'][1].update(native='999999', fees='0', consumed=True))
        with self.assertRaises(ValueError): M.feedback_correction(self.root, self.policy, descriptor)

    def test_F604_correction_must_reject_unrelated_source(self):
        harmless = self.put('fixture/unrelated-source.json', {})
        descriptor = self.correction_probe(lambda bad: bad.update(source_references=[harmless], canonical_source={}, recomputation={}))
        with self.assertRaises(ValueError): M.feedback_correction(self.root, self.policy, descriptor)

    def test_F604b_unrelated_source_with_intact_canonical_identity(self):
        harmless = self.put('fixture/unrelated-source.json', {})
        descriptor = self.correction_probe(lambda bad: bad.update(source_references=[harmless]))
        with self.assertRaisesRegex(ValueError, 'feedback_correction_capsule'):
            M.feedback_correction(self.root, self.policy, descriptor)

    def test_F605_initial_correction_must_be_source_bound_at_admission(self):
        _, ref, projection = self.material(initial=True)
        proof = M.initial_material(self.root, self.policy, ref)
        context = copy.deepcopy(RUNTIME['context'])
        observations = M.json_reference(self.root, self.policy['template'])['model_observations']
        bogus = copy.deepcopy(observations)
        bogus[1]['records'][1].update(native='999999', fees=0, consumed=True)
        context.update(material_initial=proof['context'], material_projection=projection,
            feedback_correction={'reference': {'path': 'nonexistent.json', 'sha256': '0' * 64},
                'original_observations_sha256': C.digest(observations), 'corrected_observations': bogus,
                'reason': 'unverified test-only annotation', 'independent_economic_evidence': False})
        task = C.model_request(self.policy, 2, context, observations)
        request2 = {'schema_version': C.SCHEMA, 'policy_sha256': C.digest(self.policy), 'sequence': 2,
            'created_at': self.request['created_at'], 'task': task, 'context': context, 'context_sha256': C.digest(context)}
        self.put(str((self.directory.parent / '002/request.json').relative_to(self.root)), request2)
        with self.assertRaises(ValueError): S.validate_request(task, self.root)


class Result(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.records = getattr(self, 'records', [])
    def addSuccess(self, test):
        super().addSuccess(test); self.records.append({'id': test._testMethodName, 'result': 'PASS'})
    def addFailure(self, test, err):
        super().addFailure(test, err); self.records.append({'id': test._testMethodName, 'result': 'FAIL', 'traceback': self._exc_info_to_string(err, test)})
    def addError(self, test, err):
        super().addError(test, err); self.records.append({'id': test._testMethodName, 'result': 'ERROR', 'traceback': self._exc_info_to_string(err, test)})


SELECTED = [
    'test_B01_exact_history_floor_and_no_cross_task',
    'test_B01b_query_prefilter_retains_exact_ownership',
    'test_B02_nonce_claim_and_digest_fail_closed',
    'test_B04_settlement_replay_keeps_reservation',
    'test_B05_full_reopen_correction_prompt_and_replay',
    'test_B12_worker132_ast_prompt_and_complete_feedback',
    'test_B14_governed_correction_retains_decodable_timestamps',
    'test_F601_correction_exact_native_recomputation',
    'test_F603_correction_must_reject_fabricated_profit',
    'test_F604_correction_must_reject_unrelated_source',
    'test_F604b_unrelated_source_with_intact_canonical_identity',
    'test_F605_initial_correction_must_be_source_bound_at_admission',
]
suite = unittest.TestSuite(IndependentSuccessorTests(name) for name in SELECTED)
result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
manifest = load(HERE / 'before-hashes.json')
changes = [name for name, item in manifest['files'].items() if sha(Path(item['source']).read_bytes()) != item['sha256']]
output = {'at': datetime.now(timezone.utc).isoformat(), 'run': str(RUN), 'tests': result.testsRun,
    'scope': 'Only r8 identity guard, governed-grid edge, exact-query semantics and existing relevant positive/negative controls',
    'failures': len(result.failures), 'errors': len(result.errors), 'results': result.records,
    'candidate_changes_since_snapshot': changes, 'no_live_writes': True,
    'limitations': ['Registry fixture includes only the exact active child06 program for outcome collection; global historical dedup is not certified.',
        'No model/worker/economic task is executed. Generated successor is a planned task in isolated files only.',
        'Full unmodified controller is used; no economic runtime stub or dedup function stub.']}
(RUN / 'results.json').write_text(json.dumps(output, indent=2) + '\n')
(HERE / 'latest-successor-run.json').write_text(json.dumps({'run': str(RUN), 'results': str(RUN / 'results.json')}, indent=2) + '\n')
print(json.dumps({'run': str(RUN), 'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors)}))
sys.exit(not result.wasSuccessful())
