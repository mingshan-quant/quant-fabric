"""Pure candidate gates; caller verifies canonical custody, review and atomic admission."""
import copy
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import re
import zipfile

from legacy_runtime_compatibility import digest, valid_identity

CHANGE_CLASS = 'FUTURE_INITIAL_BALANCE_EXECUTION_BINDING_CORRECTION'
ORIGINAL_TASK = 'root-ascent-20260909-carry-001-r1-compat1'
WORKER107 = dict(version='1.1.23.107',
    source_hash='2748c30830019efb05237a1dc3ebc131084e966ed1b04ec1d7113b2419639309',
    package_hash='cb43ff6bee54675c9128e835a8a5c00a24f8ebef9b84dfe8b30beff8be26a6be',
    manifest_identity_hash='f06d599c20726b9b5e02d20b6c39f55e8498a7aad1eb3af48152317f2f2f4c19')
RELEASE_RECEIPT_SHA256 = '7215b77123d1a18c1cf06d59e11aa84a784ecfb3fe441df108b8fd2367e50a41'
CONTEXT_KEYS = {'schema', 'program_sha256', 'prospective_task_sha256',
    'canonical_state_sha256', 'observed_at', 'history_complete', 'existing_task_ids',
    'original_execution', 'hermes_review'}
ORIGINAL_KEYS = {'task_id', 'params_sha256', 'worker_identity', 'requested_initial_balance',
    'native_starting_balance', 'settings_evidence_sha256', 'archive_sha256', 'archive_custody_verified'}
REVIEW_KEYS = {'status', 'consumer', 'review_sha256', 'archive_sha256',
    'settings_evidence_sha256', 'decision', 'native_balance_mismatch_acknowledged',
    'original_followup_eligibility'}


def require(condition, code):
    if not condition:
        raise ValueError(code)


def hash_value(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def number(value):
    require(not isinstance(value, bool) and isinstance(value, (str, int, float, Decimal)),
            'balance_number_required')
    try:
        result = Decimal(str(value))
    except (ValueError, InvalidOperation):
        raise ValueError('balance_number_invalid') from None
    require(result.is_finite() and result > 0, 'balance_positive_finite_required')
    return result


def trusted_context(context, trusted_sha256):
    require(isinstance(context, dict) and hash_value(trusted_sha256), 'trusted_context_required')
    require(digest(context) == trusted_sha256, 'trusted_context_hash_mismatch')


def review_route(context):
    """A route decision is not an execution authorization or economic acceptance."""
    original, review = context['original_execution'], context['hermes_review']
    if original['archive_custody_verified'] is not True:
        return 'HOLD_ORIGINAL_ARCHIVE_CUSTODY'
    require(hash_value(original['archive_sha256']), 'original_archive_hash_required')
    if review['status'] != 'CONSUMED':
        return 'HOLD_HERMES_CONSUMPTION'
    require(review['consumer'] == 'Hermes' and hash_value(review['review_sha256']) and
        review['archive_sha256'] == original['archive_sha256'] and
        review['settings_evidence_sha256'] == original['settings_evidence_sha256'] and
        review['native_balance_mismatch_acknowledged'] is True,
        'review_original_custody_binding')
    if review['decision'] == 'REQUIRE_NEW_PROGRAM':
        return 'NEW_PROGRAM_SUCCESSOR_REQUIRED'
    if review['decision'] == 'NO_FOLLOWUP':
        return 'NO_FOLLOWUP'
    require(review['decision'] == 'ALLOW_UNEXECUTED_SAME_PROGRAM', 'explicit_review_decision_required')
    require(review['original_followup_eligibility'] == 'ELIGIBLE_AS_OBSERVED_DEVIANT',
            'original_deviant_not_eligible_for_same_program')
    return 'ALLOW_UNEXECUTED_SAME_PROGRAM'


def apply_future_binding(task, program, binding, proof, registry_sha256,
                         context, trusted_context_sha256, now):
    trusted_context(context, trusted_context_sha256)
    require(set(context) == CONTEXT_KEYS and context['schema'] == 'initial_balance_successor_context_v1',
            'balance_context_schema')
    require(context['program_sha256'] == digest(program) == binding['program_semantic_sha256'] and
        context['prospective_task_sha256'] == digest(task) and hash_value(context['canonical_state_sha256']),
        'balance_context_identity')
    require(isinstance(now, datetime) and now.tzinfo is not None, 'caller_time_required')
    try:
        observed = datetime.fromisoformat(context['observed_at'].replace('Z', '+00:00'))
    except (ValueError, TypeError, AttributeError):
        raise ValueError('context_time_invalid') from None
    require(observed.tzinfo is not None and 0 <= (now-observed).total_seconds() <= 180,
            'context_stale_or_future')
    ids = context['existing_task_ids']
    require(context['history_complete'] is True and isinstance(ids, list) and len(ids) <= 128 and
        all(isinstance(value, str) for value in ids), 'complete_bounded_task_history_required')
    require(task.get('task_id') not in ids and task.get('task_id') != ORIGINAL_TASK,
            'existing_or_historical_task_forbidden')
    require(task.get('status') in (None, 'pending', 'queued') and
        not any(key in task for key in ('claim_id', 'worker_generation', 'result_id', 'claimed_at', 'running_at')),
        'prospective_unclaimed_task_required')
    params = task.get('params') or {}
    require(task.get('task_type') == 'freqtrade_min_backtest' and task.get('target_node') == 'local-01' and
        params.get('candidate_stage') == 'discovery' and not params.get('oos_timerange') and
        all(params.get(key) is True for key in ('research_only', 'require_trade_cashflows',
                                              'live_forbidden', 'dry_run_forbidden')),
        'future_development_scope')
    require(program.get('research_only') is True and program.get('no_automatic_promotion') is True and
        program.get('sample_class') == 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS' and
        params.get('research_program_id') == program['program_id'] and
        params.get('research_program_sha256') == digest(program), 'future_program_scope')
    require(binding['change_class'] == CHANGE_CLASS and binding['to_worker'] == WORKER107 and
        valid_identity(binding['from_worker']) and
        params.get('require_cashflow_worker_identity') == binding['from_worker'] and
        task.get('require_worker_version') == 'V'+binding['from_worker']['version'], 'future_runtime_identity')
    require('execution_runtime_revision' not in params, 'nested_runtime_revision_forbidden')
    require(type(params.get('initial_balance')) in (int, float) and number(params['initial_balance']) == 1000,
            'requested_balance_must_be_1000')
    original = context['original_execution']
    require(isinstance(original, dict) and set(original) == ORIGINAL_KEYS and
        isinstance(context['hermes_review'], dict) and set(context['hermes_review']) == REVIEW_KEYS,
        'original_review_context_schema')
    require(original['task_id'] == ORIGINAL_TASK and ORIGINAL_TASK in ids and
        valid_identity(original['worker_identity']) and original['worker_identity']['version'] == '1.1.23.104' and
        hash_value(original['params_sha256']) and hash_value(original['settings_evidence_sha256']) and
        number(original['requested_initial_balance']) == 1000, 'historical_execution_binding')
    observed_balance = number(original['native_starting_balance'])
    require(observed_balance != 1000, 'historical_mismatch_required_for_this_class')
    require(proof.get('builder_checks') == 'PASS' and proof.get('original_execution_rerun') is False and
        proof.get('from_worker') == binding['from_worker'] and proof.get('to_worker') == WORKER107 and
        proof.get('change_class') == CHANGE_CLASS and
        proof.get('worker_release_receipt_sha256') == RELEASE_RECEIPT_SHA256 and
        proof.get('historical_task_id') == ORIGINAL_TASK and
        proof.get('historical_params_sha256') == original['params_sha256'] and
        proof.get('historical_worker_identity') == original['worker_identity'], 'future_engineering_evidence')
    route = review_route(context)
    require(route == 'ALLOW_UNEXECUTED_SAME_PROGRAM', route)
    result = copy.deepcopy(task)
    result['require_worker_version'] = 'V1.1.23.107'
    result['params']['require_cashflow_worker_identity'] = copy.deepcopy(WORKER107)
    result['params']['execution_runtime_revision'] = dict(
        schema='research_runtime_compatibility_v2', revision=binding['revision'], change_class=CHANGE_CLASS,
        registry_sha256=registry_sha256, engineering_evidence=copy.deepcopy(binding['engineering_evidence']),
        original_required_worker=copy.deepcopy(binding['from_worker']),
        historical_task_id=ORIGINAL_TASK, historical_params_sha256=original['params_sha256'],
        historical_worker_identity=copy.deepcopy(original['worker_identity']),
        historical_native_starting_balance=str(observed_balance),
        historical_settings_evidence_sha256=original['settings_evidence_sha256'],
        original_archive_sha256=original['archive_sha256'],
        hermes_review_sha256=context['hermes_review']['review_sha256'],
        historical_program_record_unchanged=True, historical_execution_rebased=False,
        economic_execution_equivalent=False, declared_initial_balance='1000',
        future_native_starting_balance_required='1000',
        result_gate='authenticated_native_export_starting_balance_exact_match_v1')
    return result


def validate_future_native_balance(task, export_raw, result_context, trusted_result_context_sha256):
    """Run after authenticated export custody, before adding a cashflow outcome."""
    from qf_research_cashflow import load_export_bytes
    trusted_context(result_context, trusted_result_context_sha256)
    require(set(result_context) == {'task_id', 'task_sha256', 'claim_id', 'worker_generation',
        'worker_identity', 'export_sha256', 'export_format', 'authenticated_scope', 'conflicts'},
        'future_result_context_schema')
    revision = task['params'].get('execution_runtime_revision') or {}
    require(revision.get('change_class') == CHANGE_CLASS and
        revision.get('future_native_starting_balance_required') == '1000' and
        task['params'].get('require_cashflow_worker_identity') == WORKER107 and
        task.get('require_worker_version') == 'V1.1.23.107' and
        number(task['params'].get('initial_balance')) == 1000, 'future_result_task_binding')
    require(result_context['task_id'] == task['task_id'] != ORIGINAL_TASK and
        result_context['task_sha256'] == digest(task) and result_context['worker_identity'] == WORKER107 and
        result_context['authenticated_scope'] == 'node_bound' and result_context['conflicts'] == [] and
        all(isinstance(result_context[key], str) and re.fullmatch('[A-Za-z0-9_.:-]{1,160}', result_context[key])
            for key in ('claim_id', 'worker_generation')), 'future_result_authenticated_claim')
    require(isinstance(export_raw, bytes) and len(export_raw) <= 32*1024*1024 and
        hashlib.sha256(export_raw).hexdigest() == result_context['export_sha256'] and
        result_context['export_format'] in ('json', 'zip'), 'future_export_custody')
    try:
        native = load_export_bytes(export_raw, result_context['export_format'] == 'zip')
    except (ValueError, TypeError, KeyError, zipfile.BadZipFile):
        raise ValueError('future_native_export_invalid') from None
    strategy = task['params']['strategy_class']
    require(isinstance(native.get('strategy'), dict) and set(native['strategy']) == {strategy},
            'future_native_strategy_binding')
    actual = number(native['strategy'][strategy].get('starting_balance'))
    require(actual == Decimal('1000'), 'future_native_starting_balance_mismatch')
    return dict(native_balance_contract_valid=True, native_starting_balance=str(actual),
                economic_acceptance=False, historical_rebasing=False)
