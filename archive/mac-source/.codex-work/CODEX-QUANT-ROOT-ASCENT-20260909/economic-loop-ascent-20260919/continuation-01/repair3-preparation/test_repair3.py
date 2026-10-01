import copy
import json
import unittest
from pathlib import Path

import repair3 as r

B = Path(__file__).resolve().parent
NOW = '2026-09-20T00:40:00+00:00'


def fixture():
    """Actual immutable repair2 captures, SYNTHETIC future130 proof. Never live."""
    names = {'original_raw': 'original.json', 'predecessor_raw': 'predecessor.json',
             'repair2_receipt_raw': 'repair2-receipt.json',
             'repair1_policy_raw': 'repair1-policy.json', 'repair1_receipt_raw': 'repair1-receipt.json', 'settlement_raw': 'settlement.json',
             'failure_raw': 'failure.json', 'request_raw': 'request.json', 'decision_raw': 'decision.json'}
    f = {k: (B/'fixtures'/v).read_bytes() for k, v in names.items()}
    f['failure_history'] = json.loads((B/'fixtures/failure-history.json').read_bytes())
    profile = copy.deepcopy(json.loads(f['predecessor_raw'])['research_profile'])
    profile.update(guard_sha256='a'*64, pins_sha256='b'*64)
    completion_sha = r.sha(json.dumps(r.COMPLETION, separators=(',', ':')).encode())
    manifest = {'worker_version': 'V1.1.23.130', 'source_hash': 'c'*64, 'package_hash': 'd'*64,
        'files': [{'path': k, 'sha256': v} for k, v in [
            ('deepseek_harness_canary.py', 'e'*64), ('qf_research_profile_guard.mjs', 'a'*64),
            ('qf_research_profile_pins.json', 'b'*64)]],
        'real_research_profile_guard': {'contract': profile['contract'], 'helper_sha256': 'e'*64,
            'guard_sha256': 'a'*64, 'pins_sha256': 'b'*64, 'tools': [], 'timeout_seconds': 240,
            'model_requests': 1, 'output_tokens': 8192, 'completion_policy': r.COMPLETION,
            'completion_policy_sha256': completion_sha}}
    f['manifest_raw'] = r.json_bytes(manifest)
    worker = {'version': '1.1.23.130', 'source_hash': 'c'*64, 'package_hash': 'd'*64,
              'manifest_identity_hash': r.sha(r.compact(manifest, ascii=False))}
    trust = {'schema_version': 'repair3_main_frozen_inputs_v1', 'issuer': 'MAIN_REVIEWED_RELEASE',
        'review_reference': 'SYNTHETIC_TEST_ONLY_NOT_ACTUAL_RELEASE',
        'formal_manifest_sha256': r.sha(f['manifest_raw']), 'worker_identity': worker,
        'helper_sha256': 'e'*64, 'guard_sha256': 'a'*64, 'pins_sha256': 'b'*64,
        'completion_policy': copy.deepcopy(r.COMPLETION), 'completion_policy_sha256': completion_sha,
        'preflight_task_id': 'SYNTHETIC_model_free_130_fixture'}
    task_id = trust['preflight_task_id']
    task = {'task_id': task_id, 'task_type': 'deepseek_harness_attestation',
        'target_node': 'local-01', 'claim_id': 'SYNTHETIC_claim130', '_v8_commit_seq': 4300,
        'status': 'claimed', 'params': {'attestation_scope': 'research_profile_v1',
            'no_model_call': True, 'expected_worker_version': '1.1.23.130'}}
    profile.update(overlay_sha256='f'*64, actual_execution='MODEL_FREE_SOURCE_CHECK',
                   completion_policy=copy.deepcopy(r.COMPLETION), completion_policy_sha256=completion_sha)
    ev = {'task_id': task_id, 'node_id': 'local-01', 'status_ok': True,
        'attestation_scope': 'research_profile_v1', 'attestation': {
        'schema_version': 'qf_research_profile_preflight_v1', 'scope': 'research_profile_v1',
        'status_ok': True, 'no_model_call': True, 'model_calls': 0,
        'persistent_config_changed': False, 'credentials_read_or_copied': False,
        'model_process_started': False, 'agent_started': False, 'execution_authorization': False,
        'temporary_files_cleaned': True, 'target_behavior': 'NOT_RUN',
        'process_identity': {'account': 'SYSTEM', 'token_sid': 'S-1-5-18'},
        'helper_sha256': 'e'*64, 'profile_identity': profile}}
    f['preflight_raw'] = r.json_bytes(ev)
    index = {'task_id': task_id, 'node_id': 'local-01', '_v8_commit_seq': 4301,
        'evidence_type': 'deepseek_harness_attestation', 'stored_as': 'synthetic130.json',
        'content_sha256': r.sha(f['preflight_raw']), 'producer_attestation': {
            'attestation_status': 'VERIFIED', 'authenticated_scope': 'node_bound',
            'runtime_identity_match': True, 'node_id': 'local-01', 'conflicts': [],
            'lineage': {'task_id': task_id, 'claim_id': task['claim_id']},
            'runtime_identity': dict(worker, worker_version=worker['version']),
            'artifact_binding': {'hub_computed': True, 'bound': True,
                                 'artifact_sha256': r.sha(f['preflight_raw'])}}}
    f['preflight_history'] = {'tasks': [task, dict(task, status='completed', _v8_commit_seq=4302)],
                              'evidence_index': [index]}
    trust.update(preflight_evidence_sha256=r.sha(f['preflight_raw']),
                 preflight_evidence_commit_seq=4301, preflight_claim_id=task['claim_id'])
    # Synthetic source bytes are hash-pinned, never mistaken for target sources.
    for key in ('helper', 'guard', 'pins'):
        raw = ('SYNTHETIC_' + key).encode()
        f['reviewed_' + key + '_raw'] = raw
        old_hash = trust[key + '_sha256']; new_hash = r.sha(raw)
        trust[key + '_sha256'] = new_hash
        manifest['real_research_profile_guard'][key + '_sha256'] = new_hash
        for member in manifest['files']:
            if member['sha256'] == old_hash: member['sha256'] = new_hash
        if key == 'helper': ev['attestation']['helper_sha256'] = new_hash
        else: profile[key + '_sha256'] = new_hash
    f['manifest_raw'] = r.json_bytes(manifest)
    trust['formal_manifest_sha256'] = r.sha(f['manifest_raw'])
    worker['manifest_identity_hash'] = r.sha(r.compact(manifest, ascii=False))
    index['producer_attestation']['runtime_identity']['manifest_identity_hash'] = worker['manifest_identity_hash']
    f['preflight_raw'] = r.json_bytes(ev)
    index['content_sha256'] = r.sha(f['preflight_raw'])
    index['producer_attestation']['artifact_binding']['artifact_sha256'] = index['content_sha256']
    trust['preflight_evidence_sha256'] = index['content_sha256']
    f['fresh_state'] = {'active_root_sha256': r.ROOT_SHA, 'worker_idle': True, 'worker_identity': worker,
        'observed_at': NOW, 'canonical_head': 4302, 'repair3_exists': False,
        'active_policy': {'enabled': True, 'path': '11_packages/research_supply/' + r.OLD_ID + '/policy.json',
                          'sha256': r.OLD_SHA}, 'repair2_request_count': 1,
        'allocation_publications': [], 'active_research_tasks': [],
        'repair2_round_files': ['decision.json', 'request.json'],
        'allocation_round_counts': {r.ORIGINAL_ID: 1, r.ORIGINAL_ID + '-repair1': 1, r.OLD_ID: 1}}
    return f, trust


class Repair3Tests(unittest.TestCase):
    def setUp(self):
        self.f, self.trust = fixture()

    def run_candidate(self):
        raw = r.json_bytes(self.trust)
        return r.prepare(self.f, raw, r.sha(raw), NOW)

    def patch_ev(self, fn):
        ev = r.load(self.f['preflight_raw'])
        fn(ev)
        self.f['preflight_raw'] = r.json_bytes(ev)
        index = self.f['preflight_history']['evidence_index'][0]
        index['content_sha256'] = r.sha(self.f['preflight_raw'])
        index['producer_attestation']['artifact_binding']['artifact_sha256'] = index['content_sha256']

    def test_success_same_allocation_no_refund_preserves_usage_and_old_chain(self):
        before = copy.deepcopy(self.f)
        out = self.run_candidate()
        self.assertEqual(self.f, before)
        self.assertEqual(out['budget_remaining'], {'proposals': 3, 'economic': 4, 'worker_seconds': 8100})
        old = r.load(self.f['predecessor_raw'])
        new = out['policy']
        for k in set(old) - {'policy_id', 'worker_version', 'worker_identity', 'research_profile',
                            'budget', 'resource_bound', 'same_contract_repair'}:
            self.assertEqual(new[k], old[k])
        self.assertEqual(new['research_profile']['policy'], old['research_profile']['policy'])
        self.assertEqual(old['research_profile']['completion_policy']['reasoning_effort'], 'low')
        self.assertEqual(new['research_profile']['completion_policy'], r.COMPLETION)
        self.assertEqual(new['research_profile']['completion_policy_sha256'], self.trust['completion_policy_sha256'])
        self.assertIn('R5_RECEIVER', out['activation_precondition'])
        chain = new['same_contract_repair']
        self.assertEqual(chain['predecessor_repair_chain'], old['same_contract_repair'])
        self.assertEqual(chain['legacy_usage']['record'], r.load(self.f['decision_raw'])['source_reference']['usage'])
        self.assertEqual(chain['legacy_usage']['record']['completion_tokens'], 8192)
        self.assertEqual(chain['legacy_usage']['record']['usage_records'], 1)
        self.assertFalse(chain['reservation_refunded'])
        self.assertEqual(chain['allocation_total_reserved_proposals'], 3)
        self.assertEqual(out['status'], 'CANDIDATE_ONLY_NOT_ACTIVATED')

    def test_restart_replay_identical(self):
        self.assertEqual(r.json_bytes(self.run_candidate()), r.json_bytes(self.run_candidate()))

    def test_all_three_consumed_reservations_and_original_expiry_preserved(self):
        new = self.run_candidate()['policy']
        original = r.load(self.f['original_raw'])
        self.assertEqual(new['budget']['max_proposals'] + 3, original['budget']['max_proposals'])
        self.assertEqual(new['resource_bound']['maximum_reserved_worker_seconds'] + 900,
                         original['resource_bound']['maximum_reserved_worker_seconds'])
        self.assertEqual(new['expires_at'], original['expires_at'])
        self.assertEqual(new['same_contract_repair']['predecessor_failure_class'],
                         'MODEL_COMPLETION_FAILURE_NOT_ECONOMIC_REJECT')
        self.assertTrue(new['same_contract_repair']['legacy_usage']['record']['usage_attribution_errors'])
        for key in (r.ORIGINAL_ID, r.ORIGINAL_ID + '-repair1', r.OLD_ID):
            counts = self.f['fresh_state']['allocation_round_counts']
            counts[key] = 2
            with self.assertRaisesRegex(ValueError, 'reservation_inventory'):self.run_candidate()
            counts[key] = 1

    def test_completion_none_disabled_hash_preserves_required_insertion_order(self):
        self.assertEqual(list(r.COMPLETION), ['contract', 'reasoning_effort', 'response_format', 'thinking'])
        self.assertEqual(r.COMPLETION['reasoning_effort'], 'none')
        self.assertEqual(r.COMPLETION['thinking'], 'disabled')
        self.assertEqual(self.trust['completion_policy_sha256'],
                         r.sha(json.dumps(r.COMPLETION, separators=(',', ':')).encode()))
        self.trust['completion_policy']['thinking'] = 'enabled'
        with self.assertRaisesRegex(ValueError, 'completion_policy_binding'):self.run_candidate()

    def test_claim_task_params_cannot_diverge_from_frozen_request(self):
        claimed = next(row for row in self.f['failure_history']['tasks'] if row.get('status') == 'claimed')
        claimed['params']['prompt'] = 'wrong frozen input'
        with self.assertRaisesRegex(ValueError, 'canonical_request_binding'):self.run_candidate()

    def test_first_receipt_and_policy_custody_are_exact(self):
        for key in ('repair1_policy_raw', 'repair1_receipt_raw', 'repair2_receipt_raw'):
            before = self.f[key]; self.f[key] += b' '
            with self.subTest(key=key), self.assertRaises(ValueError):self.run_candidate()
            self.f[key] = before

    def test_exact_historical_bytes_required(self):
        for k in ('original_raw', 'predecessor_raw', 'failure_raw', 'request_raw', 'decision_raw'):
            with self.subTest(k=k):
                f = self.f[k]; self.f[k] += b' '
                with self.assertRaises(ValueError): self.run_candidate()
                self.f[k] = f

    def test_receipt_chain_and_settlement_required(self):
        for key, path, value in [('repair2_receipt_raw', 'reservation_refunded', True),
                                  ('repair2_receipt_raw', 'status', 'NOT_ACTIVATED')]:
            old = self.f[key]; obj = r.load(old); obj[path] = value; self.f[key] = r.json_bytes(obj)
            with self.assertRaisesRegex(ValueError, 'predecessor_receipt_bytes'): self.run_candidate()
            self.f[key] = old
        obj = r.load(self.f['settlement_raw']); obj['state']['status'] = 'PROGRAM_PUBLISHED'
        self.f['settlement_raw'] = r.json_bytes(obj)
        with self.assertRaisesRegex(ValueError, 'settlement_binding'): self.run_candidate()

    def test_same_raw_wrong_claim_or_runtime_fails(self):
        for change in ('claim', 'runtime', 'auth', 'binding'):
            self.f, self.trust = fixture()
            att = self.f['failure_history']['evidence_index'][0]['producer_attestation']
            if change == 'claim': att['lineage']['claim_id'] = 'old'
            if change == 'runtime': att['runtime_identity']['worker_version'] = '1.1.23.130'
            if change == 'auth': att['authenticated_scope'] = None
            if change == 'binding': att['artifact_binding']['hub_computed'] = False
            with self.subTest(change=change), self.assertRaises(ValueError): self.run_candidate()

    def test_new_claim_or_extra_result_blocks(self):
        hist = self.f['failure_history']
        hist['tasks'].append(dict(hist['tasks'][-1], status='claimed', _v8_commit_seq=4310))
        with self.assertRaisesRegex(ValueError, 'not_terminal'): self.run_candidate()
        self.f, self.trust = fixture()
        self.f['failure_history']['results'].append(copy.deepcopy(self.f['failure_history']['results'][0]))
        with self.assertRaisesRegex(ValueError, 'result_binding'): self.run_candidate()

    def test_publication_and_hidden_partial_intent_block(self):
        for key, val in [('allocation_publications', ['receipt']), ('active_research_tasks', ['task']),
                         ('repair2_request_count', 2), ('repair3_exists', True),
                         ('repair2_round_files', ['decision.json', 'publication.json', 'request.json']),
                         ('repair2_round_files', ['decision.json', 'request.json', 'publication.intent.json'])]:
            self.f, self.trust = fixture(); self.f['fresh_state'][key] = val
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'additional_round'): self.run_candidate()

    def test_fresh_state_identity_idle_and_age(self):
        for key, val in [('worker_idle', False), ('active_root_sha256', 'a'*64),
                         ('observed_at', '2026-09-19T23:52:00+00:00'),
                         ('observed_at', '2026-09-20T00:41:00+00:00')]:
            self.f, self.trust = fixture(); self.f['fresh_state'][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError): self.run_candidate()

    def test_expiry_no_extension(self):
        raw = r.json_bytes(self.trust)
        with self.assertRaisesRegex(ValueError, 'expired'):
            r.prepare(self.f, raw, r.sha(raw), '2026-09-26T20:41:29.012197+00:00')

    def test_expected_pins_are_external_not_producer_derived(self):
        raw = r.json_bytes(self.trust)
        with self.assertRaisesRegex(ValueError, 'main_trusted_input_bytes'):
            r.prepare(self.f, raw, '0'*64, NOW)
        self.patch_ev(lambda ev: ev['attestation'].update(helper_sha256='f'*64))
        with self.assertRaisesRegex(ValueError, 'helper_identity'): self.run_candidate()

    def test_formal_manifest_mutation_and_members(self):
        self.f['manifest_raw'] += b' '
        with self.assertRaisesRegex(ValueError, 'formal_manifest_bytes'): self.run_candidate()
        self.f, self.trust = fixture()
        manifest = r.load(self.f['manifest_raw']); manifest['files'].append(manifest['files'][0])
        self.f['manifest_raw'] = r.json_bytes(manifest)
        self.trust['formal_manifest_sha256'] = r.sha(self.f['manifest_raw'])
        self.trust['worker_identity']['manifest_identity_hash'] = r.sha(r.compact(manifest, ascii=False))
        with self.assertRaisesRegex(ValueError, 'duplicate_members'): self.run_candidate()

    def test_preflight_failed_inner_even_completed_outer(self):
        self.patch_ev(lambda ev: ev.update(status_ok=False))
        with self.assertRaisesRegex(ValueError, 'inner_failure'): self.run_candidate()

    def test_preflight_forbidden_effects_and_bool_zero(self):
        for key, val in [('model_calls', False), ('model_calls', 1), ('agent_started', True),
                         ('model_process_started', True), ('no_model_call', False),
                         ('credentials_read_or_copied', True), ('persistent_config_changed', True),
                         ('temporary_files_cleaned', False), ('execution_authorization', True)]:
            self.f, self.trust = fixture(); self.patch_ev(lambda ev: ev['attestation'].update({key: val}))
            with self.subTest(key=key), self.assertRaises(ValueError): self.run_candidate()

    def test_contradictory_completion_policy_fails_even_if_manifest_matches(self):
        for val in (None, dict(r.COMPLETION, reasoning_effort='high'), dict(r.COMPLETION, response_format='text')):
            self.f, self.trust = fixture()
            self.patch_ev(lambda ev: ev['attestation']['profile_identity'].update(completion_policy=val))
            with self.assertRaisesRegex(ValueError, 'observed_completion'): self.run_candidate()

    def test_whitelisted_preflight_has_honest_source_derived_completion(self):
        def remove(ev):
            p = ev['attestation']['profile_identity']
            del p['completion_policy']; del p['completion_policy_sha256']
        self.patch_ev(remove)
        self.trust['preflight_evidence_sha256'] = r.sha(self.f['preflight_raw'])
        out = self.run_candidate()['policy']['same_contract_repair']['proof']
        self.assertFalse(out['completion_policy_observed_in_preflight'])
        self.assertEqual(out['actual_completion_and_wire'], 'NOT_RUN')
        self.assertEqual(out['completion_semantics_basis'], 'SOURCE_DERIVED_MAIN_REVIEWED_HELPER_GUARD_MANIFEST')
        self.f['reviewed_guard_raw'] += b'changed'
        with self.assertRaisesRegex(ValueError, 'reviewed_source_bytes_guard'): self.run_candidate()

    def test_observed_completion_hash_and_tools_limit_fail_closed(self):
        for key, val in [('completion_policy_sha256', '0'*64), ('guard_sha256', '0'*64),
                         ('policy', {'tools': ['shell']})]:
            self.f, self.trust = fixture()
            self.patch_ev(lambda ev: ev['attestation']['profile_identity'].update({key: val}))
            with self.subTest(key=key), self.assertRaises(ValueError): self.run_candidate()

    def test_preflight_task_scope_authentication_and_commit_order(self):
        self.f['preflight_history']['tasks'][-1]['params']['no_model_call'] = False
        with self.assertRaisesRegex(ValueError, 'request_scope'): self.run_candidate()
        self.f, self.trust = fixture()
        self.f['preflight_history']['tasks'][0]['_v8_commit_seq'] = 4301
        with self.assertRaisesRegex(ValueError, 'commit_order'): self.run_candidate()

    def test_preflight_hash_path_and_conflicting_replay(self):
        for mutation in ('raw', 'path', 'conflict', 'claim'):
            self.f, self.trust = fixture()
            index = self.f['preflight_history']['evidence_index'][0]
            if mutation == 'raw': self.f['preflight_raw'] += b' '
            if mutation == 'path': index['stored_as'] = '../outside.json'
            if mutation == 'conflict':
                self.f['preflight_history']['evidence_index'].append(dict(index, content_sha256='0'*64))
            if mutation == 'claim': index['producer_attestation']['lineage']['claim_id'] = 'old'
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): self.run_candidate()

    def test_duplicate_json_keys_and_nonfinite_fail(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'[]'):
            with self.assertRaises(ValueError): r.load(raw)

    def test_import_and_prepare_do_not_write_or_execute(self):
        import ast
        tree = ast.parse((B/'repair3.py').read_text())
        imports = {n.name for node in ast.walk(tree) if isinstance(node, ast.Import) for n in node.names}
        self.assertEqual(imports, {'copy', 'hashlib', 'json', 're'})
        calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute)}
        self.assertFalse(calls & {'write_bytes', 'write_text', 'unlink', 'run', 'Popen'})
        replacements = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute) and node.func.attr == 'replace']
        self.assertEqual(len(replacements), 1)
        self.assertEqual(ast.unparse(replacements[0]), "text.replace('Z', '+00:00')")


if __name__ == '__main__':
    unittest.main(verbosity=2)
