"""Append-only same-task recovery and explicit next-stage financial seam.

No Provider, SDK, dispatch, scheduler, grant/signature or billing operations.
Main supplies applicable qualification through the original governing consumer.
Opaque pinned qualification/resource records are custody, not a grant validator;
the existing actual stage consumer must authorize work before using this seam.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

# Standalone -I entry verifies its actual adjacent closure BEFORE importing it.
ENTRY_PINS = {'task_authority.py': '5bda3849b27f96afe98761c1dae2620807857308c7e2ec1d11ad93de86988174', 'task_ledger.py': '8c06f75a2d4d27427544e027550c476af058a507b58be1de7db38ef10d85802e', 'decoded_protocol.py': 'f19f083ba8ab394b0e46c71dbfd9f4164e91c6d1d2ce94bf81c313560cc1e4b8', 'shared_peak_send.py': '3489cc98d6f3f8bcc90b14a26fd9d80af79ac4ab8b1d2a08f3c7e796ef117f51', 'outbound_budget_20261005.py': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903', 'repair_contract.py': 'b38bfdc53799a634f2299eebf3bd6ff126dba95cabdc2d9cb160c7a34495591f', 'sdk_once_policy.py': 'c8af2f12d892d3b79b25c0aba248fb32130a864584b76b25d216be822004e3e5', 'cost_review_scope.py': '641e77854927aca828d18cf8dbd044993efd5a20636e0e78f1d980cf6a6ec137'}
if __name__ == '__main__':
    runtime=Path(__file__).resolve().parent
    if not ENTRY_PINS: raise RuntimeError('ledger_recovery:unfrozen_entry')
    for name,sha in ENTRY_PINS.items():
        source=runtime/name
        if source.is_symlink() or source.resolve()!=source or hashlib.sha256(source.read_bytes()).hexdigest()!=sha:
            raise RuntimeError('ledger_recovery:adjacent_pin')
    sys.path.insert(0,str(runtime))

import task_authority as a
from task_ledger import Ledger

LEGACY_RAW = '32c1005d0548bcd5d1899219870e3d2c98319f3233ec5a72fd15e9c2f108801c'
LEGACY_DECODED = '14f11653ad52b3f14cd444a9c47a57166d7521e30c51ae60f46454356c6eb241'
LEGACY_FINAL = 'ea64ea49aa5852b01dc0060fc75b2431a8aafacb1e3ff40639bdc36cfb783b01'
LEGACY_REVIEW = 'ab4738d4820c7f18938b538b0b4cb9aa0691883c93fb3a2668d9df3ea49c9643'


def digest(raw): return hashlib.sha256(raw).hexdigest()


def slot(directory, stage):
    a.need(stage in a.STAGES or stage == 'governance-repair-02', 'recovery_stage')
    target = directory if stage == 'governance' else directory / stage
    a.private(target, True)
    return target


def observation(directory, stage, *, legacy_review=None):
    import shared_peak_send as g
    target = slot(directory, stage)
    if legacy_review is None:
        value = g.read_provider_observation(target)
    else:
        # Never invent a response header. This explicit exception is bound to
        # the sole original and independent review already read from d8398bb.
        review_raw = a.ref(directory, legacy_review)
        a.need(digest(review_raw) == LEGACY_REVIEW and stage == 'governance-repair-02', 'legacy_review_identity')
        review = a.strict(review_raw)
        raw = a.read(target/'provider-response.private', 2097152)
        old = a.strict(a.read(target/'provider-observation.json'))
        a.need(digest(raw) == LEGACY_RAW and len(raw) == 13112 and old.get('raw_sha256') == LEGACY_RAW and
            old.get('http_status') == 200 and old.get('http_response_complete') is True, 'legacy_original')
        from decoded_protocol import decode
        decoded, _ = decode(raw, {'content-encoding':'br'})
        a.need(digest(decoded) == LEGACY_DECODED and len(decoded) == 18382, 'legacy_decoded_identity')
        a.need(review['actual_decoder']['complete_stream'] is True and
            review['actual_decoder']['first_finished_input_offset'] == len(raw) and
            review['actual_decoder']['remaining_input_after_finished'] == 0, 'legacy_independent_framing')
        value = g.provider_observation(decoded, http_complete=True, http_status=200)
        a.need(value.get('final_content_sha256') == LEGACY_FINAL and value.get('complete_provider_stop') is True,
            'legacy_final_identity')
        value.update(raw_sha256=digest(raw), raw_bytes=len(raw), decoded_sha256=digest(decoded),
            decoded_bytes=len(decoded), encoding_evidence='INDEPENDENT_INFERRED_BROTLI_NOT_RECORDED_HEADER',
            review_sha256=digest(review_raw))
    # Read the original local terminal; a new result file is never substituted
    # for proof that the old SDK/constructor was closed.
    terminal_raw = a.read(target/'execution-terminal-cap100.json')
    terminal = a.strict(terminal_raw)
    a.need(terminal.get('local_sdk_closed') is True, 'local_close_not_proven')
    physical_raw = a.read(target/'physical-send-reservation.json')
    physical = a.strict(physical_raw)
    a.need(physical.get('registration_sha256') and physical.get('body_sha256'), 'physical_original')
    a.need(value.get('provider_request_terminal') is True and value.get('protocol_response_complete') is True,
        'provider_terminal_not_proven')
    # Original files are reread after decoding; callback/file drift fails held.
    a.need(a.read(target/'execution-terminal-cap100.json') == terminal_raw and
        a.read(target/'physical-send-reservation.json') == physical_raw, 'recovery_original_drift')
    if legacy_review is not None:
        a.need(digest(a.read(target/'provider-response.private',2097152)) == LEGACY_RAW and
            a.ref(directory,legacy_review) == review_raw, 'legacy_late_drift')
    else:
        a.need(g.read_provider_observation(target) == value, 'observation_late_drift')
    return {'observation':value, 'terminal_sha256':digest(terminal_raw),
        'physical_body_sha256':physical['body_sha256'],
        'registration_sha256':physical['registration_sha256']}


def continuation(directory, registration, rows, record_ref):
    """Validate exact pinned Main handoff and old local/remote inventory.

    A maximum of TWO possible remote flights is a financial/execution ceiling,
    not a declaration that an old flight was canceled. Every old local process
    must already have a durable closed row; no busy state can be overridden.
    """
    raw = a.ref(directory, record_ref); v = a.strict(raw)
    keys = {'schema','complete_task_id','receiver_task_id','owner_sha256','registration_sha256',
        'journal_sha256','stage','request_sha256','actor','max_potential_provider_requests',
        'local_concurrency','physical_sends_max','timeout_seconds','automatic_retry','qualification','resource_binding'}
    a.need(type(v) is dict and set(v) == keys and v['schema'] == 'qf_explicit_next_stage_financial_v1', 'continuation_schema')
    a.need(v['complete_task_id'] == a.COMPLETE_TASK and v['receiver_task_id'] == a.RECEIVER and
        v['owner_sha256'] == a.OWNER_SHA and v['registration_sha256'] == registration['raw_sha256'], 'same_task_authority')
    a.need(rows and v['journal_sha256'] == rows[-1]['sha256'], 'continuation_journal_cas')
    a.need(v['stage'] in a.STAGES and v['stage'] != 'governance' and type(v['actor']) is str and
        0 < len(v['actor']) <= 80, 'stage_actor')
    if v['stage']==a.REVIEW_STAGE:
        a.need(v['actor']=='Hermes','independent_review_actor')
    a.need(type(v['request_sha256']) is str and len(v['request_sha256']) == 64 and
        all(c in '0123456789abcdef' for c in v['request_sha256']), 'request_hash')
    a.need(type(v['max_potential_provider_requests']) is int and 1 <= v['max_potential_provider_requests'] <= 2
        and type(v['local_concurrency']) is int and v['local_concurrency'] == 1 and
        type(v['physical_sends_max']) is int and v['physical_sends_max'] == 1 and
        v['automatic_retry'] is False, 'finite_explicit_no_retry')
    a.need(type(v['timeout_seconds']) is int and 1<=v['timeout_seconds']<=420,'stage_timeout_bound')
    for name in ('qualification','resource_binding'): a.ref(directory,v[name])
    a.need(a.ref(directory,record_ref) == raw, 'continuation_late_drift')
    return dict(v, proof_sha256=digest(raw))


def main(argv=None):
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--reconcile', action='store_true')
    mode.add_argument('--preflight-next-stage', action='store_true')
    mode.add_argument('--reserve-next-stage', action='store_true')
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--stage', choices=(*a.STAGES,'governance-repair-02'))
    parser.add_argument('--record-file'); parser.add_argument('--record-sha256')
    parser.add_argument('--legacy-review-file'); parser.add_argument('--legacy-review-sha256')
    args = parser.parse_args(argv)
    a.need(args.directory == a.STATE, 'same_fixed_state')
    registration = a.registration(args.directory, require_fresh=False)
    ledger = Ledger(args.directory, registration)
    if args.reconcile:
        a.need(args.stage is not None and args.record_file is None and args.record_sha256 is None, 'reconcile_args')
        legacy = None
        if args.legacy_review_file is not None or args.legacy_review_sha256 is not None:
            legacy = {'file':args.legacy_review_file,'sha256':args.legacy_review_sha256}
        result = ledger.reconcile_provider(args.stage, legacy_review=legacy)
    else:
        a.need(args.stage is None and args.legacy_review_file is None and args.legacy_review_sha256 is None, 'next_args')
        ref = {'file':args.record_file,'sha256':args.record_sha256}
        result = ledger.reserve_next_stage(ref, preflight_only=args.preflight_next_stage)
    print(json.dumps(result,allow_nan=False))
    return 0


if __name__ == '__main__':
    try: code=main()
    except SystemExit:
        raise
    except BaseException as exc:
        print(json.dumps({'status':'HELD_RECOVERY_OR_NEXT_STAGE','exception_type':type(exc).__name__,
            'provider_called':False,'automatic_retry':False,'grant_effective':False}));code=2
    raise SystemExit(code)
