"""Pinned, model-free R8 recovery finding. No production reads or writes."""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
INPUTS = {
    'research_development_supply.py': (
        'proposal-feasibility-r8/candidate/research_development_supply.py',
        'd3c77202b9a2fc7cc5aa0393425265eb349448d7d9ceac72e8a260afa02859af'),
    'research_development_supply_contract.py': (
        'proposal-feasibility-r8/candidate/research_development_supply_contract.py',
        '080f5a6f89ddd6d55b34fb4b64f374c7021ab6a367540062d6e5d906a463cbd0'),
    'research_proposal_feasibility.py': (
        'proposal-feasibility-r8/candidate/research_proposal_feasibility.py',
        '56610023918b357d1560159cafdc07f24ec5975d11e9e704412e47582fd08143'),
    'research_development_publication.py': (
        'supply-repair-r3/candidate/research_development_publication.py',
        'e13526dd08ad389c1b28bd3b1d64de16c69f1d65b10d4473caab56974d6cd0be'),
    'test_publication.py': (
        'supply-repair-r3/existing-tests/test_publication.py',
        'ec0f47fb81c2dc96bfffbddd771382e59bed2cd52df1f844295a9ba9d93b7ee2'),
    'deterministic_hypothesis_dsl.py': (
        'grammar-r6/preimage/deterministic_hypothesis_dsl.py',
        '197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495'),
    'actual-model-response.json': (
        'proposal-feasibility-r8/fixtures/actual-model-response.json',
        '171d9c960675309627c5e03f184673bbca5df2fdfacb959485feb5c6ad0e7c97'),
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def immutable(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == raw, 'existing_evidence_conflict:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    exec(compile(path.read_bytes(), str(path), 'exec'), mod.__dict__)
    return mod


def run(capture):
    custody = {}
    for name, (relative, expected) in INPUTS.items():
        target = HERE / 'inputs' / name
        if capture and not target.exists():
            raw = (C / relative).read_bytes()
            require(sha(raw) == expected, 'source_pin_changed:' + relative)
            immutable(target, raw)
        require(sha(target.read_bytes()) == expected, 'snapshot_pin_mismatch:' + name)
        custody[name] = {'source_absolute': str(C / relative),
                         'snapshot_absolute': str(target), 'sha256': expected}

    guard = module('research_proposal_feasibility', HERE / 'inputs/research_proposal_feasibility.py')
    contract = module('research_development_supply_contract', HERE / 'inputs/research_development_supply_contract.py')
    module('research_development_supply', HERE / 'inputs/research_development_supply.py')
    module('research_development_publication', HERE / 'inputs/research_development_publication.py')
    dsl = module('deterministic_hypothesis_dsl', HERE / 'inputs/deterministic_hypothesis_dsl.py')
    fixture = module('r8_publisher_fixture', HERE / 'inputs/test_publication.py')

    tree = ast.parse((HERE / 'inputs/research_development_supply.py').read_text())
    observer = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'observer_candidate')
    bypasses = [n.lineno for n in ast.walk(observer) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name) and n.func.id == 'normalize_proposal'
                and any(k.arg == 'entry_feasibility' and isinstance(k.value, ast.Constant)
                        and k.value.value is False for k in n.keywords)]
    require(bypasses == [461], 'pinned_receiver_bypass_location_changed')
    source_lines = (HERE / 'inputs/research_development_supply.py').read_text().splitlines()
    require("('publication.json','publication-intent.json')" in source_lines[445], 'intent_selector_changed')

    model = json.loads((HERE / 'inputs/actual-model-response.json').read_bytes())
    rejected = False
    try:
        contract.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
    except guard.ImpossibleEntries:
        rejected = True
    require(rejected, 'actual_response_not_rejected_by_default')
    normalized = contract.normalize_proposal(model, prior_keys=set(),
        validate_dsl=dsl.validate_execution_contract, entry_feasibility=False)
    require(normalized['abstain'] is False, 'bypass_did_not_normalize')

    # The existing publication fixture supplies synthetic package/controller
    # inputs. The real transaction executes only under a temporary root.
    with tempfile.TemporaryDirectory(prefix='r8-intent-repro-') as temp:
        fixture.HERE = Path(temp)
        case = fixture.PublicationFixture()
        case.setUp()
        try:
            def stop_before_validation(*args):
                raise ValueError('injected_stop_before_validation')
            try:
                case.publish(stop_before_validation)
            except ValueError as error:
                require(str(error) == 'injected_stop_before_validation', 'unexpected_failure')
            before = {
                'intent_exists': (case.directory / 'publication-intent.json').exists(),
                'publication_receipt_exists': (case.directory / 'publication.json').exists(),
                'prevalidation_exists': (case.directory / 'prepublication-validation.json').exists(),
                'registry_is_preimage': case.reg.read_bytes() == case.before,
            }
            require(before == {'intent_exists': True, 'publication_receipt_exists': False,
                               'prevalidation_exists': False, 'registry_is_preimage': True},
                    'fixture_not_intent_only')
            receipt = case.publish()
            after = {'status': receipt['status'], 'registry_changed': case.reg.read_bytes() != case.before,
                     'new_validation_calls': list(case.proof_calls),
                     'receipt_exists': (case.directory / 'publication.json').exists()}
            require(after == {'status': 'PUBLISHED', 'registry_changed': True,
                              'new_validation_calls': ['new'], 'receipt_exists': True},
                    'intent_only_recovery_did_not_publish')
        finally:
            case.doCleanups()

    return {
        'schema_version': 'r8_challenger_intent_recovery_finding_v1',
        'fact_cutoff': datetime.now(timezone.utc).isoformat(), 'cwd': str(Path.cwd()),
        'status': 'HIGH_REPRODUCED', 'formal_acceptance': False,
        'finding': 'Intent-only pre-CAS recovery disables the new feasibility gate before verified publication.',
        'inputs': custody, 'script_sha256': sha(Path(__file__).read_bytes()),
        'receiver_selector_lines': [445, 446], 'receiver_bypass_line': bypasses[0],
        'publisher_api': {
            'source_absolute': custody['research_development_publication.py']['source_absolute'],
            'entrypoint': 'publish_program(root,policy,request,proposal,evidence,directory)',
            'transaction': 'publish_transaction(root,directory,request,package,controller,producer,validate=validate_published)',
            'receipt_checker': 'checked_publication_plan(directory,request,active_ref)',
            'current_registry_checker': 'checked_current_publication(root,active_ref)',
        },
        'normalizer_repro': {'actual_response_default_rejected': rejected,
                            'same_response_bypass_structurally_accepted': True},
        'isolated_publisher_repro': {'before': before, 'after': after},
        'scope_limit': 'Component behavior reproduction plus exact receiver call-path inspection; not a live end-to-end publication of the actual proposal. Other materializer gates can reject it.',
        'existing_receipt_note': 'The older RESULT.json remains unchanged and binds earlier candidate bytes.',
        'resolution_options': [
            'Require verified existing publication or validated post-CAS identity before bypass.',
            'Main may separately govern exact pre-rollout intent enrollment; file presence alone is not enrollment proof.',
        ],
        'production_writes': 0, 'model_calls': 0, 'economic_dispatches': 0,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--capture', action='store_true', help='Capture only exact pinned local source bytes.')
    parser.add_argument('--output', choices=['RESULT.json', 'RESULT-optimized.json'])
    args = parser.parse_args()
    result = run(args.capture)
    raw = (json.dumps(result, sort_keys=True, indent=2) + '\n').encode()
    if args.output:
        immutable(HERE / args.output, raw)
    print(raw.decode(), end='')
