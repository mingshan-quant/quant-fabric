"""Offline final-request binding and quote preparation. Never a spending grant.

Real-provider billing verifiers are deliberately absent: the supplied sources
do not prove complete billable token semantics or a current enforced monetary
ceiling. Arbitrary token counts, byte estimates, provider context advertisements
and a future review receipt cannot fill that gap. A synthetic byte-token model
exercises arithmetic/parser branches only and is never live-qualified.
"""
import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, localcontext
import hashlib
import json
from pathlib import Path
import re

PROVIDER = 'deepseek'
MODEL = 'deepseek-flash'
VERSION = 'DeepSeek-V4.1-Flash'
TARIFF_URL = 'https://api-docs.deepseek.com/zh-cn/quick_start/pricing/'

def need(ok, why):
    if not ok:
        raise ValueError('cost_preparation:' + why)

def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')

def sha(raw): return hashlib.sha256(raw).hexdigest()

def object_from(raw):
    def unique(items):
        value = {}
        for key, item in items:
            need(key not in value, 'duplicate_json_key')
            value[key] = item
        return value
    need(type(raw) is bytes and len(raw) <= 262144, 'json_material_bound')
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                       parse_constant=lambda _: need(False, 'nonfinite_json'))
    need(type(value) is dict, 'json_object')
    return value

def instant(value):
    need(type(value) is str, 'time_string')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    need(result.tzinfo is not None, 'time_zone')
    return result

def integer(value, low, high, name):
    need(type(value) is int and low <= value <= high, name)
    return value

def amount(value, name):
    need(type(value) is str and re.fullmatch(r'(0|[1-9][0-9]*)(\.[0-9]+)?', value)
         is not None and len(value) <= 40, name)
    result = Decimal(value)
    need(result.is_finite(), name)
    return result

def validate_intent(intent, material, now):
    need(intent['schema'] == 'quant-fabric/governance-cost-intent/1' and
         intent['purpose'] == 'INITIAL_GOVERNANCE_PREPARATION_ONLY' and
         intent['consumer'] == 'cloud-hub-01 / Hermes', 'purpose_consumer')
    for name in ('task_id', 'source_id', 'source_description'):
        need(type(intent[name]) is str and 1 <= len(intent[name]) <= 512, 'identity_source')
    need(intent['economic_execution'] is False and intent['automatic_retry'] is False,
         'no_economic_or_retry_permission')
    need((intent['provider'], intent['model'], intent['currency']) ==
         (PROVIDER, MODEL, 'CNY') and intent['reasoning_effort'] in ('high', 'max'),
         'provider_model_currency_reasoning')
    need(intent['request_endpoint'] in ('https://api.deepseek.com/chat/completions',
                                       'https://api.deepseek.com/v1/chat/completions'), 'endpoint')
    cap = intent['limits']
    need(type(cap['maximum_actual_requests']) is int and cap['maximum_actual_requests'] == 1 and
         type(cap['parallel']) is int and cap['parallel'] == 1 and
         type(cap['maximum_tool_calls']) is int and cap['maximum_tool_calls'] == 0,
         'one_actual_request_all_retries_recoveries_auxiliaries')
    for name in ('retry_sends', 'recovery_sends', 'fallback_sends', 'auxiliary_sends'):
        need(type(cap[name]) is int and cap[name] == 0, 'no_additional_sends')
    integer(cap['wall_seconds'], 1, 150, 'wall_seconds')
    integer(cap['output_parameter_cap'], 1, 8192, 'output_parameter_cap')
    integer(cap['material_bytes_cap'], 1, 27000, 'material_bytes_cap')
    integer(cap['final_body_bytes_cap'], 1, 131072, 'final_body_bytes_cap')
    need(type(material) is bytes and len(material) <= cap['material_bytes_cap'], 'material_bytes')
    material.decode('utf-8')
    need(intent['material_identity'] == {'size_bytes': len(material), 'sha256': sha(material)},
         'material_pin')
    start, deadline = instant(intent['not_before']), instant(intent['expires_at'])
    need(start <= now < deadline and 0 < (deadline - start).total_seconds() <= cap['wall_seconds'],
         'finite_request_window')
    integer(intent['margin_basis_points'], 0, 10000, 'margin_basis_points')
    quantum = amount(intent['rounding_quantum_cny'], 'rounding_quantum')
    need(quantum > 0 and quantum <= Decimal('1'), 'rounding_quantum')

def validate_body(body, intent):
    need(type(body) is bytes and len(body) <= intent['limits']['final_body_bytes_cap'], 'final_body_bytes')
    value = object_from(body)
    need(value.get('model') == MODEL and not value.get('tools') and not value.get('functions'),
         'final_model_or_tools')
    need(value.get('reasoning_effort') == intent['reasoning_effort'], 'final_reasoning_identity')
    aliases = [name for name in ('max_tokens', 'max_completion_tokens', 'max_output_tokens') if name in value]
    need(len(aliases) == 1 and aliases[0] in ('max_tokens', 'max_completion_tokens'), 'output_alias')
    output = integer(value[aliases[0]], 1, intent['limits']['output_parameter_cap'], 'final_output_parameter')
    need(type(value.get('n', 1)) is int and value.get('n', 1) == 1, 'one_completion')
    messages = value.get('messages')
    need(type(messages) is list and 1 <= len(messages) <= 128, 'final_messages')
    for message in messages:
        need(type(message) is dict and message.get('role') in ('system', 'user', 'assistant') and
             type(message.get('content')) is str and set(message) <= {'role', 'content', 'name'},
             'text_only_no_hidden_tools_or_multimodal')
    marker = 'GOVERNANCE_REQUEST_SHA256:' + intent['material_identity']['sha256']
    need(any(marker in m['content'] for m in messages), 'final_material_marker')
    # Marker alone does not prove the request: every exact serialized byte is bound.
    return {'size_bytes': len(body), 'sha256': sha(body)}, output

def validate_tariff(raw, now):
    tariff = object_from(raw)
    need(tariff['schema'] == 'quant-fabric/observed-provider-tariff/1' and
         tariff['source_url'] == TARIFF_URL and tariff['source_kind'] == 'OFFICIAL_PAGE_DERIVED_EXTRACT'
         and tariff['model'] == MODEL and tariff['served_version'] == VERSION and
         tariff['currency'] == 'CNY' and type(tariff['unit_tokens']) is int and
         tariff['unit_tokens'] == 1000000, 'tariff_identity')
    need(instant(tariff['observed_at']) <= now, 'tariff_observation_future')
    need(amount(tariff['uncached_peak_input'], 'tariff_input') == Decimal('2') and
         amount(tariff['peak_output'], 'tariff_output') == Decimal('8'), 'dated_peak_tariff_changed')
    need(tariff['provider_rate_lock'] is None and tariff['financial_authorization'] is False,
         'observation_not_rate_lock_or_grant')
    return tariff

def arithmetic(input_bound, output_bound, tariff, intent):
    integer(input_bound, 0, 2**31 - 1, 'billable_input_bound')
    integer(output_bound, 0, 2**31 - 1, 'billable_output_bound')
    # Decimal strings throughout; ceil to an explicit money quantum, never bankers' rounding.
    with localcontext() as context:
        context.prec = 96  # Covers the validated 40-character money quantum.
        raw = (Decimal(input_bound) * Decimal(tariff['uncached_peak_input']) +
               Decimal(output_bound) * Decimal(tariff['peak_output'])) / Decimal(tariff['unit_tokens'])
        margined = raw * (Decimal(10000 + intent['margin_basis_points']) / Decimal(10000))
        quantum = Decimal(intent['rounding_quantum_cny'])
        ceiling = (margined / quantum).to_integral_value(rounding=ROUND_CEILING) * quantum
    return {'unrounded_cny': str(raw), 'margin_basis_points': intent['margin_basis_points'],
            'quantum_cny': str(quantum), 'rounded_cny': str(ceiling),
            'maximum_actual_requests': 1, 'actual_cost': None, 'actual_cost_status': 'UNKNOWN'}

def prepare(material, body, intent, tariff_raw, now, *, billing_profile=None):
    validate_intent(intent, material, now)
    binding, output_parameter = validate_body(body, intent)
    tariff = validate_tariff(tariff_raw, now)
    packet = {'schema': 'quant-fabric/prepared-governance-cost/1', 'intent_sha256': sha(encoded(intent)),
              'task_id': intent['task_id'], 'source_id': intent['source_id'], 'consumer': intent['consumer'],
              'provider': PROVIDER, 'model': MODEL, 'served_version': VERSION, 'currency': 'CNY',
              'reasoning_effort': intent['reasoning_effort'], 'request_endpoint': intent['request_endpoint'],
              'material_identity': intent['material_identity'], 'final_request_identity': binding,
              'output_parameter_cap': output_parameter, 'limits': intent['limits'],
              'not_before': intent['not_before'], 'expires_at': intent['expires_at'],
              'tariff_identity': {'size_bytes': len(tariff_raw), 'sha256': sha(tariff_raw),
                                  'source_url': tariff['source_url'], 'observed_at': tariff['observed_at']},
              'tariff_proposal_expires_at': intent['expires_at'],
              'tariff_validity': 'OBSERVATION_ONLY_NOT_PROVIDER_GUARANTEED',
              'billable_input_tokens_upper': None, 'billable_output_tokens_upper': None,
              'reliable_total_cny_ceiling': None, 'actual_cost': None, 'actual_cost_status': 'UNKNOWN',
              'financial_admission': 'HELD', 'claim_created': False, 'provider_permission': False,
              'automatic_retry': False, 'on_timeout_or_failure': 'STOP_NO_REFUND_NO_NEW_REQUEST',
              'production_execution': False, 'live_billing_verified': False}
    if billing_profile is None:
        packet.update(status='HELD_NO_RELIABLE_BILLABLE_BOUND', missing=[
            'FINAL_WIRE_REQUEST_REAL_SOURCE_OR_INSPECTION_IDENTITY',
            'CURRENT_MODEL_BILLABLE_TOKENIZATION_AND_SERVER_TEMPLATE_OR_ENFORCED_COMPLETE_BILLABLE_CAP',
            'OUTPUT_PARAMETER_BOUND_COVERS_REASONING_AND_ALL_CHARGED_OUTPUT',
            'RATE_VALIDITY_OR_ADOPTED_CURRENT_TARIFF_AND_ACCOUNT_CEILING_INTERFACE',
            'ORIGINAL_APPLICABLE_COST_DECISION_AND_CURRENT_ATOMIC_FINANCE_AUTHORITY'])
    else:
        # Only the explicitly synthetic model is implemented. No arbitrary integer
        # or caller-written "verified" receipt can enable a real-provider verifier.
        need(billing_profile == 'SYNTHETIC_BYTE_TOKEN_MODEL_ONLY' and
             intent['task_id'].startswith('SYNTHETIC_') and
             intent.get('synthetic_test_only') is True, 'billing_profile_unqualified')
        packet.update(status='SYNTHETIC_QUOTE_NOT_VALID_FOR_PROVIDER',
                      billable_input_tokens_upper=len(body), billable_output_tokens_upper=output_parameter,
                      synthetic_arithmetic=arithmetic(len(body), output_parameter, tariff, intent),
                      missing=['REAL_PROVIDER_BILLING_PROFILE', 'APPLICABLE_FINANCIAL_AUTHORITY'])
    packet['packet_sha256'] = sha(encoded(packet))
    return packet

def verify_packet(packet, body, intent, tariff_raw, now, material):
    profile = 'SYNTHETIC_BYTE_TOKEN_MODEL_ONLY' if packet.get('status') == 'SYNTHETIC_QUOTE_NOT_VALID_FOR_PROVIDER' else None
    # Reconstruct every field from exact original material and final body.
    # A recomputed checksum alone is not proof, a signature, or permission.
    expected = prepare(material, body, intent, tariff_raw, now, billing_profile=profile)
    need(encoded(packet) == encoded(expected), 'prepared_packet_or_source_drift')

def bounded_read(path, maximum):
    with Path(path).open('rb') as stream:
        raw = stream.read(maximum + 1)
    need(len(raw) <= maximum, 'file_bytes_bound')
    return raw

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('material', 'final-body', 'intent', 'tariff', 'out'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args(argv)
    try:
        material = bounded_read(args.material, 27000)
        packet = prepare(material, bounded_read(args.final_body, 131072),
                         object_from(bounded_read(args.intent, 262144)), bounded_read(args.tariff, 262144),
                         datetime.now(timezone.utc))
        with Path(args.out).open('xb') as stream:
            stream.write(encoded(packet) + b'\n')
        print(json.dumps({'status': packet['status'], 'packet_sha256': packet['packet_sha256'],
                          'financial_admission': 'HELD', 'provider_calls': 0}))
        return 2  # A valid preparation is still no authority to spend.
    except Exception as exc:
        print(json.dumps({'status': 'HELD_PREPARATION_FAILED', 'error': type(exc).__name__ + ':' + str(exc),
                          'financial_admission': 'HELD', 'provider_calls': 0}))
        return 2

if __name__ == '__main__': raise SystemExit(main())
