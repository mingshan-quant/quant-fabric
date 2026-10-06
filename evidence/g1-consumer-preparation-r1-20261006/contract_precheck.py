"""Offline contract inspection through pinned existing consumer functions.

No issuance, reservation, runtime migration, Worker, Provider or strategy execution.
A limited syntax/semantics result never proves history coverage or acceptance.
"""
import argparse
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import sys

SCHEMA = 'quant-fabric/offline-proposal-contract-precheck/1'
CLOSURE_SHA = '8fd0fb8ea32c9f4b78330b153fc7d46ccc106e29cfb1e58e8cff276734ad8557'
MAX_INPUT_BYTES = 2 * 1024 * 1024


def need(ok, reason):
    if not ok:
        raise ValueError('contract_precheck:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def parse(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            need(k not in out, 'DUPLICATE_JSON_KEY')
            out[k] = v
        return out
    def invalid(_):
        raise ValueError('contract_precheck:NONFINITE_JSON')
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def closure(path):
    p = Path(path)
    need(p.is_absolute() and p.resolve(strict=True) == p, 'CLOSURE_PATH')
    raw = p.read_bytes()
    need(sha(raw) == CLOSURE_SHA, 'CLOSURE_PIN')
    spec = importlib.util.spec_from_loader('_fixed_material_r2_closure', loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(p), 'exec'), module.__dict__)
    return module


def inspect_contract(helper, source_map, candidate, inputs, priors):
    """Data-only caller; current consumer guards retained verbatim, not replaced."""
    result = dict(schema=SCHEMA, outcome='NOT_RUN', runtime_acceptance=False,
                  formal_claim=False, financial_admission='HELD_UNCHANGED',
                  research_result=False, provider_or_worker_calls=0,
                  history_coverage='SUPPLIED_RECORDS_ONLY_NOT_VERIFIED_COMPLETE',
                  protected_outcomes_evaluated=False)
    expected_error = None
    try:
        need(type(inputs) is dict and set(inputs) == {'params', 'manifest', 'limits', 'feature_scope'}, 'VALIDATOR_INPUTS')
        need(type(priors) is list and len(priors) <= 128, 'PRIOR_BOUND')
        with helper.pure_closure(source_map) as (loaded, receipts, _):
            result['sources'] = receipts
            interface = loaded['research_proposal_interface']
            dsl = loaded['deterministic_hypothesis_dsl']
            base = loaded['research_development_supply_contract']
            # These exact source functions are pure; selected AST contains no
            # governance/Registry/read_reference/normalization admission imports.
            source = Path(source_map['research_development_supply_contract.py'])
            raw = source.read_bytes()
            need(sha(raw) == helper.PINS[source.name], 'IDENTITY_SOURCE_PIN')
            functions, proof = helper.selected_module('_contract_identity', source, raw,
                {'semantic_dsl', 'validate_proposal_feature_scope', 'typed_dsl_guidance_v2'},
                {**base.__dict__, 'copy': copy, 'json': json, 'math': helper.math})
            expected_error = interface.InterfaceDrift
            value = interface.strict_validate(copy.deepcopy(candidate), dsl,
                inputs['params'], inputs['manifest'], inputs['limits'])
            functions.validate_proposal_feature_scope(value, inputs['feature_scope'])
            identity = base.digest(functions.semantic_dsl(value))
            prior_keys = [base.digest(functions.semantic_dsl(dsl.validate_execution_contract(v))) for v in priors]
            need(identity not in prior_keys, 'DUPLICATE_EXECUTABLE_SEMANTICS')
            rendered = dsl.render_strategy_source('QFOfflineContractInspection', value)
            # Syntax check only; do not import generated numpy/pandas/Freqtrade.
            compile(rendered, '<OFFLINE_GENERATED_STRATEGY_NOT_EXECUTED>', 'exec')
            result.update(outcome='CONTRACT_VALID_LIMITED', execution_key=identity,
                candidate_object_sha256=base.digest(candidate), normalized_contract_sha256=base.digest(value),
                rendered_source_sha256=sha(rendered.encode()), rendered_source_bytes=len(rendered.encode()),
                prior_contract_count=len(priors), identity_function=proof,
                consumer_functions=['research_proposal_interface.strict_validate',
                    'research_development_materializer._validate_dsl',
                    'research_development_supply_contract.validate_proposal_feature_scope',
                    'research_development_supply_contract.semantic_dsl',
                    'deterministic_hypothesis_dsl.render_strategy_source'])
    except Exception as error:
        if isinstance(error, (ValueError, KeyError, TypeError, OSError, SyntaxError, OverflowError)) or (
                expected_error is not None and type(error) is expected_error):
            result.update(outcome='REJECTED', reason=str(error), error_class=type(error).__name__)
        else:
            result.update(outcome='FAILED_CLOSED_PROGRAM_ERROR', reason='UNEXPECTED_PROGRAM_ERROR', error_class=type(error).__name__)
    return result


def run(root, helper_path, source_map, job):
    root = Path(root)
    need(root.is_absolute() and root.resolve(strict=True) == root, 'DATA_ROOT')
    need(type(job) is dict and set(job) == {'schema', 'candidate', 'validator_inputs', 'prior_contracts'}
         and job['schema'] == SCHEMA and type(job['prior_contracts']) is list
         and len(job['prior_contracts']) <= 128, 'JOB_SHAPE')
    read = {}
    total = 0
    def bound(ref):
        nonlocal total
        need(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'INPUT_REFERENCE')
        name = ref['path']
        need(type(name) is str and type(ref['sha256']) is str, 'INPUT_REFERENCE_TYPES')
        rel = PurePosixPath(name)
        need(not rel.is_absolute() and str(rel) == name and '..' not in rel.parts
             and '\\' not in name and all(ord(c) >= 32 for c in name), 'INPUT_PATH')
        p = root / name
        need(p.resolve(strict=True) == p and p.is_file(), 'INPUT_SYMLINK_OR_MISSING')
        need(p.stat().st_size <= MAX_INPUT_BYTES, 'INPUT_SIZE')
        raw = p.read_bytes()
        need(sha(raw) == ref['sha256'], 'INPUT_PIN')
        if name not in read:
            total += len(raw)
            need(total <= MAX_INPUT_BYTES, 'INPUT_TOTAL_SIZE')
            read[name] = (p, raw)
        else:
            need(read[name][1] == raw, 'INPUT_CHANGED')
        return parse(raw)
    candidate = bound(job['candidate'])
    inputs = bound(job['validator_inputs'])
    priors = [bound(ref) for ref in job['prior_contracts']]
    result = inspect_contract(closure(helper_path), source_map, candidate, inputs, priors)
    for p, raw in read.values():
        need(p.read_bytes() == raw, 'INPUT_CHANGED_DURING_PRECHECK')
    result['inputs'] = [{'path': n, 'size_bytes': len(raw), 'sha256': sha(raw)} for n, (_, raw) in read.items()]
    result['input_total_bytes'] = total
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True)
    parser.add_argument('--closure-source', required=True)
    parser.add_argument('--source-map', required=True)
    parser.add_argument('--job', required=True)
    args = parser.parse_args(argv)
    try:
        # Operator supplied local source map/job; referenced data are hash-bound.
        result = run(args.data_root, args.closure_source,
                     parse(Path(args.source_map).read_bytes()), parse(Path(args.job).read_bytes()))
    except Exception as error:
        result = dict(schema=SCHEMA, outcome='REJECTED', reason=type(error).__name__,
                      runtime_acceptance=False, formal_claim=False, provider_or_worker_calls=0)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result['outcome'] == 'CONTRACT_VALID_LIMITED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
