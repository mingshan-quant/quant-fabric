"""Offline exact-source/legacy/transport tests; no model, network or publication."""
import ast
import copy
import importlib.util
import io
import json
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
sys.path.insert(0, str(HERE / 'candidate'))
import research_material_projection as m
import research_development_supply_contract as candidate


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


legacy = module(HERE / 'preimage/research_development_supply_contract.py', 'r7_legacy')


def fixture():
    base = C.parent / 'research-input/correction-r1/package'
    task = (base / '11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json').read_bytes()
    ref = json.loads(task)['params']['research_input_artifact']
    bundle = (base / '11_packages/research_artifacts' / ref['bundle_url'].rsplit('/', 1)[1]).read_bytes()
    manifest = (base / '11_packages/research_artifacts' / ref['manifest_url'].rsplit('/', 1)[1]).read_bytes()
    spec = {'contract': m.CONTRACT, 'authority_reference': {'path': 'fixture/NOT_AUTHORITY.json', 'sha256': 'a' * 64},
            'expected_inputs': {'bundle_sha256': m.sha(bundle), 'manifest_sha256': m.sha(manifest), 'task_sha256': m.sha(task)},
            'selector': {'mode': 'fixed_end_contiguous', 'end_exclusive_ms': 1783814400000, 'bars': 241},
            'parent_selectors': [{'class': 'BTCBasisDislocationRelativeValueReversionV1', 'method': 'populate_indicators',
                                  'branch': {'attribute': 'ALPHA_PROFILE', 'equals': 'basis_dislocation'}}]}
    return bundle, manifest, task, spec


def repack(inputs, change_rows=None, change_manifest=None, change_task=None, compact=True, rename_members=None):
    bundle, manifest_raw, task_raw, spec = copy.deepcopy(inputs)
    manifest, task = json.loads(manifest_raw), json.loads(task_raw)
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        payloads = {name: z.read(name) for name in z.namelist() if name != 'manifest.json'}
    for comp in manifest['components']:
        rows = json.loads(payloads[comp['artifact_path']])
        if change_rows:
            change_rows(comp['component'], rows)
        raw = (m.canonical(rows) if compact else json.dumps(rows, indent=1).encode())
        comp['sha256'] = m.sha(raw)
        payloads[comp['artifact_path']] = raw
    if change_task:
        change_task(task)
        params = task['params']
        params['strategy_file_sha256'] = m.sha(params['strategy_file_content'].encode())
        manifest['research_identity']['strategy_artifact_sha256'] = params['strategy_file_sha256']
        manifest['research_identity_sha256'] = m.digest(manifest['research_identity'])
    if change_manifest:
        change_manifest(manifest)
    if rename_members:
        for comp in manifest['components']:
            old = comp['artifact_path']
            new = rename_members(comp)
            comp['artifact_path'] = new
            payloads[new] = payloads.pop(old)
    manifest_raw = m.encoded(manifest)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, raw in payloads.items():
            z.writestr(name, raw)
        z.writestr('manifest.json', manifest_raw)
    bundle = stream.getvalue()
    ref = task['params']['research_input_artifact']
    ref.update(bundle_sha256=m.sha(bundle), manifest_sha256=m.sha(manifest_raw),
               research_identity=manifest['research_identity'], research_identity_sha256=manifest['research_identity_sha256'])
    task_raw = m.encoded(task)
    spec['expected_inputs'] = {'bundle_sha256': m.sha(bundle), 'manifest_sha256': m.sha(manifest_raw), 'task_sha256': m.sha(task_raw)}
    return bundle, manifest_raw, task_raw, spec


def request_fixture(projection=None):
    packet = json.loads((C / 'chain-evidence/20260920T014635921094Z.json').read_bytes())
    prior = next(x['request'] for x in packet['rounds'] if 'repair4' in x['request_reference']['path'])
    policy_bytes = (C / 'independent-review-04-custody/repair4_policy.json').read_bytes()
    if m.sha(policy_bytes) != 'ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e':
        raise ValueError('fixture_policy_changed')
    policy = json.loads(policy_bytes)
    projection = projection or m.build_material_projection(*fixture())
    context = copy.deepcopy(prior['context'])
    context['previous_proposals'] = [{'status': 'HONEST_ABSTAIN', 'hypothesis': None, 'reason': None, 'execution_key': None}]
    context['material_projection'] = projection
    prefix = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/material-projection-r7/'
    context['material_reopen'] = {'schema_version': 'supply_material_reopen_context_v1',
        'request_contract': m.PROMPT_CONTRACT,
        'descriptor_reference': {'path': prefix + 'FIXTURE_NOT_AUTHORITY/reopen-descriptor.json', 'sha256': 'b' * 64},
        'projection_reference': {'path': prefix + 'FIXTURE_NOT_PUBLISHED/projection.json', 'sha256': m.sha(m.encoded(projection))},
        'authority_reference': projection['authority_reference'], 'material_fingerprint': projection['material_fingerprint'],
        'prior_decision_sha256': '1a92b3dd6a61c8ce29c26c4328fd3b1c36cbf0bf15022532d88a65bce272d3e2',
        'source_sequence': 1, 'target_sequence': 2}
    return policy, context, prior['task']['params']['input_artifact']['observations']


class ProjectionTests(unittest.TestCase):
    def test_actual_frozen_projection(self):
        b, j, t, spec = fixture()
        p = m.build_material_projection(b, j, t, spec)
        self.assertEqual(len(p['ohlcv']['rows']), 241)
        self.assertEqual(p['ohlcv']['first_ms'], 1782946800000)
        self.assertEqual(m.verify_material_projection(p, b, j, t, spec), p)
        self.assertEqual(p['feature_scope']['informative'], [])
        self.assertEqual(p['parent']['cost_model'], json.loads(t)['params']['cost_model'])
        self.assertIn(p['parent']['excerpts'][0]['code'], json.loads(t)['params']['strategy_file_content'])

    def test_input_hash_fails(self):
        data = fixture()
        for i in range(3):
            with self.subTest(i=i), self.assertRaisesRegex(ValueError, '_hash'):
                args = list(data); args[i] += b' '; m.build_material_projection(*args)

    def test_projection_mutation_fails(self):
        data = fixture(); p = m.build_material_projection(*data)
        p['ohlcv']['rows'][-1][5] += 1
        with self.assertRaisesRegex(ValueError, 'recompute_mismatch'):
            m.verify_material_projection(p, *data)

    def test_missing_row(self):
        data = repack(fixture(), change_rows=lambda name, rows: rows.pop(10) if name == 'ohlcv' else None)
        with self.assertRaisesRegex(ValueError, 'coverage_count'): m.build_material_projection(*data)

    def test_duplicate_and_offgrid_rows(self):
        for delta in (0, 1):
            def mutate(name, rows):
                if name == 'ohlcv': rows[2][0] = rows[1][0] + delta
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, 'timestamp_grid'):
                m.build_material_projection(*repack(fixture(), change_rows=mutate))

    def test_future_timestamp(self):
        def mutate(name, rows):
            if name == 'ohlcv': rows[-1][0] += 3600000
        with self.assertRaisesRegex(ValueError, 'timestamp_grid'):
            m.build_material_projection(*repack(fixture(), change_rows=mutate))

    def test_cadence_mismatch(self):
        def mutate(meta): meta['components'][0]['expected_cadence_ms'] = 1800000
        with self.assertRaisesRegex(ValueError, 'coverage_count'):
            m.build_material_projection(*repack(fixture(), change_manifest=mutate))

    def test_coverage_mismatch(self):
        def mutate(meta): meta['components'][0]['coverage']['end_exclusive_ms'] += 3600000
        with self.assertRaisesRegex(ValueError, 'component_coverage'):
            m.build_material_projection(*repack(fixture(), change_manifest=mutate))

    def test_wrong_time_semantics(self):
        for field, value in [('timezone', 'local'), ('timestamp_unit', 'seconds')]:
            def mutate(meta): meta['time_semantics'][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'time_semantics'):
                m.build_material_projection(*repack(fixture(), change_manifest=mutate))

    def test_selector_is_fixed_and_bounded(self):
        for field, value in [('bars', 0), ('bars', 242), ('bars', True), ('end_exclusive_ms', 1783814400001), ('mode', 'best_return')]:
            args = list(fixture()); args[-1]['selector'][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError): m.build_material_projection(*args)

    def test_same_bytes_replay(self):
        self.assertEqual(m.encoded(m.build_material_projection(*fixture())), m.encoded(m.build_material_projection(*fixture())))

    def test_format_zip_mtime_comments_not_material(self):
        initial = m.build_material_projection(*fixture())
        def mutate(task): task['params']['strategy_file_content'] = '# inert source comment\n' + task['params']['strategy_file_content']
        newer = m.build_material_projection(*repack(fixture(), change_task=mutate, compact=False))
        self.assertNotEqual(initial['custody'], newer['custody'])
        self.assertEqual(initial['material_fingerprint'], newer['material_fingerprint'])

    def test_unselected_rows_not_material(self):
        def mutate(name, rows):
            if name == 'ohlcv': rows[1][5] += 1
        a = m.build_material_projection(*fixture())
        b = m.build_material_projection(*repack(fixture(), change_rows=mutate))
        self.assertNotEqual(a['ohlcv']['member_sha256'], b['ohlcv']['member_sha256'])
        self.assertEqual(a['material_fingerprint'], b['material_fingerprint'])

    def test_selected_values_are_material(self):
        def mutate(name, rows):
            if name == 'ohlcv': rows[-1][5] += 1
        self.assertNotEqual(m.build_material_projection(*fixture())['material_fingerprint'],
                            m.build_material_projection(*repack(fixture(), change_rows=mutate))['material_fingerprint'])

    def test_no_parent_inference(self):
        for field, value in [('class', 'Other'), ('method', 'missing')]:
            args = list(fixture()); args[-1]['parent_selectors'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): m.build_material_projection(*args)
        args = list(fixture()); args[-1]['parent_selectors'][0]['branch']['equals'] = 'funding_pressure'
        with self.assertRaisesRegex(ValueError, 'not_active_literal'): m.build_material_projection(*args)

    def test_missing_authority(self):
        args = list(fixture()); args[-1]['authority_reference']['sha256'] = 'unknown'
        with self.assertRaisesRegex(ValueError, 'reference_sha'): m.build_material_projection(*args)

    def test_zero_protected_outcomes_and_no_new_feature_scope(self):
        p = m.build_material_projection(*fixture())
        self.assertEqual(p['sample_class'], m.SAMPLE)
        self.assertEqual(p['feature_scope']['candle'], ['open', 'high', 'low', 'close', 'volume'])
        self.assertEqual(p['feature_scope']['sidecars'], [])
        self.assertFalse(any(key in p for key in ('trades', 'outcomes', 'returns', 'pnl', 'oos')))

    def test_wrong_research_identity(self):
        def mutate(meta): meta['research_identity_sha256'] = 'a' * 64
        with self.assertRaisesRegex(ValueError, 'research_identity_hash'):
            m.build_material_projection(*repack(fixture(), change_manifest=mutate))

    def test_cost_semantics_cannot_drift_from_grammar(self):
        for field, value in [('fee', 0.0001), ('slippage_assumption', 0.0), ('leverage', 2)]:
            def mutate(task): task['params'][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'task_cost_mismatch'):
                m.build_material_projection(*repack(fixture(), change_task=mutate))
        def mutate(task): task['params']['cost_model']['funding'] = 'zero'
        with self.assertRaisesRegex(ValueError, 'cost_model_outside'):
            m.build_material_projection(*repack(fixture(), change_task=mutate))

    def test_unknown_spec_and_nonfinite(self):
        args = list(fixture()); args[-1]['choose_by_profit'] = True
        with self.assertRaisesRegex(ValueError, 'specification_keys'): m.build_material_projection(*args)
        for raw in (b'{"a":NaN}', b'{"a":1,"a":2}'):
            with self.assertRaises(ValueError): m.load(raw)


class NoveltyIdentityTests(unittest.TestCase):
    def assert_cosmetic_only(self, data):
        old = m.build_material_projection(*fixture())
        new = m.build_material_projection(*data)
        self.assertEqual(m.verify_material_projection(new, *data), new)
        self.assertEqual(old['material_fingerprint'], new['material_fingerprint'])
        self.assertNotEqual(m.sha(m.encoded(old)), m.sha(m.encoded(new)))

    def test_class_rename_is_not_material(self):
        def rename(task):
            p = task['params']
            p['strategy_file_content'] = p['strategy_file_content'].replace(p['strategy_class'], 'CosmeticClassRename')
            p['strategy_class'] = 'CosmeticClassRename'
        self.assert_cosmetic_only(repack(fixture(), change_task=rename))

    def test_lineage_label_is_not_material(self):
        def rename(task): task['params']['parent_lineage'] = 'cosmetic_lineage_label'
        self.assert_cosmetic_only(repack(fixture(), change_task=rename))

    def test_candidate_label_is_not_material_but_must_match(self):
        def rename(task): task['params']['candidate_id'] = 'cosmetic_candidate_label'
        def bind(manifest):
            manifest['research_identity']['candidate_id'] = 'cosmetic_candidate_label'
            manifest['research_identity_sha256'] = m.digest(manifest['research_identity'])
        self.assert_cosmetic_only(repack(fixture(), change_task=rename, change_manifest=bind))
        with self.assertRaisesRegex(ValueError, 'task_research_identity_mismatch'):
            m.build_material_projection(*repack(fixture(), change_task=rename))

    def test_source_labels_paths_and_zip_member_names_are_not_material(self):
        def rename(manifest):
            manifest['source_identity'] = 'cosmetic_source_label'
            manifest['source_provenance'] = 'Same frozen rows, custody description renamed'
            for comp in manifest['components']:
                comp['source']['source_path'] = 'archive/renamed/' + comp['component']
                comp['source']['identity'] = 'cosmetic_source_label'
        self.assert_cosmetic_only(repack(fixture(), change_manifest=rename,
            rename_members=lambda c: 'renamed/' + c['component'] + '.json'))

    def test_selected_class_and_branch_dispatch_labels_are_not_material(self):
        def rename(task):
            source = task['params']['strategy_file_content']
            source = source.replace('BTCBasisDislocationRelativeValueReversionV1', 'RenamedParent')
            task['params']['strategy_file_content'] = source.replace('basis_dislocation', 'renamed_active_label')
        data = list(repack(fixture(), change_task=rename))
        data[-1]['parent_selectors'][0]['class'] = 'RenamedParent'
        data[-1]['parent_selectors'][0]['branch']['equals'] = 'renamed_active_label'
        self.assert_cosmetic_only(data)

    def test_selected_method_label_is_not_material(self):
        def rename(task):
            task['params']['strategy_file_content'] = task['params']['strategy_file_content'].replace(
                'populate_indicators', 'renamed_indicator_method')
        data = list(repack(fixture(), change_task=rename))
        data[-1]['parent_selectors'][0]['method'] = 'renamed_indicator_method'
        self.assert_cosmetic_only(data)

    def test_cosmetic_projection_tamper_still_fails_source_verification(self):
        data = fixture()
        base = m.build_material_projection(*data)
        for section, key in [('parent', 'lineage'), ('parent', 'strategy_class'),
                             ('source', 'identity'), ('ohlcv', 'member_path')]:
            changed = copy.deepcopy(base)
            changed[section][key] = 'not_the_frozen_source_identity'
            with self.subTest(section=section, key=key):
                self.assertEqual(m.material_fingerprint(changed), base['material_fingerprint'])
                with self.assertRaisesRegex(ValueError, 'recompute_mismatch'):
                    m.verify_material_projection(changed, *data)

    def test_research_contract_identity_must_stay_bound_separately(self):
        for key, value in [('execution_contract_sha256', 'c' * 64),
                           ('strategy_contract_sha256', 'd' * 64), ('timeframe', '4h')]:
            def mutate(manifest):
                manifest['research_identity'][key] = value
                manifest['research_identity_sha256'] = m.digest(manifest['research_identity'])
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'task_research_identity_mismatch'):
                m.build_material_projection(*repack(fixture(), change_manifest=mutate))

    def test_actual_parent_math_change_is_material(self):
        def change(task):
            task['params']['strategy_file_content'] = task['params']['strategy_file_content'].replace(
                'rolling(90, min_periods=36)', 'rolling(91, min_periods=36)')
        old = m.build_material_projection(*fixture())
        new = m.build_material_projection(*repack(fixture(), change_task=change))
        self.assertNotEqual(old['material_fingerprint'], new['material_fingerprint'])

    def test_different_selected_window_is_material(self):
        data = list(fixture()); data[-1]['selector']['bars'] = 240
        self.assertNotEqual(m.build_material_projection(*fixture())['material_fingerprint'],
                            m.build_material_projection(*data)['material_fingerprint'])

    def test_original_frozen_package_unchanged(self):
        root = HERE.parent
        manifest = root / 'MANIFEST.json'
        self.assertEqual(m.sha(manifest.read_bytes()), 'ce01279e8ef34cfcde772d74df49f71bfff3bafa55a48e0303ef7e7592a7fb4f')
        for ref in json.loads(manifest.read_bytes())['files']:
            self.assertEqual(m.sha((root / ref['path']).read_bytes()), ref['sha256'], ref['path'])
        self.assertEqual(m.sha((root / 'DELIVERY.json').read_bytes()),
                         '07c6dc43d879038fb54897158f5d1c7a9da542007d0b911a0f8bc7c11adf57c2')


class RequestTests(unittest.TestCase):
    def test_legacy_exactbytes(self):
        for i in (1, 2, 3):
            root = C / 'grammar-r6/requests' / str(i)
            policy = json.loads((root / 'policy.json').read_bytes()); request = json.loads((root / 'request.json').read_bytes())
            context = request['context']; observations = request['task']['params']['input_artifact']['observations']
            actual = candidate.model_request(policy, request['sequence'], context, observations)
            self.assertEqual(candidate.encoded(actual), candidate.encoded(request['task']))
            self.assertEqual(actual, legacy.model_request(policy, request['sequence'], context, observations))

    def test_actual_repair4_exactbytes(self):
        packet = json.loads((C / 'chain-evidence/20260920T014635921094Z.json').read_bytes())
        req = next(x['request'] for x in packet['rounds'] if 'repair4' in x['request_reference']['path'])
        policy = request_fixture()[0]
        actual = candidate.model_request(policy, 1, req['context'], req['task']['params']['input_artifact']['observations'])
        self.assertEqual(candidate.encoded(actual), candidate.encoded(req['task']))

    def test_v3_original_policy_and_replay(self):
        p, c, obs = request_fixture(); before = candidate.encoded(p)
        task = candidate.model_request(p, 2, c, obs)
        self.assertEqual(before, candidate.encoded(p))
        self.assertEqual(task['params']['supply_policy_sha256'], candidate.digest(p))
        self.assertEqual(task, candidate.model_request(p, 2, copy.deepcopy(c), copy.deepcopy(obs)))
        self.assertEqual(task['params']['input_artifact']['data_identity'], c['material_reopen']['projection_reference'])
        self.assertEqual(task['params']['require_research_profile'], p['research_profile'])
        proof = m.request_transport_proof(task)
        self.assertLess(proof['conservative_argv_utf16_units'], 30000)
        self.assertEqual(task['task_id'], p['policy_id'] + '-idea-02')

    def test_full_feedback_no_false_omission(self):
        p, c, obs = request_fixture(); task = candidate.model_request(p, 2, c, obs)
        text = task['params']['research_request']
        marker = 'Do not assert advantage from the slice; abstain if material is still insufficient. '
        feedback = json.loads(text.split(marker, 1)[1])
        self.assertEqual(feedback['development_results'], c['development_results'])
        self.assertEqual(feedback['previous_proposals'], c['previous_proposals'])
        self.assertEqual(feedback['parent_evidence_refs'], c['parent_evidence_refs'])
        self.assertEqual(feedback['material_feedback_projection']['omitted_research_feedback_fields'], [])
        self.assertIn('/material_reopen', feedback['material_feedback_projection']['excluded_control_fields'])
        self.assertNotIn('Hash markers omit whole text', text)
        self.assertNotIn('omitted_text_ref', text)

    def test_missing_or_corrupt_reopen_never_falls_back(self):
        for key in ('material_reopen', 'material_projection'):
            p, c, obs = request_fixture(); del c[key]
            with self.subTest(key=key), self.assertRaises(ValueError): candidate.model_request(p, 2, c, obs)
        p, c, obs = request_fixture(); c['material_projection']['ohlcv']['rows'][-1][5] += 1
        with self.assertRaisesRegex(ValueError, 'projection_hash'): candidate.model_request(p, 2, c, obs)

    def test_authority_identity_and_sequence(self):
        for field, value in [('authority_reference', {'path': 'fixture/wrong.json', 'sha256': 'a'*64}),
                             ('material_fingerprint', 'f'*64), ('source_sequence', 0), ('target_sequence', 3),
                             ('prior_decision_sha256', 'x'), ('request_contract', 'unreviewed')]:
            p, c, obs = request_fixture(); c['material_reopen'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): candidate.model_request(p, 2, c, obs)

    def test_generic_source_sequence(self):
        # Isolated compatibility fixture, not a changed production allocation.
        p, c, obs = request_fixture(); p['budget']['max_proposals'] = 4
        c['material_reopen'].update(source_sequence=2, target_sequence=3)
        self.assertTrue(candidate.model_request(p, 3, c, obs)['task_id'].endswith('-idea-03'))

    def test_wrong_worker_and_model_bounds(self):
        p, c, obs = request_fixture(); p['worker_version'] = '1.1.23.129'
        with self.assertRaisesRegex(ValueError, 'reviewed_worker'): candidate.model_request(p, 2, c, obs)
        for field, value in [('max_tokens', 16384), ('tools', ['shell']), ('retries', 1), ('timeout_seconds', 241)]:
            p, c, obs = request_fixture(); p['research_profile']['policy'][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'model_bounds'): candidate.model_request(p, 2, c, obs)

    def test_prompt_exact_worker130_ast_parity(self):
        task = candidate.model_request(*self.args())
        helper = C / 'worker-publication/targets/v130/stage-v130/deepseek_harness_canary.py'
        fn = next(n for n in ast.parse(helper.read_bytes()).body if isinstance(n, ast.FunctionDef) and n.name == 'real_research')
        rhs = next(n.value for n in fn.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'prompt' for t in n.targets))
        q = task['params']; artifact = q['input_artifact']; proof = m.request_transport_proof(task)
        expected = eval(compile(ast.Expression(rhs), '<reviewed-worker-prompt>', 'eval'), {'__builtins__': {}, 'json': json,
            'request': q, 'artifact': artifact, 'observations': artifact['observations'],
            'research_request': q['research_request'].strip(), 'nonce': q['challenge_nonce'], 'request_sha': proof['input_sha256']})
        self.assertEqual(expected, m.worker130_prompt(q, proof['input_sha256']))
        self.assertEqual(m.sha(expected.encode()), proof['prompt_sha256'])

    def args(self):
        p, c, obs = request_fixture()
        return p, 2, c, obs

    def test_quotes_unicode_capacity(self):
        args = list(fixture()); args[-1]['selector']['bars'] = 48
        p, c, obs = request_fixture(m.build_material_projection(*args))
        c['previous_proposals'][0]['reason'] = '"quoted" \\ path 中文 😀 ' * 12
        task = candidate.model_request(p, 2, c, obs)
        proof = m.request_transport_proof(task)
        prompt = m.worker130_prompt(task['params'], proof['input_sha256'])
        expected = len(subprocess.list2cmdline([prompt]).encode('utf-16-le')) // 2
        self.assertEqual(proof['quoted_prompt_utf16_units'], expected)
        c['previous_proposals'][0]['reason'] *= 100
        with self.assertRaisesRegex(ValueError, 'resource_or_utf16'): candidate.model_request(p, 2, c, obs)

    def test_oversize_feedback_is_not_silently_omitted(self):
        p, c, obs = request_fixture(); c['previous_proposals'][0]['reason'] = 'x'*30000
        with self.assertRaisesRegex(ValueError, 'resource_or_utf16'): candidate.model_request(p, 2, c, obs)

    def test_abstain_and_existing_dsl_safety_unchanged(self):
        left, right = ast.parse((HERE/'preimage/research_development_supply_contract.py').read_bytes()), ast.parse((HERE/'candidate/research_development_supply_contract.py').read_bytes())
        functions = lambda t: {n.name: ast.dump(n, include_attributes=False) for n in t.body if isinstance(n, ast.FunctionDef)}
        for name, before in functions(left).items():
            if name != 'model_request': self.assertEqual(before, functions(right)[name], name)
        self.assertEqual(candidate.typed_dsl_guidance_v2(), legacy.typed_dsl_guidance_v2())
        value = {'abstain': True, 'data_limitations': ['still insufficient'], 'freqtrade_followup': {'execution_contract': 'not interpreted'}}
        self.assertTrue(candidate.normalize_proposal(value, prior_keys=set(), validate_dsl=lambda _: self.fail('must not evaluate'))['abstain'])

    def test_current_strict_materializer_grammar_and_unsupported_feature(self):
        sys.path.insert(0, str(C/'grammar-r6/preimage'))
        import deterministic_hypothesis_dsl as dsl
        import research_development_materializer as mat
        text = candidate.typed_dsl_guidance_v2().split('Typed skeleton: ', 1)[1]
        skeleton = json.JSONDecoder().raw_decode(text)[0]
        _, j, t, _ = fixture()
        limits = request_fixture()[0]['risk_limits']
        valid = mat._validate_dsl(skeleton, dsl, json.loads(t)['params'], json.loads(j), limits)
        self.assertEqual(valid['runtime_inputs']['informative_pairs'], [])
        for column in ('basis', 'funding', 'cooldown'):
            changed = copy.deepcopy(skeleton)
            changed['features'][0]['source']['column'] = column
            with self.subTest(column=column), self.assertRaises(ValueError):
                mat._validate_dsl(changed, dsl, json.loads(t)['params'], json.loads(j), limits)


if __name__ == '__main__':
    unittest.main(verbosity=2)
