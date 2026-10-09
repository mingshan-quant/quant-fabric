"""Fixed-origin Owner approval, not a grant issuer or a financial ledger."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import re

CURRENT_OWNER_SHA256 = '6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c'
# No new approval or independent dispatch qualification has actually been supplied.
# Bind actual originals in a reviewed successor; environment/CLI/task cannot set these.
AMENDED_OWNER_SHA256 = None
REVIEWED_SEND_QUALIFICATION_SHA256 = None
SOURCE_THREAD = '019e40ff-ce83-7791-9a83-5768cfa08586'
RECEIVER = 't_6d3eba11'
EXPIRES = datetime(2026,10,10,0,0,tzinfo=timezone.utc)
START = datetime(2026,10,8,23,45,34,tzinfo=timezone.utc)
INPUT_MAX = 1048576
OUTPUT_MAX = 8192
RESERVED_MICRO_CNY = 2 * INPUT_MAX + 8 * OUTPUT_MAX


def need(ok, reason):
    if not ok: raise ValueError('approval_contract:' + reason)


def money(value):
    need(type(value) is str and re.fullmatch(r'(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,6})?',value), 'decimal_currency')
    return int(Decimal(value) * 1000000)


def stamp(value):
    need(type(value) is str, 'time_string')
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    need(parsed.tzinfo is not None, 'time_zone')
    return parsed.astimezone(timezone.utc)


def approval(raw, parse):
    digest=hashlib.sha256(raw).hexdigest()
    need(digest==CURRENT_OWNER_SHA256 or
        (AMENDED_OWNER_SHA256 is not None and digest==AMENDED_OWNER_SHA256), 'unbound_owner_source')
    value=parse(raw)
    need(isinstance(value,dict) and value.get('schema')=='qf_owner_limited_governance_approval_v1', 'source_schema')
    need(value.get('source_thread_id')==SOURCE_THREAD and
        value.get('designated_receiver_task_id')==RECEIVER, 'source_receiver')
    need(value.get('status')=='OWNER_APPROVED_PENDING_EFFECTIVE_HARD_GUARD_AND_NATIVE_REGISTRATION' and
        type(value.get('owner_response_verbatim')) is str and value['owner_response_verbatim'].strip(), 'actual_owner_decision')
    need(value.get('currency')=='CNY' and value.get('funding')=='existing_account_balance_only_no_recharge', 'funding_currency')
    need(type(value.get('native_sessions')) is int and value['native_sessions']==1 and
        type(value.get('physical_api_requests_max')) is int and 1<=value['physical_api_requests_max']<=8 and
        type(value.get('concurrency')) is int and value['concurrency']==1 and
        type(value.get('automatic_retries')) is int and value['automatic_retries']==0, 'session_physical_retry_limits')
    need(stamp(value['expires_at'])==EXPIRES and START<=stamp(value['recorded_at_utc'])<EXPIRES, 'original_expiry_no_extension')
    need(value.get('purpose')=='Current Hermes intake and lawful resource decision only' and
        all(value.get(k) is False for k in ('new_research_budget_authorized','trading_authorized',
        'old_failure_rerun_authorized','automatic_renewal_authorized','approval_creates_independent_signature')), 'purpose_not_grant')
    if digest!=CURRENT_OWNER_SHA256:
        need(value.get('amends_source_sha256')==CURRENT_OWNER_SHA256, 'same_approval_amendment')
    cap=money(value['total_fee_cap'])
    need(cap>0,'positive_cap')
    return {'source_sha256':digest,'owner_cap_micro_cny':cap,'reserved_micro_cny':RESERVED_MICRO_CNY,
        'within_owner_cap':RESERVED_MICRO_CNY<=cap,'expires_utc':EXPIRES.isoformat(),
        'recorded_utc':stamp(value['recorded_at_utc']).isoformat(),'receiver_task_id':RECEIVER,
        'maximum_physical_send':1,'provider_send_permitted':False}


def balance(raw, parse):
    """Official account response; old covers-1.60 boolean cannot prove a higher balance."""
    value=parse(raw)
    need(isinstance(value,dict),'account_object')
    if value.get('existing_cny_balance_covers_1_60') is True and value.get('currencies')==['CNY']:
        return {'available_micro_cny':1600000,'source_form':'LOWER_BOUND_1_60_ONLY'}
    need(value.get('is_available') is True and isinstance(value.get('balance_infos'),list),'actual_account_response')
    matches=[v for v in value['balance_infos'] if isinstance(v,dict) and v.get('currency')=='CNY']
    need(len(matches)==1,'exact_cny_account')
    return {'available_micro_cny':money(matches[0]['total_balance']),'source_form':'ACTUAL_CNY_TOTAL_BALANCE'}


def qualification(row, account, binding_sha256):
    status=('HELD_PEAK_RESERVATION_EXCEEDS_APPROVED_CAP' if not row['within_owner_cap'] else
        'HELD_ACCOUNT_NOT_COVERING_APPROVED_CAP' if account['available_micro_cny']<row['owner_cap_micro_cny'] else
        'HELD_INDEPENDENT_SEND_QUALIFICATION_NOT_BOUND' if REVIEWED_SEND_QUALIFICATION_SHA256 is None or
        binding_sha256!=REVIEWED_SEND_QUALIFICATION_SHA256 else 'FINANCIAL_PRECONDITIONS_BOUND_NOT_ACCEPTANCE')
    return dict(row,status=status,account_available_micro_cny=account['available_micro_cny'],
        input_token_bound=INPUT_MAX,output_token_bound=OUTPUT_MAX,
        peak_input_micro_cny_per_token=2,peak_output_micro_cny_per_token=8,
        tokenizer_required=False,discount_assumed=False,server_cancellation_assumed=False,
        provider_send_permitted=status=='FINANCIAL_PRECONDITIONS_BOUND_NOT_ACCEPTANCE',
        grant_effective=False,acceptance_signed=False)
