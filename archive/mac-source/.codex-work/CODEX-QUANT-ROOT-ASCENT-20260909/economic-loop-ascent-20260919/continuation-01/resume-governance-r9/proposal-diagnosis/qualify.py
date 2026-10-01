"""Run local tests and retain Builder-only receipts under this directory."""
import io
import json
from pathlib import Path
import sys
import unittest

import test_proposal_guidance as tests
from audit_history import HERE, C, FRESH, sha, write
from proposal_guidance import CONTRACT, typed_dsl_guidance_v4


def main():
    history = json.loads((HERE / 'HISTORY.json').read_bytes())
    _, template, _, _ = tests.fixture_inputs.inputs()
    paths = {Path(x['path']) for x in history['archive_files']}
    paths.update(Path(x['policy_path']) for x in history['attempts'])
    paths.update(Path(x['path']) for x in template.values())
    paths.update(FRESH.joinpath('10_scripts').glob('*.py'))
    paths.update(HERE.joinpath('preimage').glob('*.py'))
    paths.update(HERE.joinpath('fixtures').glob('*.json'))
    paths.update(Path(x) for x in [tests.materializer.__file__, tests.dsl.__file__, tests.supply.__file__,
                                 tests.projection.__file__, tests.feasibility.__file__])
    paths.update(C / x for x in [
        'STAGE_RETURN.md', 'prepare_supply_inputs.py',
        'proposal-feasibility-r8-final/HANDOFF.md', 'proposal-feasibility-r8-final/ACTUAL_PROPOSAL_PROOF.json',
        'grammar-r6/preimage/artifact_rebind_template.py', 'supply-materializer/fixture_inputs.py',
        'worker-publication/targets/v130/stage-v130/local_worker_client.py',
        'worker-publication/targets/v130/stage-v130/deepseek_harness_canary.py'])
    pins = [{'path': str(p), 'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size} for p in sorted(paths)]
    for entry in history['archive_files']:
        if sha(Path(entry['path']).read_bytes()) != entry['sha256']:
            raise ValueError('archive_changed_since_audit')
    log = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    unchanged = all(sha(Path(x['path']).read_bytes()) == x['sha256'] for x in pins)
    case = tests.actual('-repair4-idea-02')
    request, policy = case['request'], tests.copy.deepcopy(case['policy'])
    policy['prompt_contract'] = CONTRACT
    new_prefix = typed_dsl_guidance_v4(tests.supply.typed_dsl_guidance_v2())
    task = tests.projection.build_material_request(policy, request['sequence'], request['context'],
                request['task']['params']['input_artifact']['observations'][:1], new_prefix)
    transport = tests.projection.request_transport_proof(task)
    suffix = 'optimized' if sys.flags.optimize else 'normal'
    receipt = {'classification': 'BUILDER_LOCAL_QUALIFICATION_NOT_ACCEPTANCE',
               'python': sys.version, 'executable': sys.executable, 'optimized': sys.flags.optimize,
               'pandas': tests.pd.__version__, 'numpy': tests.np.__version__,
               'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
               'skips': len(result.skipped), 'success': result.wasSuccessful() and unchanged,
               'inputs_unchanged_before_after': unchanged, 'input_pins': pins,
               'guidance_path': str(HERE / 'proposal_guidance.py'),
               'guidance_sha256': sha((HERE / 'proposal_guidance.py').read_bytes()),
               'prefix_sha256': sha(new_prefix.encode()), 'prefix_characters': len(new_prefix),
               'historical_material_preview_only': transport,
               'transport_warning': 'Not Main new-governance composition; recheck complete cross-policy feedback. Existing limits unchanged.',
               'worker_parity_scope': 'Captured payload method and emitted strategy run locally; no native Windows/Freqtrade/backtest claim',
               'new_model_calls': 0, 'new_economic_executions': 0, 'production_writes': 0,
               'protected_oos': False, 'allocation_changes': False, 'acceptance': False,
               'test_log': log.getvalue()}
    write('QUALIFICATION.' + suffix + '.json', receipt)
    print(json.dumps({k: receipt[k] for k in ('tests_run', 'failures', 'errors', 'skips', 'success',
                     'inputs_unchanged_before_after', 'guidance_sha256', 'prefix_characters',
                     'historical_material_preview_only')}, indent=2))
    if not receipt['success']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
