"""Bounded preparation counterexamples; no Hub imports, network or execution."""
import hashlib
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
CAPTURES = Path('/workspace/source24-publication-diagnostic-20261003/runtime-v4-continuation-readonly/execution-inputs.json')


def check(proposal, plan, capability, deployment, migration, migration_sha):
    if proposal['state'] != 'UNSIGNED_PREPARATION_NOT_A_RUNTIME_MANIFEST':
        raise ValueError('preparation_state')
    if proposal['replacement_source_pins'] != deployment['replacement_source_pins'] or len(proposal['replacement_source_pins']) != 24:
        raise ValueError('exact_deployed_24')
    if proposal['consumer_migration_scope'] != migration['scope'] or proposal['migration_acceptance'] != migration['acceptance']:
        raise ValueError('actual_migration_binding')
    parent = plan['source_authentication_input']['manifest_path'].rsplit('/transport-qualified-r2/', 1)[0]
    expected_deployment = {'path': parent + '/transport-qualified-r1/accepted/deployment.json', 'sha256': '9303d6ad16a459748fb679d05ef5f822cfe20172af500d11f3904210e02c2240'}
    if proposal['deployment'] != expected_deployment:
        raise ValueError('actual_deployment_binding')
    if migration_sha != deployment['migration']['sha256']:
        raise ValueError('actual_migration_bytes')
    scope_sha = hashlib.sha256((json.dumps(migration['scope'], ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()).hexdigest()
    if scope_sha != plan['scope_sha256'] or scope_sha != deployment['scope_sha256']:
        raise ValueError('actual_scope_binding')
    if any(proposal[k] is not None for k in ('runtime_qualified', 'initial_transport_admission_enabled')):
        raise ValueError('future_qualification_unknown')
    if any(v is not None for v in proposal['unknown_live_inputs'].values()):
        raise ValueError('no_fabricated_live_inputs')
    if proposal['runtime_proof'] != {'path': None, 'sha256': None, 'status': 'UNKNOWN_NOT_RUN'}:
        raise ValueError('no_manufactured_runtime_proof')
    if not plan['factory']['actual_hub_path'].endswith('grammar-propagation-r4/loader-integration-r1/installed_sources34.py') or '/transport-initial-r12/loader-' in plan['factory']['actual_hub_path']:
        raise ValueError('reuse_actual_accepted_loader')
    if plan['stage_boundary']['runtime_proof_claim_allowed_now'] is not False:
        raise ValueError('fixture_not_runtime_proof')
    if capability['GitHub_bridge']['Hermes_review_dispatch'] is not False:
        raise ValueError('custody_not_governance_intake')
    if any(proposal['no_effects'].values()) or proposal['new_allocation'] is not False or proposal['economic_allocation'] is not False:
        raise ValueError('no_execution_or_allocation')


class PreparationCounterexamples(unittest.TestCase):
    def setUp(self):
        self.proposal = json.loads((HERE / 'runtime-manifest.proposal.json').read_text())
        self.plan = json.loads((HERE / 'no-dispatch-check-plan.json').read_text())
        self.cap = json.loads((HERE / 'receiver-capability.json').read_text())
        rows = {r['key']: r for r in json.loads(CAPTURES.read_text())}
        self.deployment = json.loads(rows['execution-deployment.json']['content'])
        raw = rows['execution-consumer_migration.json']['content'].encode()
        self.migration = json.loads(raw)
        self.migration_sha = hashlib.sha256(raw).hexdigest()

    def validate(self):
        check(self.proposal, self.plan, self.cap, self.deployment, self.migration, self.migration_sha)

    def test_fixed_preparation_matches_actual_inputs(self):
        self.validate()

    def test_synthetic_qualification_cannot_be_promoted(self):
        self.proposal['runtime_qualified'] = True
        with self.assertRaisesRegex(ValueError, 'future_qualification_unknown'): self.validate()

    def test_synthetic_root_cannot_fill_live_unknown(self):
        self.proposal['unknown_live_inputs']['current_root_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'no_fabricated_live_inputs'): self.validate()

    def test_pin_drift_rejected(self):
        self.proposal['replacement_source_pins']['research_supply_migration.py'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'exact_deployed_24'): self.validate()

    def test_wrong_deployment_rejected(self):
        self.proposal['deployment']['path'] = 'transport-qualified-r2/accepted/deployment.json'
        with self.assertRaisesRegex(ValueError, 'actual_deployment_binding'): self.validate()

    def test_fixture_pass_cannot_be_runtime_proof(self):
        self.proposal['runtime_proof']['status'] = 'SOURCE24_V2_INTERFACE_PASS_NO_DISPATCH'
        with self.assertRaisesRegex(ValueError, 'no_manufactured_runtime_proof'): self.validate()

    def test_old_guessed_loader_mapping_rejected(self):
        self.plan['factory']['actual_hub_path'] = 'transport-initial-r12/loader-reentry-r2/installed_sources34.py'
        with self.assertRaisesRegex(ValueError, 'reuse_actual_accepted_loader'): self.validate()

    def test_custody_ack_cannot_be_governance_dispatch(self):
        self.cap['GitHub_bridge']['Hermes_review_dispatch'] = True
        with self.assertRaisesRegex(ValueError, 'custody_not_governance_intake'): self.validate()


if __name__ == '__main__':
    unittest.main(verbosity=2)
