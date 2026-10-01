import copy
import json
from pathlib import Path
import tempfile
import unittest

import strategy_compatibility as c
import freeze_strategy_successor as builder

HERE = Path(__file__).resolve().parent
MISSION = HERE.parent
SNAPSHOT = json.loads((HERE / 'live_frozen_snapshot.json').read_text())
RAW = (MISSION / 'research/v104_carry_r1_evidence.json').read_bytes()


def document(relative):
    return json.loads(SNAPSHOT['files'][relative]['text'])


class CompatibilityTests(unittest.TestCase):
    def test_exact_failure_and_anti_outcome_mutations(self):
        self.assertTrue(c.legacy_indicator_failure(RAW))
        for key, value in (('status_ok', True), ('task_id', 'other'), ('backtest_result_file', 'export.zip')):
            ev = json.loads(RAW); ev[key] = value
            self.assertFalse(c.legacy_indicator_failure(json.dumps(ev).encode()))
        ev = json.loads(RAW); ev['structured_backtest_result']['total_trades'] = 0
        self.assertFalse(c.legacy_indicator_failure(json.dumps(ev).encode()))
        self.assertFalse(c.legacy_indicator_failure(RAW + b' '))

    def test_ast_proof_rejects_every_nonunit_strategy_change(self):
        before = (HERE / 'preimage/FundingCarryTemplate.py').read_text()
        after = (MISSION / 'research/FundingCarryTemplate.py').read_text()
        self.assertEqual(c.normalization_proof(before, after)['changed_assignments'], ['funding.date', 'data.date'])
        for old, new in (('HOLD_HOURS = 168', 'HOLD_HOURS = 336'), ('0.002', '0.001'),
                         ('direction="backward"', 'direction="forward"'), ('hours=7', 'hours=8'),
                         ('datetime64[ns, UTC]', 'datetime64[us, UTC]'), ('.shift(1)', '.shift(0)')):
            with self.subTest(change=old), self.assertRaises(ValueError):
                c.normalization_proof(before, after.replace(old, new))

    def test_guard_requires_custody_complete_history_and_unused_successor(self):
        task = document('11_packages/research_programs/' + c.V5 + '/carry.task.json')
        claim = copy.deepcopy(task); claim.update(claim_id='synthetic-claim', _v8_commit_seq=2)
        latest = copy.deepcopy(task); latest['status'] = 'failed'
        identity = claim['params']['require_cashflow_worker_identity']
        runtime = {k: v for k, v in identity.items() if k != 'version'}
        runtime['worker_version'] = identity['version']
        index = {'task_id': c.FAILED_TASK, 'evidence_type': 'freqtrade_min_backtest', 'content_sha256': c.FAILURE_SHA,
            'kernel_commit_seq': 3, 'producer_attestation': {'attestation_status': 'VERIFIED',
            'authenticated_scope': 'node_bound', 'runtime_identity_match': True, 'conflicts': [],
            'runtime_identity': runtime, 'lineage': {'task_id': c.FAILED_TASK, 'claim_id': 'synthetic-claim'}}}
        args = [RAW, index, claim, latest, [index], []]
        self.assertFalse(c.replay_guard(*args, history_complete=True)['dispatch_authorized'])
        with self.assertRaises(ValueError): c.replay_guard(*args)
        for extra in ({'task_id': c.FAILED_TASK, 'content_sha256': 'a' * 64},
                      {'task_id': 'other-semantic-carry', 'content_sha256': c.FAILURE_SHA}):
            with self.assertRaises(ValueError): c.replay_guard(*args[:4], [index, extra], [], history_complete=True)
        with self.assertRaises(ValueError): c.replay_guard(*args[:5], [{'status': 'pending'}], history_complete=True)
        for mutate in ('status', 'attestation', 'sequence', 'worker'):
            altered = copy.deepcopy(args)
            if mutate == 'status': altered[3]['status'] = 'completed'
            elif mutate == 'attestation': altered[1]['producer_attestation']['runtime_identity_match'] = False
            elif mutate == 'sequence': altered[1]['kernel_commit_seq'] = 1
            else: altered[1]['producer_attestation']['runtime_identity']['source_hash'] = 'wrong'
            with self.assertRaises(ValueError): c.replay_guard(*altered, history_complete=True)

    def test_frozen_v5_to_v6_all_four_tasks_idempotent_and_exact_intent(self):
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            root = Path(directory)
            for relative, record in SNAPSHOT['files'].items():
                path = root / relative; path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(record['text'])

            def metadata(cid, path, contract_sha, old):
                result = copy.deepcopy(old['params']['deterministic_validator_metadata'])
                result.update(candidate_id=cid, strategy_contract_sha256=contract_sha)
                result.pop('execution_contract_sha256')
                result['execution_contract_sha256'] = c.digest(result)
                return result

            def artifact(binding, old):
                spec = copy.deepcopy(old['params']['research_input_artifact'])
                spec.update(artifact_id=binding['artifact_id'], binding_id=binding['binding_id'],
                    research_identity=binding['research_identity'], research_identity_sha256=c.digest(binding['research_identity']))
                for key in ('bundle_sha256', 'manifest_sha256', 'material_signature_sha256'):
                    spec[key] = c.digest({'SYNTHETIC_PUBLICATION_NOT_PRODUCTION': binding, 'field': key})
                return spec

            first = builder.build(root, RAW, metadata, artifact)
            self.assertEqual(first, builder.build(root, RAW, metadata, artifact))
            self.assertEqual(first['frozen_trials'], 4)
            parent = document('11_packages/research_programs/' + c.V5 + '/program.json')
            successor = json.loads((root / '11_packages/research_programs' / c.V6 / 'program.json').read_text())
            for key in ('budget', 'cost_model', 'selection_protocol', 'success_criteria', 'expires_at'):
                self.assertEqual(parent[key], successor[key])
            for prior, trial in zip(parent['trials'], successor['trials']):
                self.assertEqual(prior['research_identity'], trial['research_identity'])
                old = json.loads((root / prior['task_payload_path']).read_text())
                new = json.loads((root / trial['task_payload_path']).read_text())
                old_c = json.loads((root / prior['strategy_contract_path']).read_text())
                new_c = json.loads((root / trial['strategy_contract_path']).read_text())
                self.assertFalse(c.prove_intent(old, new, old_c, new_c)['conceptual_identity_changed'])
                for key, value in (('fee', 0), ('timerange', '20260101-20260701'), ('parameter_set', {'holding_hours': 8}),
                                   ('require_cashflow_worker_identity', {}), ('success_gates', {'minimum_trades': 0})):
                    bad = copy.deepcopy(new); bad['params'][key] = value
                    with self.subTest(trial=trial['trial_id'], key=key), self.assertRaises(ValueError):
                        c.prove_intent(old, bad, old_c, new_c)
                bad = copy.deepcopy(new); bad['params']['research_input_artifact']['source_hashes']['funding'] = 'x'
                with self.assertRaises(ValueError): c.prove_intent(old, bad, old_c, new_c)
            builder.verified_inputs(root)
            changed = root / '11_packages/research_programs' / c.V6 / 'carry.task.json'
            changed.write_text('{}')
            with self.assertRaisesRegex(ValueError, 'immutable_successor_collision'):
                builder.build(root, RAW, metadata, artifact)


if __name__ == '__main__':
    unittest.main()
