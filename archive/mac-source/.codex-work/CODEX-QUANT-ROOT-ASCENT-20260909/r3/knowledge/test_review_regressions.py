"""K1-K6 negative regressions for projection v4 / mission-live-facts v2.

Run locally: python3 -B -m unittest -v test_review_regressions.py
Only synthetic fixtures are used. No Hub, credential, queue or transport access.
v1/v2 journals remain compatible; v3 is settled by its original producer under
lock before transition and is deliberately not replayed by this suite.
"""
import copy
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
CONTRACT_ROOT = HERE.parents[1] / 'knowledge/hub_stage/10_scripts'
sys.path.insert(0, str(CONTRACT_ROOT))
try:
    from qf_knowledge_publication import contract
finally:
    sys.path.remove(str(CONTRACT_ROOT))


def load_snapshot(name, path):
    raw = path.read_bytes()
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module, hashlib.sha256(raw).hexdigest()


# Snapshot each module once; dynamic imports use the matching facts snapshot.
facts, FACTS_SHA256 = load_snapshot('review_facts', HERE / 'candidate/mission_live_facts.py')
k, PROJECTION_SHA256 = load_snapshot('review_projection', HERE / 'candidate/observer_knowledge_projection.py')
legacy, LEGACY_SHA256 = load_snapshot('review_legacy', HERE / 'preimage/observer_knowledge_projection.py')
NOW = datetime(2026, 9, 10, 4, 0, tzinfo=timezone.utc)
NODE = '14_ledgers/latest_node_state.json'
DELIVERIES = '14_ledgers/canonical_delivery_registry_state.json'
BOUND_COST = '731.250123'
FOREIGN_COST = '987654.125987'
PROGRAM_ID = 'carry-cashflow-development-20260909-v9'


class PowerLoss(RuntimeError):
    pass


class ReviewRegressions(unittest.TestCase):
    def setUp(self):
        facts_import = patch.dict(sys.modules, {'mission_live_facts': facts})
        facts_import.start()
        self.addCleanup(facts_import.stop)
        temporary = tempfile.TemporaryDirectory(
            prefix='review-regression-', dir=HERE.parent / 'acceptance-audit')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.out = self.root / k.OUTPUT_REL
        self.program = {
            'schema_version': 'governed_research_program_v1',
            'program_id': PROGRAM_ID, 'owner_contract': k.MISSION,
            'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
            'research_only': True, 'no_real_funds': True,
            'no_automatic_promotion': True,
            'expires_at': (NOW + timedelta(days=1)).isoformat(),
        }
        self.state = {
            'schema_version': 'governed_research_program_v1',
            'task_owner': 'observer_candidate_bridge',
            'generated_at': NOW.isoformat(),
            'programs': [self.row(PROGRAM_ID, BOUND_COST)],
        }
        self.register_program()
        self.seed_runtime()
        self.seed_publication(self.out)

    def put(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(k.json_bytes(value))

    def row(self, program_id, cost):
        return {
            'program_id': program_id, 'status': 'BUDGET_COMPLETE',
            'evidence': {'synthetic-development': {
                'sha256': facts.RESULTS[0][2], 'kernel_commit_seq': 42,
                'development_interpretation': {
                    'classification': 'DEVELOPMENT_THIN_SAMPLE',
                    'actual_notional_costs': {'totals': {
                        'net_after_slippage': cost, 'stress_net': '-19.875',
                    }},
                },
            }},
        }

    def register_program(self):
        relative = '11_packages/research_programs/' + self.program['program_id'] + '/program.json'
        self.put(relative, self.program)
        self.put(k.REGISTRY_REL, {
            'schema_version': 'governed_research_program_registry_v1',
            'programs': [{'enabled': True, 'path': relative,
                          'sha256': contract.digest((self.root / relative).read_bytes())}],
        })

    def seed_runtime(self):
        self.put(k.STATE_REL, self.state)
        self.put(k.RELEASE_REL, {
            'worker_version': 'V1.1.23.109',
            'package_hash': 'a' * 64, 'source_hash': 'b' * 64,
        })
        self.put(NODE, {'workers': {'local-01': {
            'timestamp': NOW.isoformat(), 'worker_version': '1.1.23.109',
            'worker_generation': 'review-generation',
            'current_task': 'review-task', 'current_claim_id': 'review-claim',
        }}})
        self.put(DELIVERIES, {
            'deliveries': [{'delivery_identity': facts.DELIVERY,
                            'manifest_sha256': facts.MANIFEST,
                            'status': 'NEW_UNREVIEWED', 'canonical_accepted': False}],
            'notified_delivery_identities': [facts.DELIVERY],
        })
        self.put('00_root_seed/current_root_package.json', {'root_version': 'V9'})

    def seed_publication(self, out):
        out.mkdir(parents=True, exist_ok=True)
        content = (contract.HEADER + json.dumps(k.base_meta(1))
                   + ' -->\n# Synthetic initial publication\n').encode('utf-8')
        (out / 'latest_handoff.md').write_bytes(content)
        (out / 'publication.json').write_bytes(k.json_bytes(k.make_manifest(content)))

    def rendered(self, now=NOW):
        projection = k.project_status(self.root, now)
        content = k.render(projection, 2)
        contract.validate_document(content)
        self.assertFalse(k.make_manifest(content)['canonical'])
        # Visible evidence must occur in the body, not merely header metadata.
        body = content.decode('utf-8').split('-->\n', 1)[1]
        return projection, body

    def assert_invalid_program_view(self, body):
        self.assertNotIn(BOUND_COST, body)
        self.assertNotIn(FOREIGN_COST, body)
        self.assertRegex(body, r'research_program_state|CACHE_|WAIT_FOR_MATCHING_PROGRAM_STATE|MISSING_PROGRAM_STATE')

    def test_target_v4_v2_and_valid_bound_facts_reach_document(self):
        projection, body = self.rendered()
        self.assertEqual(projection['payload']['schema'], 'quant-knowledge-status-projection/v4')
        self.assertEqual(projection['payload']['runtime_facts']['schema'], 'mission-live-facts/v2')
        self.assertIn(PROGRAM_ID, body)
        self.assertIn('BUDGET_COMPLETE', body)
        self.assertIn(BOUND_COST, body)

    def test_k1_wrong_cache_owner_is_not_rendered(self):
        self.state['task_owner'] = 'foreign-owner-review-sentinel'
        self.put(k.STATE_REL, self.state)
        _, body = self.rendered()
        self.assert_invalid_program_view(body)
        self.assertNotIn(self.state['task_owner'], body)

    def test_k1_wrong_cache_schema_is_not_rendered(self):
        self.state['schema_version'] = 'foreign-schema-review-sentinel'
        self.put(k.STATE_REL, self.state)
        self.assert_invalid_program_view(self.rendered()[1])

    def test_k1_foreign_program_owner_fails_closed(self):
        self.program['owner_contract'] = 'FOREIGN-MISSION'
        self.register_program()
        with self.assertRaisesRegex(contract.ContractError, 'OWNER|BOUNDARY'):
            self.rendered()

    def test_k1_foreign_row_alongside_valid_row_never_leaks(self):
        self.state['programs'].append(self.row('foreign-row-review-sentinel', FOREIGN_COST))
        self.put(k.STATE_REL, self.state)
        _, body = self.rendered()
        self.assertIn(BOUND_COST, body)
        self.assertNotIn('foreign-row-review-sentinel', body)
        self.assertNotIn(FOREIGN_COST, body)

    def test_k1_only_foreign_row_is_not_relabelled_as_registered(self):
        self.state['programs'] = [self.row('foreign-row-review-sentinel', FOREIGN_COST)]
        self.put(k.STATE_REL, self.state)
        self.assert_invalid_program_view(self.rendered()[1])

    def test_k1_duplicate_registered_rows_are_not_displayed(self):
        self.state['programs'].append(self.row(PROGRAM_ID, FOREIGN_COST))
        self.put(k.STATE_REL, self.state)
        self.assert_invalid_program_view(self.rendered()[1])

    def test_k1_unpinned_evidence_metrics_are_not_published(self):
        row = self.state['programs'][0]
        row['evidence']['synthetic-development']['sha256'] = 'c' * 64
        self.put(k.STATE_REL, self.state)
        self.assertNotIn(BOUND_COST, self.rendered()[1])

    def test_k1_unknown_status_cannot_make_a_positive_claim(self):
        self.state['programs'][0]['status'] = 'REVIEW_UNAUTHORIZED_ACCEPTED'
        self.put(k.STATE_REL, self.state)
        _, body = self.rendered()
        self.assertNotIn('REVIEW_UNAUTHORIZED_ACCEPTED', body)
        self.assert_invalid_program_view(body)

    def test_k2_stale_source_age_survives_hourly_refresh(self):
        source_time = (NOW - timedelta(days=2)).isoformat()
        self.state['generated_at'] = source_time
        self.put(k.STATE_REL, self.state)
        for observed in (NOW, NOW + timedelta(hours=1)):
            with self.subTest(observed=observed):
                _, body = self.rendered(observed)
                self.assertIn(source_time, body)
                section = body[body.index(PROGRAM_ID):].split('\n## ', 1)[0]
                self.assertRegex(section, r'(?i)(?:stale|\u9648\u65e7)[^\n]{0,30}(?:true|\u662f)')

    def test_k2_future_source_cannot_publish_terminal_status(self):
        self.state['generated_at'] = (NOW + timedelta(minutes=5)).isoformat()
        self.put(k.STATE_REL, self.state)
        self.assert_invalid_program_view(self.rendered()[1])

    def test_k2_missing_source_time_cannot_publish_terminal_status(self):
        self.state.pop('generated_at')
        self.put(k.STATE_REL, self.state)
        self.assert_invalid_program_view(self.rendered()[1])

    def test_k3_nested_null_sources_degrade_without_freezing_other_facts(self):
        cases = [
            (NODE, {'workers': None}),
            (NODE, {'workers': {'local-01': None}}),
            (DELIVERIES, {'deliveries': None, 'notified_delivery_identities': None}),
            (k.STATE_REL, dict(self.state, programs=None)),
            (k.STATE_REL, dict(self.state, programs=[dict(self.state['programs'][0], evidence=None)])),
            (k.STATE_REL, dict(self.state, programs=[dict(self.state['programs'][0], evidence=[])])),
        ]
        for relative, value in cases:
            with self.subTest(relative=relative, value=value):
                self.seed_runtime()
                self.put(relative, value)
                _, body = self.rendered()
                self.assertIn(Path(relative).name, body)
                self.assertIn(BOUND_COST if relative != k.STATE_REL else '1.1.23.109', body)

    def test_k3_nested_interpretation_null_does_not_crash_render(self):
        evidence = self.state['programs'][0]['evidence']['synthetic-development']
        for value in (None, {'actual_notional_costs': None}, {'actual_notional_costs': {'totals': None}}):
            with self.subTest(value=value):
                evidence['development_interpretation'] = value
                self.put(k.STATE_REL, self.state)
                _, body = self.rendered()
                self.assertIn('1.1.23.109', body)
                self.assertNotIn(BOUND_COST, body)
                self.assertNotRegex(body, r'(?:\u51c0\u989d|\u538b\u529b\u540e)None')

    def test_k3_duplicate_json_keys_are_visible_missing_source_not_last_wins(self):
        path = self.root / NODE
        path.write_bytes(b'{"workers":null,"workers":{"local-01":{"worker_version":"DUPLICATE_REVIEW_MARKER"}}}')
        _, body = self.rendered()
        self.assertNotIn('DUPLICATE_REVIEW_MARKER', body)
        self.assertIn(Path(NODE).name, body)

    def test_k3_missing_worker_is_unknown_not_idle(self):
        (self.root / NODE).unlink()
        _, body = self.rendered()
        self.assertIn(Path(NODE).name, body)
        task_lines = [line for line in body.splitlines()
                      if 'claim' in line.lower() and ('task' in line.lower() or '\u4efb\u52a1' in line)]
        self.assertTrue(task_lines, 'Missing task/claim uncertainty must remain visible')
        self.assertNotIn('claim\uff1a\u65e0', '\n'.join(task_lines))
        self.assertRegex('\n'.join(task_lines), r'(?i)unknown|unobserved|\u672a\u77e5|\u7f3a\u6e90')

    def test_k1_source_race_between_selector_and_runtime_fails_closed(self):
        select = k._project_selector_status
        raced = []

        def swap_after_selection(root, now=None):
            selected = select(root, now)
            replacement = copy.deepcopy(self.state)
            replacement['programs'][0] = self.row(PROGRAM_ID, FOREIGN_COST)
            self.put(k.STATE_REL, replacement)
            raced.append(True)
            return selected

        with patch.object(k, '_project_selector_status', side_effect=swap_after_selection):
            with self.assertRaisesRegex((contract.ContractError, ValueError), 'CHANGED|RACE|SNAPSHOT'):
                self.rendered()
        self.assertTrue(raced, 'Fault must actually occur at the selector/runtime boundary')

    def test_k3_runtime_source_changes_before_final_recheck_fail_closed(self):
        read = k.read_bytes
        changed = []

        def changing_reader(path, limit=65536):
            raw = read(path, limit)
            if Path(path) == self.root / NODE and not changed:
                value = json.loads(raw)
                value['workers']['local-01']['current_task'] = 'race-review-task'
                self.put(NODE, value)
                changed.append(True)
            return raw

        with patch.object(k, 'read_bytes', side_effect=changing_reader):
            with self.assertRaisesRegex((contract.ContractError, ValueError), 'CHANGED|RACE|SNAPSHOT'):
                self.rendered()
        self.assertTrue(changed)

    def test_k4_recovery_then_input_failure_receipt_matches_published_disk(self):
        projection, _ = self.rendered()

        def crash(stage):
            if stage == 'after_journal':
                raise PowerLoss('synthetic crash before publication')

        with self.assertRaises(PowerLoss):
            k.commit_projection(self.out, projection, crash)
        self.assertEqual(k.current_publication(self.out)[1]['revision'], 1)
        output = io.StringIO()
        argv = ['review-projection', '--root', str(self.root), '--publication-dir', str(self.out), '--apply']
        with patch.object(sys, 'argv', argv), \
                patch.object(k, 'project_status', side_effect=contract.ContractError('REVIEW_INJECTED_INPUT_FAILURE')), \
                patch.object(k.signal, 'signal'), patch.object(k.signal, 'alarm'), \
                redirect_stdout(output):
            exit_code = k.main()
        receipt = json.loads(output.getvalue())
        _, manifest, content, _ = k.current_publication(self.out)
        self.assertNotEqual(exit_code, 0)
        self.assertEqual(manifest['revision'], 2)
        self.assertEqual(content, k.render(projection, 2))
        self.assertFalse((self.out / 'runtime/observer-publication-pending.json').exists())
        self.assertIs(receipt.get('published'), True)
        self.assertIs(receipt.get('recovered_transaction'), True)
        self.assertEqual(receipt.get('revision'), manifest['revision'])
        self.assertEqual(receipt.get('sha256'), contract.digest(content))

    def test_k5_ack_does_not_accept_exact_r2(self):
        projection, body = self.rendered()
        acceptance = projection['payload']['runtime_facts']['acceptance']
        self.assertIs(acceptance['notification_ack'], True)
        self.assertIs(acceptance['canonical_accepted'], False)
        self.assertIn('NEW_UNREVIEWED', body)
        self.assertNotRegex(body, r'(?i)canonical[^\n;\uff1b]{0,20}true')

    def test_k5_wrong_r2_manifest_cannot_render_canonical_true(self):
        self.put(DELIVERIES, {
            'deliveries': [{'delivery_identity': facts.DELIVERY, 'manifest_sha256': '0' * 64,
                            'status': 'CANONICAL_ACCEPTED', 'canonical_accepted': True,
                            'acceptance_evidence_sha256': 'a' * 64,
                            'acceptance_evidence_path': 'synthetic-receipt.json'}],
            'notified_delivery_identities': [facts.DELIVERY],
        })
        projection, body = self.rendered()
        self.assertIsNot(projection['payload']['runtime_facts']['acceptance']['canonical_accepted'], True)
        self.assertNotRegex(body, r'(?i)canonical[^\n;\uff1b]{0,20}true')

    def test_k5_missing_registry_is_unknown_not_negative(self):
        (self.root / DELIVERIES).unlink()
        projection, body = self.rendered()
        acceptance = projection['payload']['runtime_facts']['acceptance']
        self.assertIsNone(acceptance['canonical_accepted'])
        self.assertIsNone(acceptance['notification_ack'])
        self.assertNotRegex(body, r'(?i)(?:canonical|ACK)[^\n;\uff1b]{0,20}false')
        self.assertRegex(body, r'(?i)ACK[^\n;\uff1b]{0,20}unknown')

    def test_k5_default_token_path_absence_is_not_global_grant_absence(self):
        _, body = self.rendered()
        for line in body.splitlines():
            if 'GOOGLE_OFFLINE_GRANT_ABSENT' in line:
                self.assertIn('google_token.json', line,
                              'A pathname observation must not become a global authorization claim')

    def test_k5_mac_and_r3_constants_are_qualified_historical_context(self):
        _, body = self.rendered()
        self.assertRegex(body, r'(?i)(?:historical|\u5386\u53f2|\u63a5\u7eed\u4e0a\u4e0b\u6587)')
        self.assertIn('2026-09-09', body)
        self.assertRegex(body, r'(?i)(?:not.*(?:probe|observe).*Mac|\u4e0d\u63a2\u6d4bMac)')

    def test_k6_synthetic_token_shapes_never_reach_body_or_journal_payload(self):
        marker = 'ghp_' + 'SYNTHETIC0' * 4
        for field in ('current_task', 'current_claim_id', 'worker_generation'):
            with self.subTest(field=field):
                self.seed_runtime()
                node = json.loads((self.root / NODE).read_bytes())
                node['workers']['local-01'][field] = marker
                self.put(NODE, node)
                projection, body = self.rendered()
                self.assertNotIn(marker, body)
                self.assertNotIn(marker, json.dumps(projection))

    def test_k6_untrusted_classification_is_not_a_claim_channel(self):
        evidence = self.state['programs'][0]['evidence']['synthetic-development']
        evidence['development_interpretation']['classification'] = 'REVIEW_CANONICAL_ACCEPTED'
        self.put(k.STATE_REL, self.state)
        projection, body = self.rendered()
        self.assertIn(BOUND_COST, body)
        self.assertNotIn('REVIEW_CANONICAL_ACCEPTED', body)
        for program in projection['payload']['runtime_facts']['programs']:
            for item in program['evidence']:
                self.assertIs(item['formal_acceptance'], False)

    def test_k6_credential_file_contents_are_never_read(self):
        relative = '09_configs/hermes/google_token.json'
        self.put(relative, {'synthetic_only': 'REVIEW_CREDENTIAL_CONTENT_MUST_NOT_BE_READ'})
        read = k.read_bytes

        def guard(path, limit=65536):
            self.assertNotEqual(Path(path), self.root / relative, 'Credential contents are outside projection scope')
            return read(path, limit)

        path_open = Path.open

        def guard_path_open(path, *args, **kwargs):
            self.assertNotEqual(path.resolve(), self.root / relative,
                                'Path helpers must not bypass the credential read boundary')
            return path_open(path, *args, **kwargs)

        with patch.object(k, 'read_bytes', side_effect=guard), patch.object(Path, 'open', guard_path_open):
            projection, body = self.rendered()
        self.assertNotIn('REVIEW_CREDENTIAL_CONTENT_MUST_NOT_BE_READ', body + json.dumps(projection))

    def test_legacy_v1_v2_journals_preserve_bytes_before_v4_transition(self):
        for version in (1, 2):
            for boundary in ('after_journal', 'after_document', 'after_manifest', 'before_journal_remove'):
                with self.subTest(version=version, boundary=boundary):
                    out = self.root / ('legacy-v%d-%s' % (version, boundary))
                    self.seed_publication(out)
                    projection = legacy.project_status(self.root, NOW)
                    if version == 1:
                        projection['payload']['schema'] = 'quant-knowledge-status-projection/v1'
                        for key in legacy.V2_KEYS:
                            projection['payload'].pop(key)
                        projection['payload']['main_context_version'] = '20260909-carry-pre-engine-failure-v1'
                        projection['semantic_sha256'] = legacy.semantic_sha(projection['payload'])
                    expected = legacy.render(projection, 2)
                    self.assertEqual(k.render(projection, 2), expected)

                    def crash(stage):
                        if stage == boundary:
                            raise PowerLoss('synthetic legacy crash')

                    with self.assertRaises(PowerLoss):
                        legacy.commit_projection(out, projection, crash)
                    with k.writer(out):
                        self.assertTrue(k.reconcile(out))
                    _, manifest, content, _ = k.current_publication(out)
                    self.assertEqual(content, expected)
                    self.assertEqual(manifest['revision'], 2)
                    self.assertFalse((out / 'runtime/observer-publication-pending.json').exists())
                    current = k.project_status(self.root, NOW)
                    result = k.commit_projection(out, current)
                    self.assertEqual(result['revision'], 3)
                    self.assertEqual(k.current_publication(out)[2], k.render(current, 3))


if __name__ == '__main__':
    print('Review source pins:', json.dumps({
        'mission_live_facts.py': FACTS_SHA256,
        'observer_knowledge_projection.py': PROJECTION_SHA256,
        'legacy_preimage': LEGACY_SHA256,
    }, sort_keys=True), file=sys.stderr)
    unittest.main(verbosity=2)
