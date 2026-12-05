"""Bounded authenticated status read; never prints secrets or response bodies."""
import argparse
from contextlib import ExitStack
import json
import os
import re
import ssl
import stat
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from datetime import datetime, timezone
import contract_v1 as C
import supply_core as S

ROOT = Path(os.environ.get("QF_THIN_ROOT",str(Path(__file__).resolve().parents[1])))
CA = os.environ.get("QF_HUB_CA_FILE")
HUB = "https://47.239.19.85:18080"
MAX_RESPONSE = 50000
MAX_GZIP_LOGICAL_BYTES = 256 * 1024  # explicit candidate, not the wire limit
MAX_GZIP_RATIO = 64
COMMISSION_REFRESH_LEAD_SECONDS = 60  # One 1m signal bar, without extending the quote's expiry.
REGISTERED_FEE_WAIT_ERRORS = {'generated_return_current_commission_reader_source', 'native_return_fee_packet_incomplete'}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect_rejected")


def opener():
    if not CA:raise ValueError("explicit_Hub_CA_required")
    return urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=CA)))


def _content_encoding(response):
    headers = getattr(response, 'headers', None)
    if headers is None:
        return 'identity'  # legacy local response fixtures; urllib supplies headers
    values = headers.get_all('Content-Encoding', [])
    if len(values) > 1:
        raise ValueError('status_duplicate_content_encoding')
    coding = values[0].strip().lower() if values else 'identity'
    if coding not in ('identity', 'gzip'):
        raise ValueError('status_content_encoding')
    return coding


def _decode_gzip(wire):
    if type(wire) is not bytes or not 0 < len(wire) <= MAX_RESPONSE:
        raise ValueError('status_wire_size')
    # max_length bounds every expansion, including unconsumed_tail. Never call
    # flush(): its length is not an expansion ceiling. eof validates CRC/size.
    limit = min(MAX_GZIP_LOGICAL_BYTES, len(wire) * MAX_GZIP_RATIO)
    decoded = bytearray()
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        for start in range(0, len(wire), 4096):
            chunk = wire[start:start+4096]
            while chunk:
                decoded.extend(stream.decompress(chunk, limit - len(decoded) + 1))
                if len(decoded) > limit:
                    raise ValueError('status_gzip_expansion_limit')
                if stream.unused_data:
                    raise ValueError('status_gzip_multiple_or_trailing')
                chunk = stream.unconsumed_tail
        if not stream.eof:
            raise ValueError('status_gzip_truncated')
    except zlib.error:
        raise ValueError('status_gzip_invalid') from None
    return bytes(decoded)


def refresh(root=ROOT, *, accept_gzip=False, signer=None, opener_factory=None):
    if type(accept_gzip) is not bool:
        raise ValueError('status_transport_option')
    from cryptography.hazmat.primitives import serialization
    root = Path(root)
    priv = signer if signer is not None else serialization.load_pem_private_key(
        (root / "handoff/keys/producer_ed25519.pem").read_bytes(), password=None)
    producer = S.load(root / "handoff/HANDOFF.json")["producer_id"]
    env = {"schema_version": 1, "domain": "qf.research.read.v1", "method": "GET",
           "path": "/api/research/status", "query": "", "producer_id": producer,
           "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "nonce": os.urandom(16).hex()}
    env["signature"] = priv.sign(C.canonical_bytes(env)).hex()
    headers = {"x-qf-read-envelope": C.canonical_bytes(env).decode()}
    if accept_gzip:
        headers['Accept-Encoding'] = 'gzip'
    req = urllib.request.Request(HUB + env["path"], method="GET", headers=headers)
    with (opener_factory or opener)().open(req, timeout=20) as response:
        wire = response.read(MAX_RESPONSE + 1)
        if response.status != 200 or len(wire) > MAX_RESPONSE:
            raise ValueError("status_or_size")
        encoding = _content_encoding(response)
    if encoding == 'gzip' and not accept_gzip:
        raise ValueError('status_unrequested_gzip')
    raw = _decode_gzip(wire) if encoding == 'gzip' else wire
    import json
    doc = json.loads(raw.decode("utf-8"))
    if type(doc) is not dict or not isinstance(doc.get("simulation"), dict):
        raise ValueError("status_schema")
    if encoding == 'gzip' and raw != S.canonical(doc) + b'\n':
        raise ValueError('status_gzip_not_canonical_json')
    if encoding == 'gzip':
        S.atomic_bytes(root / 'inbox/hub_status.http_body.gz', wire, MAX_RESPONSE)
    S.atomic_bytes(root / "inbox/hub_status.json", raw,
                   MAX_GZIP_LOGICAL_BYTES if encoding == 'gzip' else MAX_RESPONSE)
    S.atomic(root / "state/hub_feedback.json", {"collected_at": S.now(), "state": "RECEIVED",
             "source_sha256": S.digest(raw), "source_generated_at": doc.get("generated_at", "UNKNOWN"),
             "source_representation": 'HTTP_CONTENT_DECODED_JSON' if encoding == 'gzip' else 'HTTP_BODY_AS_RECEIVED',
             "http_content_encoding": encoding, "http_wire_bytes": len(wire),
             "http_wire_sha256": S.digest(wire), "logical_bytes": len(raw),
             "logical_sha256": S.digest(raw),
             "http_wire_ref": 'inbox/hub_status.http_body.gz' if encoding == 'gzip' else 'inbox/hub_status.json'})
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument('--accept-gzip', action='store_true', help='Explicit bounded gzip candidate; default remains identity')
    args = ap.parse_args()
    try:
        refresh(args.root, accept_gzip=args.accept_gzip)
        print("status_received")
        return 0
    except Exception as exc:
        code = exc.code if isinstance(exc, urllib.error.HTTPError) else None
        S.atomic(Path(args.root) / "state/hub_feedback.json", {"collected_at": S.now(), "state": "UNKNOWN", "error": type(exc).__name__, "http_status": code})
        print("status_error", type(exc).__name__, code)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


def _native_json(raw):
    from feedback_state import _json
    return _json(raw)


def native_signed_get(path, *, signer, opener_factory, missing=False, missing_proof=None, proof=None):
    """Existing read authentication, literal full path and no query/proxy fallback."""
    import re
    if not (path=='/api/research/status' or re.fullmatch(r'/api/research/feedback/[0-9]+/[0-9]+',path)
            or re.fullmatch(r'/api/research/(?:result_receipt|package_receipt)/(?:research-01|local-01-qfthin)/[0-9a-f]{64}',path)):
        raise ValueError('native_read_path')
    generated = datetime.now(timezone.utc)
    env={'schema_version':1,'domain':'qf.research.read.v1','method':'GET','path':path,'query':'',
         'producer_id':'research-01','generated_at':generated.strftime('%Y-%m-%dT%H:%M:%SZ'),
         'nonce':os.urandom(16).hex()}
    env['signature']=signer.sign(C.canonical_bytes(env)).hex()
    if proof is not None:
        proof.update(path=path, generated_at=env['generated_at'], request_sha256=S.digest(C.canonical_bytes(env)))
    headers={'x-qf-read-envelope':C.canonical_bytes(env).decode()}
    if path=='/api/research/status':headers['Accept-Encoding']='gzip'
    if path.startswith('/api/research/feedback/') and os.environ.get('QF_NR_FLAT_ACCOUNT_PROFILE') == '1':
        headers['Accept'] = 'application/json; profile="qf-flat-entry-account-v1"'
    request=urllib.request.Request(HUB+path,method='GET',headers=headers)
    # Keep the actual generation timestamp and one nonce/signature. Waiting at
    # most one second avoids a fractional clock lead crossing Hub's strict
    # no-future boundary; it does not loosen expiry or retry a rejected read.
    time.sleep(1 - generated.microsecond / 1_000_000)
    try:
        with opener_factory().open(request,timeout=20) as response:
            raw=response.read(MAX_RESPONSE+1)
            encoding=_content_encoding(response)
            if response.status!=200 or len(raw)>MAX_RESPONSE or (encoding!='identity'and path!='/api/research/status'):
                raise ValueError('native_read_status_or_bound')
            if path=='/api/research/status':
                import base64
                if proof is not None:proof.update(http_wire_body_base64=base64.b64encode(raw).decode(),
                    http_content_encoding=encoding,http_wire_sha256=S.digest(raw),http_wire_bytes=len(raw))
                if encoding=='gzip':
                    raw=_decode_gzip(raw)
                    if raw!=S.canonical(_native_json(raw))+b'\n':raise ValueError('status_gzip_not_canonical_json')
            return raw
    except urllib.error.HTTPError as exc:
        if missing and exc.code==404:
            rejected=exc.read(4097);exc.close()
            try:doc=_native_json(rejected)
            except (ValueError,TypeError,UnicodeError):raise ValueError('native_receipt_404_not_authoritative')from None
            detail='research_package_not_received'if path.startswith('/api/research/package_receipt/')else'research_result_not_received'
            if len(rejected)>4096 or doc!={'detail':detail}:raise ValueError('native_receipt_404_not_authoritative')
            if missing_proof is not None:missing_proof.update(request=env,http_status=404,body=doc,body_sha256=S.digest(rejected),body_utf8=rejected.decode(),received_at=S.now())
            return None
        raise


def _native_post(path, raw, *, opener_factory, limit=MAX_RESPONSE, timeout=20):
    if path not in('/api/research/feedback/ack','/api/research/result','/api/research/daily_summary'):
        raise ValueError('native_post_path')
    request=urllib.request.Request(HUB+path,data=raw,method='POST',headers={'Content-Type':'application/json'})
    with opener_factory().open(request,timeout=timeout)as response:
        reply=response.read(limit+1)
        if response.status!=200 or len(reply)>limit or _content_encoding(response)!='identity':
            raise ValueError('native_post_status_or_bound')
    return reply


def _native_result_rows(root):
    import result_delivery as D
    root=Path(root);capacity=D._capacity(root)
    if capacity is None or capacity is False:raise ValueError('native_result_capacity_required')
    paths=list((root/'outbox').glob('*.result-queued'))
    for candidate in paths:
        pending_row=S.load(candidate)
        if pending_row.get('native_refresh_pending')is not None:_native_finish_result_refresh(root,candidate,pending_row)
    requests=list((root/'outbox/result_transports').glob('*.json'))
    if len(paths)>capacity['results']or len(requests)>capacity['transports']:
        raise ValueError('native_result_inspect_bound')
    transports={}
    for path in requests:
        if path.is_symlink()or not path.is_file()or path.stat().st_size>D.MAX_BYTES:
            raise ValueError('native_saved_transport_bound')
        raw=path.read_bytes();env=_native_json(raw)
        if path.name!=S.digest(raw)+'.json' or C.canonical_bytes(env)!=raw:
            raise ValueError('native_saved_transport_identity')
        transports.setdefault(env.get('result_sha256'),[]).append((path,raw,env))
    rows=[]
    for path in paths:
        row=S.load(path)
        if row.get('status')=='VERIFIED':continue
        if row.get('producer_id')!='research-01':
            raise ValueError('native_legacy_outbox_requires_original_inspection')
        saved=transports.get(row.get('result_sha256'),[])
        if not saved:
            if row.get('attempts',0)>0:raise ValueError('native_unknown_request_original_missing')
            continue
        for _,raw,env in saved:
            if (env.get('producer_id')!=row['producer_id']or env.get('kind')!='RESEARCH_RESULT'
                    or env.get('result')!=row.get('result')or env.get('result_sha256')!=row.get('result_sha256')
                    or S.digest(C.canonical_bytes(row['result']))!=row['result_sha256']):
                raise ValueError('native_saved_transport_binding')
        # Preserve a previously selected request. Multiple historical attempts
        # are not permission to sign another; any exact old one remains idempotent.
        chosen=next((r for r in saved if str(r[0].relative_to(root))==row.get('native_saved_raw_ref')),
                    min(saved,key=lambda r:r[0].name))
        rows.append((path,row,*chosen))
    return sorted(rows,key=lambda r:(r[1]['created_at'],r[0].name))


def _native_result_verified(root,path,row,reply,*,method):
    import result_delivery as D
    doc=_native_json(reply);D.validate_receipt(doc,row)
    ref=Path(root)/'outbox/result_receipts'/(S.digest(reply)+'.json')
    with S.lock(Path(root)/'state/.core-result-queue.lock'):
        D._budget(root,D._capacity(root),add_bytes=(0 if ref.exists()else len(reply))+S.MAX_STATE)
        S.exclusive(ref,reply)
        row.update(status='VERIFIED',receipt=doc,received_at=S.now(),receipt_ref=str(ref.relative_to(root)),
                   receipt_sha256=S.digest(reply),native_receipt_state='VERIFIED',native_confirmation=method)
        S.atomic(path,row)


def native_reconcile_results(root, *, signer, opener_factory):
    """Resolve unknown POSTs first. A 404 permits only saved-raw replay later."""
    root=Path(root);queries=0
    with S.lock(root/'state/.core-result-upload.lock',wait=False):
        for path,row,request_path,raw,env in _native_result_rows(root):
            if row.get('native_receipt_state')=='NOT_FOUND_SAME_RAW_PENDING'and not _native_transport_expired(env):continue
            if queries>=32:return {'complete':False,'reason':'BOUNDED_RECEIPT_READ_BATCH','queries':queries}
            proof={}
            reply=native_signed_get('/api/research/result_receipt/'+row['producer_id']+'/'+row['result_sha256'],
                signer=signer,opener_factory=opener_factory,missing=True,missing_proof=proof);queries+=1
            if reply is not None:
                if _native_json(reply).get('duplicate')is not True:raise ValueError('native_receipt_GET_not_read_only')
                _native_result_verified(root,path,row,reply,method='SIGNED_RECEIPT_GET')
            else:
                if _native_transport_expired(env):
                    row=_native_prepare_result_refresh(root,path,row,request_path,raw,env,proof,signer)
                    request_path=Path(root)/row['native_saved_raw_ref'];raw=request_path.read_bytes()
                row.update(status='NEEDS_REPAIR',native_receipt_state='NOT_FOUND_SAME_RAW_PENDING',
                    native_saved_raw_ref=str(request_path.relative_to(root)),native_saved_raw_sha256=S.digest(raw),
                    native_receipt_checked_at=S.now(),hold_reason='NO_RESIGN_SAME_RAW_AFTER_FEEDBACK')
                S.atomic(path,row)
    return {'complete':True,'queries':queries}


def native_replay_saved_result(root, *, opener_factory):
    root=Path(root)
    with S.lock(root/'state/.core-result-upload.lock',wait=False):
        rows=_native_result_rows(root)
        for path,row,request_path,raw,env in rows:
            if row.get('native_receipt_state')!='NOT_FOUND_SAME_RAW_PENDING':
                return {'state':'WAIT_UNKNOWN_RECEIPT_INSPECTION'}
            if row.get('next_attempt_epoch',0)>__import__('time').time():return {'state':'SAVED_RAW_BACKOFF'}
            if row.get('native_saved_raw_sha256')!=S.digest(raw):raise ValueError('native_same_raw_changed')
            # Its exact authenticated bytes already exist. Never mint a nonce,
            # transport file, attempt identity or signature during reconciliation.
            try:
                reply=_native_post('/api/research/result',raw,opener_factory=opener_factory)
                _native_result_verified(root,path,row,reply,method='EXACT_SAVED_RAW_REPLAY')
            except Exception as exc:
                row.update(status='NEEDS_REPAIR',native_receipt_state='UNKNOWN',
                           hold_reason='SAME_RAW_POST_UNKNOWN_RECEIPT_GET_FIRST')
                capacity=False
                if isinstance(exc,urllib.error.HTTPError):
                    from pack_new import safe_upload_error
                    detail=safe_upload_error(exc);capacity=detail['category']=='CAPACITY'
                    if capacity:
                        failures=row.get('native_capacity_failures',0)+1
                        row.update(status='RETRY',native_capacity_failures=failures,last_error_detail=detail,
                            next_attempt_epoch=int(time.time()+min(3600,60*2**min(failures-1,6))),
                            hold_reason='SAME_RAW_CAPACITY_BACKOFF_RECEIPT_GET_FIRST')
                S.atomic(path,row)
                if capacity:
                    return {'state':'SAVED_RAW_CAPACITY_BACKOFF','result_sha256':row['result_sha256']}
                raise
            return {'state':'SAVED_RAW_CONFIRMED','result_sha256':row['result_sha256']}
    return None


def _feedback_repair_scope(root):
    # This runs under the existing three outbox fences and the feedback fence.
    # S.load is the read-only facade even for a split feedback store.
    state = S.load(root / 'state/feedback_consumed.json')
    if not isinstance(state, dict) or state.get('_feedback_record_errors'):
        raise ValueError('repair_feedback_state')
    meta = state.get('transport', {}).get('signed_cursor_v1', {})
    after = meta.get('fetch_cursor')
    if (type(meta.get('schema_version')) is not int or meta['schema_version'] != 1
            or type(after) is not int or not 0 <= after < 2**63
            or any(type(meta.get(k)) is not int or meta[k] != after for k in ('handled_cursor', 'remote_ack_cursor'))
            or 'pending_ack' not in meta or meta['pending_ack'] is not None
            or type(meta.get('actor')) is not str):
        raise ValueError('repair_cursor_unsettled')
    outbox = root / 'outbox'
    if not outbox.is_dir() or outbox.is_symlink():
        raise ValueError('repair_outbox_missing')
    scope = {'actor': meta['actor'], 'cursor': after}
    for key, pattern, identity in (('results', '*.result-queued', 'result_sha256'),
                                   ('packages', '*.queued', 'manifest_sha256')):
        count = 0
        for path in outbox.glob(pattern):
            row = S.load(path)
            if not isinstance(row, dict) or row.get('status') != 'VERIFIED' or row.get('native_refresh_pending') is not None:
                raise ValueError('repair_outbox_unsettled')
            receipt = row.get('receipt')
            if (not isinstance(receipt, dict) or receipt.get('status') != 'VERIFIED'
                    or not isinstance(row.get(identity), str) or receipt.get(identity) != row[identity]):
                raise ValueError('repair_receipt_unsettled')
            count += 1
        scope[key] = count
    return scope


def _feedback_repair_fences(root):
    locks = ExitStack()
    try:
        for name in ('result-upload', 'upload', 'result-queue', 'feedback'):
            locks.enter_context(S.lock(root / 'state' / ('.core-' + name + '.lock'), wait=False))
    except BaseException:
        locks.close()
        raise
    return locks


def _repair_feedback_get(root, control, prior, signer, opener_factory):
    import consume_feedback as F
    import re
    held = {'state': 'WAIT_NATIVE_TRANSPORT_REPAIR'}
    token = os.environ.get('QF_FEEDBACK_GET_REPAIR', '')
    if (not re.fullmatch('[0-9a-f]{64}:[0-9a-f]{64}', token)
            or token[:64] != S.digest(prior) or prior.get('error_signature') != '401:HTTPError'
            or prior.get('error') != 'HTTPError' or prior.get('failures') != 2):
        return held
    evidence = root / 'state/native_feedback_get_repair.json'
    try:
        with _feedback_repair_fences(root):
            record = S.load(evidence)
            if record is not None and (record.get('action') != token or record.get('phase') != 'PAGE_VERIFIED'):
                return held  # A claimed attempt without a durable reply is never resent.
            if S.load(control) != prior:
                return held
            try:
                scope = _feedback_repair_scope(root)
            except (TypeError, ValueError, AttributeError, KeyError):
                scope = None
            if scope is None or S.digest(scope) != token[65:]:
                if record is not None:
                    record.update(phase='PREIMAGE_CHANGED')
                    S.atomic(evidence, record)
                return held
            if record is None:
                record = {'action': token, 'hold': prior, 'scope': scope, 'phase': 'CLAIMED',
                          'claimed_at': S.now()}
                S.atomic(evidence, record)
                send = True
            else:
                send = False
        if send:
            path = '/api/research/feedback/' + str(scope['cursor']) + '/64'
            proof = {}
            try:
                raw = native_signed_get(path, signer=signer, opener_factory=opener_factory, proof=proof)
                page = F.validate_transport_page(_native_json(raw), scope['cursor'], 64)
                if page['ack_cursor'] != scope['cursor'] or page['producer_id'] != scope['actor']:
                    raise ValueError('repair_page_binding')
            except Exception as exc:
                reason = str(exc) if type(exc) is ValueError and re.fullmatch('[a-zA-Z0-9_]{1,100}', str(exc)) else type(exc).__name__
                record.update(phase='FAILED', reason=reason, http_status=getattr(exc, 'code', None), request=proof)
                if isinstance(exc, urllib.error.HTTPError):
                    try:
                        if exc.code == 401:
                            detail_raw = exc.read(513)
                            if len(detail_raw) <= 512:
                                detail = _native_json(detail_raw)
                                if detail in ({'detail': 'read_signature_required'}, {'detail': 'feedback_read_auth'}):
                                    record['response_detail'] = detail['detail']
                    except Exception:
                        pass  # Detail is optional. The original HTTP status and hold remain authoritative.
                    finally:
                        exc.close()
                S.atomic(evidence, record)
                return held
            record.update(phase='PAGE_VERIFIED', request=proof, response_utf8=raw.decode('utf-8'),
                          response_sha256=S.digest(raw), verified_at=S.now())
            S.atomic(evidence, record)
        with _feedback_repair_fences(root):
            if S.load(evidence) != record or record.get('hold') != prior or record.get('scope') != scope:
                return held
            current = S.load(control)
            if current != prior:
                # This caller no longer owns the hold. Another finisher or the
                # normal resident may already have advanced the control file.
                if (isinstance(current, dict) and current.get('state') == 'FEEDBACK_GET_REARMED'
                        and current.get('action') == token):
                    return current
                return held
            try:
                same = _feedback_repair_scope(root) == scope
            except (TypeError, ValueError, AttributeError, KeyError):
                same = False
            if not same:
                record.update(phase='PREIMAGE_CHANGED')
                S.atomic(evidence, record)
                return held
            # An already durable verified page can finish after a crash, without another request.
            raw = record['response_utf8'].encode('utf-8')
            page = F.validate_transport_page(_native_json(raw), scope['cursor'], 64)
            if (S.digest(raw) != record['response_sha256'] or page['ack_cursor'] != scope['cursor']
                    or page['producer_id'] != scope['actor']):
                return held
            S.sync_file(evidence, S.canonical(record) + b'\n')
            result = {'state': 'FEEDBACK_GET_REARMED', 'action': token, 'at': S.now()}
            S.atomic(control, result)
            return result
    except (OSError, TypeError, ValueError, AttributeError, KeyError):
        return held



def _observed_live_fee_successor(document, digest, scope, at):
    """The current quote can serve a signed successor only after its own live readback."""
    from generated_return_replay import _utc

    simulation = document.get('simulation', {})
    if type(simulation) is not dict:
        return False
    live = [row for row in simulation.get('prepared_runs', [])
            if row.get('mode') == 'LIVE' and row.get('status') in ('STARTING', 'RUNNING', 'UNVERIFIED')]
    if len(live) != 1 or live[0].get('package_sha256') != digest or live[0]['status'] != 'RUNNING':
        return False
    run_id = live[0].get('run_id')
    observations = [row for row in simulation.get('native_observations', [])
                    if row.get('package_sha256') == digest and row.get('run_id') == run_id]
    if not run_id or len(observations) != 1:
        return False
    row = observations[0]
    account = row.get('account_reconciliation') or {}
    try:
        return (row.get('run_status') == 'RUNNING' and row.get('runtime_state') == 'RUNNING_OBSERVED'
                and row.get('reconcile_state') == 'PASS' and row.get('fresh') is True
                and account.get('state') == 'PASS' and account.get('fresh') is True
                and (account.get('run_id'), account.get('package_sha256')) == (run_id, digest)
                and account.get('scope') == S.canonical(scope).decode()
                and _utc(row['source_at']) <= _utc(document['generated_at']) <= _utc(at) < _utc(row['valid_until']))
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def _native_execution_commission_inputs(root, inputs, *, signer, opener_factory, diagnostics=None, rule_pairs=None,
                                        policy_recheck=None, candidate_fee_stage=False, adopted_package=None):
    """Due-only original read inside the existing cycle; never rewrite pinned config."""
    import base64,re
    import forward_paper_prepare as P
    scope=inputs.pop('execution_commission_read',None)
    if scope is None:return inputs
    if type(candidate_fee_stage) is not bool or (candidate_fee_stage and rule_pairs is None):
        raise ValueError('native_current_commission_stage_scope')
    if adopted_package is not None and (not candidate_fee_stage or policy_recheck is not None
            or not isinstance(adopted_package,str) or not re.fullmatch('[0-9a-f]{64}',adopted_package)):
        raise ValueError('native_current_commission_adopted_scope')
    if 'execution_commission_path'in inputs:raise ValueError('native_current_commission_ambiguous')
    if (type(scope)is not dict or set(scope)!={'account_scope','reader_source_commit'}
            or type(scope['account_scope'])is not list or len(scope['account_scope'])!=3
            or scope['account_scope'][:2]!=['LIVE','binance']
            or not all(type(x)is str and x for x in scope['account_scope'])
            or not re.fullmatch('[0-9a-f]{40}',scope['reader_source_commit'])):
        raise ValueError('native_current_commission_read_scope')
    root=Path(root);template=inputs['commission_observations'] if rule_pairs is None else {'registered_rule_pairs':rule_pairs};at=S.now()
    actor=S.load(root/'handoff/HANDOFF.json')['producer_id']
    key=S.digest({'scope':scope,'producer_id':actor,'template':template})
    state_path=root/'state'/('native_execution_commission_candidate.json' if candidate_fee_stage
                            else 'native_execution_commission.json');prior=S.load(state_path,{})
    retry_at = prior.get('next_attempt_epoch', 0)
    # Older readers charged these two projection errors to the transport backoff.
    # Accept the original deadline whenever the prior read time cannot be proved.
    if (rule_pairs is not None and prior.get('scope_sha256') == key
            and prior.get('state') == 'UNKNOWN_RETAIN_ORIGINALS' and 'retry_basis' not in prior
            and prior.get('error') == 'ValueError'
            and prior.get('error_code') in ('generated_return_current_commission_scope','native_return_fee_packet_incomplete')):
        try:
            last_read = datetime.fromisoformat(prior['at'].replace('Z', '+00:00'))
            if last_read.tzinfo is not None:
                retry_at = min(retry_at, last_read.timestamp() + COMMISSION_REFRESH_LEAD_SECONDS)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            pass
    def projected(raw):
        if rule_pairs is not None:
            import generated_return_replay as replay
            _,gaps=replay.checked_quote(raw,scope,actor,rule_pairs,replay._utc(at))
            if gaps:raise ValueError('native_return_fee_packet_incomplete')
            return None
        return P.execution_commission_projection(raw,template,producer=actor,at=at,**scope)
    # The resident runtime root is read-only. Paper readers mount only this state subdirectory.
    public_path = root / 'state' / ('candidate_execution_commission' if candidate_fee_stage
                                    else 'paper_execution_commission') / 'CURRENT.json'

    def public(raw, *, locked=False):
        try:
            if locked:
                S.atomic_bytes(public_path, raw, 50_000)
            else:
                with S.lock(root/'state/.core-pack.lock', wait=False):
                    S.atomic_bytes(public_path, raw, 50_000)
        except (OSError,ValueError) as error:
            if diagnostics is not None:diagnostics['public_cache_error']=type(error).__name__
    cached = None

    def reuse_current(path, raw, costs):
        S.sync_file(path,raw)
        public(raw)
        return (dict(inputs,execution_commission_read=scope) if rule_pairs is not None else
                dict(inputs,execution_commission_path=str(path),commission_observations=costs))

    if policy_recheck is not None:
        fee_pin, wire_pin, validate = policy_recheck
        if (rule_pairs is None or signer is None or prior.get('scope_sha256') != key
                or (prior.get('original_ref') or {}).get('sha256') != fee_pin
                or (prior.get('transport_ref') or {}).get('sha256') != wire_pin):
            raise ValueError('native_return_policy_read_source_changed')
        # Reserve the attempt before the GET so interrupted/failed validation gets
        # the same bounded retry interval. Ordinary fee refresh ignores this marker.
        with S.lock(root/'state/.core-pack.lock', wait=False):
            if S.load(state_path, {}) != prior:
                raise ValueError('native_return_policy_read_source_changed')
            retry = prior.get('policy_recheck', {})
            if retry.get('next_attempt_epoch', 0) > time.time():
                raise ValueError('native_return_policy_read_backoff')
            failures = retry.get('failures', 0) + 1
            pending = {**prior, 'policy_recheck': {
                'failures': failures, 'next_attempt_epoch': int(time.time() + min(3600, 60*2**min(failures-1, 6)))}}
            S.atomic(state_path, pending)
    elif (prior.get('scope_sha256')==key and prior.get('original_ref')
          and prior.get('adopted_package') in (None, adopted_package)):
        try:
            ref=prior['original_ref'];path=root/'inbox/execution_commission'/(ref['sha256']+'.json')
            _,raw=P._raw(path)
            if len(raw)!=ref['bytes']or S.digest(raw)!=ref['sha256']:raise ValueError('native_current_commission_original_changed')
            costs=projected(raw)
            expiry=datetime.fromisoformat(json.loads(raw)['valid_until'].replace('Z','+00:00'))
            if (signer is None or (expiry-datetime.fromisoformat(at.replace('Z','+00:00'))).total_seconds()>COMMISSION_REFRESH_LEAD_SECONDS
                    or prior.get('early_probe_sha256')==ref['sha256']
                    or retry_at>time.time()):
                return reuse_current(path,raw,costs)
            cached=(path,raw,expiry)
        except (OSError,ValueError,KeyError):pass
    if prior.get('scope_sha256')==key and retry_at>time.time():
        raise ValueError('native_current_commission_backoff')
    # The old scope error carried no inner identity. Claim at most one early
    # classification read, including across concurrent calls or interruption.
    if (signer is not None and policy_recheck is None
            and retry_at < prior.get('next_attempt_epoch',0) and time.time() < prior['next_attempt_epoch']):
        with S.lock(root/'state/.core-pack.lock',wait=False):
            if S.load(state_path,{}) != prior:
                raise ValueError('native_current_commission_backoff')
            prior = dict(prior,retry_basis='LEGACY_PROJECTION_CHECK')
            S.atomic(state_path,prior)
    waiting_for_fee = False
    try:
        if signer is None:raise ValueError('native_current_commission_missing_signed_read')
        proof={};response=native_signed_get('/api/research/status',signer=signer,
            opener_factory=opener_factory or opener,proof=proof)
        document=_native_json(response)
        if document.get('producer_id')!=actor:raise ValueError('native_current_commission_read_actor')
        at=S.now()  # Includes source observations made while the GET was in flight.
        adopted = (adopted_package if adopted_package
                   and _observed_live_fee_successor(document,adopted_package,scope['account_scope'],at) else None)
        field = 'execution_commission_candidate' if candidate_fee_stage and not adopted else 'execution_commission'
        source=document.get(field,{})
        if source.get('state')!='AVAILABLE':raise ValueError('native_current_commission_unavailable')
        raw=base64.b64decode(source['body_base64'],validate=True)
        if len(raw)>MAX_RESPONSE or len(raw)!=source['bytes']or S.digest(raw)!=source['sha256']:
            raise ValueError('native_current_commission_read_original')
        try:
            costs=projected(raw)
        except ValueError as error:
            waiting_for_fee = rule_pairs is not None and str(error) in REGISTERED_FEE_WAIT_ERRORS
            raise
        path=root/'inbox/execution_commission'/(S.digest(raw)+'.json')
        refreshed_quote = policy_recheck is not None and S.digest(raw) != fee_pin
        if policy_recheck is not None:
            validate(document, datetime.fromisoformat(at.replace('Z','+00:00')))
            if refreshed_quote:
                retained_path=root/'inbox/execution_commission'/(fee_pin+'.json')
                _, retained=P._raw(retained_path)
                if (len(retained)!=prior['original_ref']['bytes'] or S.digest(retained)!=fee_pin
                        or P._commission_utc(json.loads(raw)['valid_until'])<=P._commission_utc(json.loads(retained)['valid_until'])):
                    raise ValueError('native_return_policy_read_fee_regressed')
        if cached is not None and datetime.fromisoformat(json.loads(raw)['valid_until'].replace('Z','+00:00'))<=cached[2]:
            old_path,old_raw,_=cached
            retained=projected(old_raw)
            # One early probe per retained original. The expired path still retries.
            S.atomic(state_path,{**prior,'early_probe_sha256':S.digest(old_raw)})
            return reuse_current(old_path,old_raw,retained)
        wire=base64.b64decode(proof.pop('http_wire_body_base64'),validate=True)
        wire_path=root/'inbox/execution_commission'/(S.digest(wire)+'.http.'+
            ('gz'if proof['http_content_encoding']=='gzip'else'json'))
        with S.lock(root/'state/.core-pack.lock'):
            if policy_recheck is not None and S.load(state_path, {}) != pending:
                raise ValueError('native_return_policy_read_source_changed')
            originals = [(wire_path,wire)]
            if policy_recheck is not None and not refreshed_quote:
                S.sync_file(path,raw)
            else:
                originals.append((path,raw))
            for target,body in originals:
                if target.exists():S.sync_file(target,body)
                else:S.atomic_bytes(target,body,MAX_RESPONSE)
            transport = {'path':str(wire_path.relative_to(root)),
                         'bytes':len(wire),'sha256':S.digest(wire),'proof':proof}
            if policy_recheck is not None:
                updated = dict(prior, original_ref={'bytes':len(raw),'sha256':S.digest(raw)}, transport_ref=transport)
                updated.pop('policy_recheck', None)
                S.atomic(state_path, updated)
                if refreshed_quote:
                    public(raw,locked=True)
            else:
                S.atomic(state_path,{'state':'RECEIVED','scope_sha256':key,'failures':0,'next_attempt_epoch':0,
                    'original_ref':{'bytes':len(raw),'sha256':S.digest(raw)},'transport_ref':transport,
                    **({'adopted_package':adopted} if adopted else {})})
                public(raw,locked=True)
        return (dict(inputs,execution_commission_read=scope) if rule_pairs is not None else
                dict(inputs,execution_commission_path=str(path),commission_observations=costs))
    except Exception as error:
        if isinstance(error,S.LockBusy) or policy_recheck is not None:raise
        code=str(error)if isinstance(error,ValueError)and re.fullmatch('[A-Za-z0-9_.:-]{1,120}',str(error))else type(error).__name__
        if cached is not None:
            old_path,old_raw,_=cached
            at=S.now()
            try:retained=projected(old_raw)
            except ValueError:pass  # The old packet may have expired while the GET was blocked.
            else:
                S.atomic(state_path,{**prior,'early_probe_sha256':S.digest(old_raw),'early_probe_error':code})
                return reuse_current(old_path,old_raw,retained)
        if waiting_for_fee:
            state = 'WAIT_REGISTERED_FEE_ORIGINAL'
            failures = 0
            deadline = time.time()+COMMISSION_REFRESH_LEAD_SECONDS
        else:
            state = 'UNKNOWN_RETAIN_ORIGINALS'
            failures = prior.get('failures',0)+1 if prior.get('scope_sha256')==key else 1
            deadline = int(time.time()+min(3600,60*2**min(failures-1,6)))
        S.atomic(state_path,{**prior,'state':state,'scope_sha256':key,
            'retry_basis':'FEE_PROJECTION' if waiting_for_fee else 'FAILURE',
            'failures':failures,'error':type(error).__name__, 'error_code':code,
            'at':S.now(), 'next_attempt_epoch':deadline})
        raise


def _native_paper_mount(version):
    from producer.paper_forward_comparison import PAPER_EXPERIMENT_STATE, PAPER_SHARED_STATE

    return {'2026.10': PAPER_SHARED_STATE, '2026.11': PAPER_EXPERIMENT_STATE}[version]


def _native_shadow_ready(manifest, package, prepared_sha256, *, paper_engine='2026.10', development=False):
    """Read the exact Root publications from the selected readonly paper mount."""
    from executor.account_native_client import MINI_PAPER_ENGINES, paper_run_id
    from feedback_state import _json
    from producer.freqai_research import _commission_utc
    from producer.paper_forward_comparison import _protected_paper_bytes

    try:
        engine = MINI_PAPER_ENGINES[paper_engine]
        root = _native_paper_mount(paper_engine)
        base = root/package/package
        directory = base/'control'
        run = paper_run_id(package, paper_engine)
        if (S.digest(manifest) != package or not os.statvfs(root).f_flag & os.ST_RDONLY
                or directory.resolve() != directory):
            return None
        for path in (root.parent, root, base.parent, base, directory):
            info = path.stat()
            if info.st_uid != 0 or info.st_mode & 0o022 or not path.is_dir():
                return None
        ready_raw = _protected_paper_bytes(directory/'shadow_ready.json', 0, 4096)
        ready = _json(ready_raw)
        raw = _protected_paper_bytes(directory/'entry_gate.json', 0, MAX_RESPONSE)
        gate = _json(raw)
        public = ready['public_config_sha256']
        expected = dict(schema_version=1, state='RUNNING_KEYLESS_TEST', run_id=run,
            package_sha256=package, prepared_sha256=prepared_sha256, public_config_sha256=public,
            control_sha256=S.digest(raw), observed_at=gate['observed_at'], valid_until=gate['valid_until'],
            engine=paper_engine, engine_image=engine['image'], dry_run=True, exchange_credentials_present=False)
        unsigned = _json(manifest)
        observed, until = map(_commission_utc, (gate['observed_at'], gate['valid_until']))
        now = datetime.now(timezone.utc)
        if (S.canonical(ready) != S.canonical(expected) or not re.fullmatch('[0-9a-f]{64}', public)
                or (gate['run_id'],gate['package_sha256'],gate['reconciliation']) != (run,package,'PASS')
                or not _commission_utc(unsigned['generated_at']) <= observed <= now < min(until,_commission_utc(unsigned['expires_at']))
                or (until-observed).total_seconds() > 15):
            return None
        if paper_engine == '2026.11':
            account = gate['account_gate']
            if (gate['new_entries_allowed'] is not True or account['live_enabled'] is not False
                    or account['scope_run_ids'] != [run]
                    or json.loads(account['scope']) != ['TEST','binance',run.upper()]):
                return None
        arm = dict(run_id=run, public_config_sha256=public)
        if development:
            if paper_engine != '2026.11':
                return None
            cfg_raw = _protected_paper_bytes(base/'input/public_config.json', 0, 16000)
            if S.digest(cfg_raw) != public:
                return None
            arm.update(ready_original=ready_raw.decode(), control_original=raw.decode(),
                       public_original=cfg_raw.decode())
        return arm
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None


def _unsigned_paper_unstarted(root, package_id, *, paper_engine='2026.10'):
    """Read the immutable request and establish absence of any claimed book."""
    import stat
    from forward_paper_prepare import _raw

    shared = _native_paper_mount(paper_engine)
    try:
        for directory in (shared.parent, shared):
            identity = directory.lstat()
            if (directory.resolve() != directory or not stat.S_ISDIR(identity.st_mode)
                    or identity.st_uid != 0 or identity.st_mode & 0o022
                    or not os.statvfs(directory).f_flag & os.ST_RDONLY):
                return None
        _, raw = _raw(root/'freeze/forward_signing'/(package_id+'.json'))
    except FileNotFoundError:
        return None
    request = json.loads(raw)
    if set(request) != {'unsigned_manifest', 'shadow_arm'} or request['shadow_arm'] is not None:
        return None
    manifest = request['unsigned_manifest']
    if manifest.get('test') is not True or 'signature' in manifest:
        return None
    digest = S.digest(C.canonical_bytes(manifest))
    package = root/'packages'/package_id
    for target in (package, package.with_suffix('.zip'), root/'outbox'/(package_id+'.queued'), shared/digest):
        try:
            target.lstat()
        except FileNotFoundError:
            continue
        return None
    return manifest, S.digest(raw)


def _confirmed_paper_manifest(raw, digest, signer):
    manifest = json.loads(raw)
    signature = manifest.pop('signature')
    unsigned = C.canonical_bytes(manifest)
    if S.digest(unsigned) != digest or not C.verify_hex(signer.public_key(), signature, unsigned):
        raise ValueError('native_paper_predecessor_manifest_changed')
    return manifest, unsigned


def _equal_expiry_running_predecessor(root, selection_id, origin, pending, signer, **paper_binding):
    """Require a confirmed, currently ready earlier paper of this registration."""
    from forward_paper_prepare import _raw
    from producer.freqai_research import _commission_utc

    expiry = _commission_utc(pending['expires_at'])
    if expiry <= datetime.now(timezone.utc):
        return None
    selection_dir = root/'state/native_paper_selections'
    for path in selection_dir.glob(selection_id+'.*.json'):
        _, raw = _raw(path)
        previous = json.loads(raw)
        if previous.get('selection_id') != selection_id or previous.get('origin_trial_record_id') != origin:
            continue
        checkpoint, prepared = previous['checkpoint_id'], previous['prepared_sha256']
        if (not all(isinstance(pin,str) and re.fullmatch('[0-9a-f]{64}',pin) for pin in (checkpoint,prepared))
                or path.name != selection_id+'.'+checkpoint+'.json'):
            raise ValueError('native_paper_predecessor_selection_changed')
        package_id = pending['producer_id']+'-forward-'+checkpoint[:32]
        if previous['package_id'] != package_id:
            raise ValueError('native_paper_predecessor_identity_changed')
        row = S.load(root/'outbox'/(package_id+'.queued'), {})
        if (row.get('native_package_state') != 'CONFIRMED' or row.get('status') not in _NATIVE_PACKAGE_FINAL
                or row.get('package_id') != package_id or row.get('checkpoint_id') != checkpoint):
            continue
        deadline = row.get('not_after')
        if deadline is not None and _commission_utc(deadline).replace(microsecond=0) != expiry:
            continue
        digest, receipt_sha = row['manifest_sha256'], row['receipt_sha256']
        if not all(isinstance(pin,str) and re.fullmatch('[0-9a-f]{64}',pin) for pin in (digest,receipt_sha)):
            raise ValueError('native_paper_predecessor_receipt_identity')
        _, receipt_raw = _raw(root/'outbox/package_receipts'/(receipt_sha+'.json'))
        receipt = json.loads(receipt_raw)
        if (S.digest(receipt_raw) != receipt_sha or receipt != row['receipt']
                or receipt['manifest_sha256'] != digest or receipt['receipt_id'] != 'package-'+digest):
            raise ValueError('native_paper_predecessor_receipt_changed')
        _, raw = _raw(root/'packages'/package_id/'manifest.json')
        manifest, unsigned = _confirmed_paper_manifest(raw, digest, signer)
        if (_commission_utc(manifest['expires_at']) == expiry
                and _commission_utc(manifest['generated_at']) <= _commission_utc(pending['generated_at'])
                and _native_shadow_ready(unsigned, digest, prepared, **paper_binding) is not None):
            return manifest['expires_at']
    return None


def _next_native_paper_selection(root, inputs, selection_id, *, previous=None, successor_after=None,
                                 confirm_unsigned=None):
    """Reserve one not-yet-signed checkpoint before its original publisher runs."""
    import forward_paper_prepare as P
    from continuing_plan import _safe

    root = Path(root)
    path = root/'state'/'native_paper_selections'/(selection_id+'.json')
    if path.parent.resolve() != path.parent or path.is_symlink():
        raise ValueError('native_paper_selection_path')
    registration_identity = (inputs.get('eligibility_inputs') or {}).get('registration_identity')
    _, expected_origin, _ = P.E._registration(registration_identity)
    prior = S.load(path)
    if prior is None and previous is not None:
        raise ValueError('native_paper_selection_changed')
    if prior is not None:
        selection_keys = {'package_id','checkpoint_id','prepared_sha256'}
        if (type(prior) is not dict or set(prior) != selection_keys|{'selection_id','origin_trial_record_id'}
                or prior['selection_id'] != selection_id
                or type(prior['package_id']) is not str
                or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',prior['package_id'])
                or not all(isinstance(prior[key], str) and re.fullmatch('[0-9a-f]{64}', prior[key])
                           for key in ('checkpoint_id','prepared_sha256','origin_trial_record_id'))):
            raise ValueError('native_paper_selection_identity')
        matches = prior['origin_trial_record_id'] == expected_origin
        if matches and registration_identity is not None:
            marker = root/'freeze'/'forward'/(expected_origin+'-'+prior['checkpoint_id'])/'PREPARED.json'
            _, original_marker = P._raw(marker)
            matches = (S.digest(original_marker) == prior['prepared_sha256']
                and json.loads(original_marker)['read_plan_inputs'].get('registration_identity') == registration_identity)
        if not matches:
            return None, dict(state='WAIT_PRIOR_PAPER_REGISTRATION', package_id=prior['package_id'],
                missing=['finish_prior_selection_under_original_configuration_then_use_distinct_selection'])
        current = {key:prior[key] for key in selection_keys}
        if previous is None:
            return current, None
        if current != previous:
            raise ValueError('native_paper_selection_changed')

    prepared = P.prepare(root, **inputs, successor_after=successor_after)
    kw = prepared.get('publish_kwargs')
    if prepared['state'] not in ('PREPARED_UNSIGNED','PREPARED_SIGNED_RECOVERY') or kw is None:
        return None, prepared
    package = kw['package_id']
    metadata = kw['outbox_metadata']
    marker = _safe(root,metadata['deployment_ref']['path']).with_name('PREPARED.json')
    with S.lock(root/'state/.core-pack.lock'):
        if S.load(path) != prior:
            raise ValueError('native_paper_selection_changed')
        if confirm_unsigned is not None and (prepared['state'] != 'PREPARED_UNSIGNED' or not confirm_unsigned()):
            return None, dict(state='WAIT_ORIGINAL_UNSIGNED_PAPER', package_id=prior['package_id'],
                              missing=['unclaimed_unsigned_selection_proof'])
        directory = root/'packages'/package
        receipt = root/'outbox'/(package+'.queued')
        shadow = root/'freeze'/'forward_signing'/(package+'.json')
        # The current package may have been signed by the ordinary path just
        # before an interruption. Recover that original before reserving another.
        if directory.is_dir() and not directory.is_symlink() and not any(
                os.path.lexists(file) for file in (receipt, shadow)):
            return None, dict(prepared,state='PREPARED_SIGNED_RECOVERY')
        if any(os.path.lexists(file) for file in (directory,directory.with_suffix('.zip'),receipt,shadow)):
            return None, dict(state='WAIT_NEXT_UNSIGNED_FREEZE',package_id=package,
                missing=['current_candidate_has_original_publication'])
        if prepared['state'] == 'PREPARED_SIGNED_RECOVERY':
            return None, dict(state='NEEDS_EVIDENCE',package_id=package,
                missing=['signed_package_original_missing'])
        origin, checkpoint = metadata['origin_trial_record_id'],metadata['checkpoint_id']
        if (origin != expected_origin
                or not all(re.fullmatch('[0-9a-f]{64}',value) for value in (origin,checkpoint))
                or marker != root/'freeze'/'forward'/(origin+'-'+checkpoint)/'PREPARED.json'
                or marker.is_symlink() or marker.parent.resolve() != marker.parent):
            raise ValueError('native_paper_selection_marker')
        history = path.with_name(selection_id+'.'+checkpoint+'.json')
        if os.path.lexists(history) or (prior is not None and prior['checkpoint_id'] == checkpoint):
            return None, dict(state='WAIT_NEXT_UNSIGNED_FREEZE',package_id=package,
                missing=['current_candidate_was_already_selected'])
        selected = dict(package_id=package,checkpoint_id=checkpoint,prepared_sha256=S.file_hash(marker))
        record = dict(selected,selection_id=selection_id,origin_trial_record_id=origin)
        if prior is None:
            S.exclusive(path,S.canonical(record))
        else:
            # The Host may still be draining the prior runner. Its copied
            # selection must be durable before the publisher points ahead.
            S.exclusive(path.with_name(selection_id+'.'+prior['checkpoint_id']+'.json'),path.read_bytes())
            S.atomic(path,record)
    return selected, None


def _registered_return_generation(root, prereg, signer, now, *, active_handoff=False):
    """Resolve the current original, or a single successor to its proven, expired delivery."""
    from continuing_plan import _safe
    import pack_new

    if type(active_handoff) is not bool:
        raise ValueError('return_prepare_active_handoff_scope')
    if not isinstance(prereg,str) or not re.fullmatch('[0-9a-f]{64}',prereg):
        raise ValueError('return_prepare_root_selection_identity')
    path = _safe(root,'state/native_paper_selections/'+prereg+'.json')
    selected = S.load(path)
    if selected is None:
        if active_handoff:
            raise ValueError('return_prepare_active_predecessor_missing')
        return None
    ck = selected['checkpoint_id']
    if (selected['selection_id'] != prereg or not re.fullmatch('[0-9a-f]{64}',ck)
            or not re.fullmatch('[0-9a-f]{64}',selected['prepared_sha256'])):
        raise ValueError('return_prepare_predecessor_selection')
    area = _safe(root,'freeze/forward/return-'+ck)
    marker = _safe(root,str((area/'PREPARED.json').relative_to(root)))
    if not marker.is_file() or S.file_hash(marker) != selected['prepared_sha256']:
        raise ValueError('return_prepare_root_selection_changed')
    kw = S.load(marker)['publish_kwargs']
    meta = kw['outbox_metadata']
    package = kw['producer_id']+'-forward-'+ck[:32]
    if (kw['package_id'] != selected['package_id'] or package != selected['package_id']
            or meta['origin_trial_record_id'] != selected['origin_trial_record_id']
            or meta['prereg_ref']['sha256'] != prereg or meta['checkpoint_id'] != ck):
        raise ValueError('return_prepare_predecessor_selection')
    ref = meta['deployment_ref']
    deployment = _safe(root,ref['path'])
    if deployment != area/'deployment.json' or S.file_hash(deployment) != ref['sha256']:
        raise ValueError('return_prepare_predecessor_deployment')
    deployed = S.load(deployment)
    current = deployed.get('registered_predecessor')
    if active_handoff and isinstance(current,dict) and current.get('handoff') == 'ACTIVE_CONFIRMED_V1':
        # Once the successor selection exists, its original predecessor remains
        # its checkpoint until ordinary expiry and receipt recovery allow a
        # renewal. A persistent staging flag must not request another early hop.
        if now < datetime.fromisoformat(kw['not_after'].replace('Z','+00:00')):
            return current
        active_handoff = False
    if (not active_handoff and now < datetime.fromisoformat(
            deployed.get('signing_fee_valid_until',kw['not_after']).replace('Z','+00:00'))):
        return current

    row = S.load(_safe(root,'outbox/'+package+'.queued'), {})
    state = row.get('native_package_state')
    absent = state == 'EXPIRED_ABSENT_NO_RESIGN'
    if not absent and not (state == 'CONFIRMED' and row.get('status') in {'VERIFIED','DRYRUN','LIVE'}):
        if active_handoff:
            raise ValueError('return_prepare_original_delivery_inspect')
        return current
    digest = row['manifest_sha256']
    if (row['package_id'] != package or row['checkpoint_id'] != ck or row['deployment_ref'] != ref
            or row['not_after'] != kw['not_after'] or row['kind'] != 'NATIVE_FORWARD_PAPER_TEST_PACKAGE'):
        raise ValueError('return_prepare_predecessor_outbox')
    raw_manifest = _safe(root,'packages/'+package+'/manifest.json').read_bytes()
    unexpired = now < datetime.fromisoformat(json.loads(raw_manifest)['expires_at'].replace('Z','+00:00'))
    if unexpired and (not active_handoff or absent):
        if active_handoff:
            raise ValueError('return_prepare_original_delivery_inspect')
        return current
    archive = pack_new._archive_identity(root,row)
    import zipfile
    with zipfile.ZipFile(archive) as z:
        raw = z.read('manifest.json')
    manifest, _ = _confirmed_paper_manifest(raw,digest,signer)
    if (raw != raw_manifest
            or manifest['strategy_class'] != 'QFFrozenReturnCostProbe' or manifest['producer_id'] != kw['producer_id']
            or manifest['package_version'] != kw['package_version']
            or datetime.fromisoformat(manifest['generated_at'].replace('Z','+00:00')) > now):
        raise ValueError('return_prepare_predecessor_manifest')
    if absent:
        pin = row['native_negative_read_sha256']
        filename = pin+'.negative.json'
        ref = row['native_negative_read_ref']
    else:
        pin = row['receipt_sha256']
        filename = pin+'.json'
        ref = row['receipt_ref']
    if (not re.fullmatch('[0-9a-f]{64}',pin) or ref != 'outbox/package_receipts/'+filename
            or S.file_hash(_safe(root,ref)) != pin):
        raise ValueError('return_prepare_predecessor_receipt')
    proof = S.load(root/ref)
    if absent:
        request = dict(proof['request'])
        signature = request.pop('signature')
        if (proof['http_status'] != 404 or proof['body'] != {'detail':'research_package_not_received'}
                or json.loads(proof['body_utf8']) != proof['body'] or S.digest(proof['body_utf8'].encode()) != proof['body_sha256']
                or request['path'] != '/api/research/package_receipt/'+kw['producer_id']+'/'+digest
                or request['method'] != 'GET' or request['domain'] != 'qf.research.read.v1'
                or request['producer_id'] != kw['producer_id'] or request['query'] != ''
                or not C.verify_hex(signer.public_key(),signature,C.canonical_bytes(request))
                or datetime.fromisoformat(proof['received_at'].replace('Z','+00:00'))
                   < datetime.fromisoformat(row['native_send_intent_at'].replace('Z','+00:00'))):
            raise ValueError('return_prepare_predecessor_negative_receipt')
    elif (proof != row['receipt'] or proof['manifest_sha256'] != digest
            or proof['receipt_id'] != 'package-'+digest or proof['status'] != row['status']):
        raise ValueError('return_prepare_predecessor_receipt')
    result = dict(checkpoint_id=ck, prepared_sha256=selected['prepared_sha256'], manifest_sha256=digest,
                  receipt_sha256=pin, expires_at=manifest['expires_at'])
    if unexpired:
        result.update(handoff='ACTIVE_CONFIRMED_V1',not_before=manifest['generated_at'])
    return result


def _fixed_return_paper_selection(root, prepared, prereg_sha, *, signed, predecessor=None):
    """Bind one future-window registration to its own Host selection, never to a moving latest."""
    from continuing_plan import _safe
    kw = prepared['publish_kwargs']
    meta = kw['outbox_metadata']
    checkpoint = meta['checkpoint_id']
    origin = meta['origin_trial_record_id']
    if not all(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)
               for value in (prereg_sha, checkpoint, origin)):
        raise ValueError('return_prepare_root_selection_identity')
    directory = 'freeze/forward/return-'+checkpoint+'/'
    marker = _safe(root,directory+'PREPARED.json')
    ref = meta['deployment_ref']
    if (ref['path'] != directory+'deployment.json' or S.file_hash(_safe(root,ref['path'])) != ref['sha256']
            or kw['package_id'] != kw['producer_id']+'-forward-'+checkpoint[:32]
            or meta['prereg_ref']['sha256'] != prereg_sha):
        raise ValueError('return_prepare_root_selection_identity')
    raw = marker.read_bytes()
    body = json.loads(raw)
    if (body.get('body_sha256') != S.digest({k:v for k,v in body.items() if k!='body_sha256'})
            or body.get('publish_kwargs') != {k:v for k,v in kw.items() if k!='files'}):
        raise ValueError('return_prepare_root_selection_checkpoint')
    item = dict(selection_id=prereg_sha,origin_trial_record_id=origin,checkpoint_id=checkpoint,
                package_id=kw['package_id'],prepared_sha256=S.digest(raw))
    path = _safe(root, 'state/native_paper_selections/'+prereg_sha+'.json')
    with S.lock(root/'state/.core-pack.lock'):
        if os.path.lexists(path):
            prior = S.load(path)
            if prior != item:
                if signed or prior['selection_id'] != prereg_sha or prior['origin_trial_record_id'] != origin:
                    raise ValueError('return_prepare_root_selection_changed')
                replacements = prepared.get('unsigned_replacements') or ()
                start = next((i for i, step in enumerate(replacements)
                              if step['checkpoint_id'] == prior['checkpoint_id']), None)
                if start is not None:
                    from generated_return_package import _require_absent_delivery

                    chain = replacements[start:]
                    if (prior['package_id'] != chain[0]['package_id']
                            or prior['prepared_sha256'] != chain[0]['prepared_sha256']
                            or kw['package_version'] != chain[-1]['next_version']
                            or any(first['next_version'] != second['original_version']
                                   for first, second in zip(chain, chain[1:]))):
                        raise ValueError('return_prepare_root_selection_changed')
                    for step in chain:
                        old = 'freeze/forward/return-'+step['checkpoint_id']+'/'
                        if (S.load(_safe(root,old+'UNSIGNED_REPLACEMENT.json')) != step
                                or S.file_hash(_safe(root,old+'PREPARED.json')) != step['prepared_sha256']):
                            raise ValueError('return_prepare_root_selection_changed')
                        _require_absent_delivery(root, step['package_id'])
                elif (predecessor is None or prior['checkpoint_id'] != predecessor['checkpoint_id']
                        or prior['prepared_sha256'] != predecessor['prepared_sha256']
                        or S.load(_safe(root,ref['path'])).get('registered_predecessor') != predecessor):
                    raise ValueError('return_prepare_root_selection_changed')
                S.exclusive(path.with_name(prereg_sha+'.'+prior['checkpoint_id']+'.json'),path.read_bytes())
                S.atomic(path,item)
        elif signed:
            raise ValueError('return_prepare_root_selection_missing')
        else:
            S.exclusive(path,S.canonical(item))
    return item['prepared_sha256']


def native_prepare_forward_paper(root, *, signer=None, opener_factory=None, shadow_provider=None):
    """Original prepare/publisher transaction; failure cannot stop other transport."""
    report=dict(state='NO_FORWARD_PREPARE_INPUTS',missing=[],package_id=None,reused=False)
    root = Path(root)
    try:
        path=root/'config/forward_prepare.json'
        if not path.exists():return report
        import forward_paper_prepare as P
        inputs=S.load(path)
        prospective = 'development_paper_shadow' in inputs
        standalone = prospective and set(inputs) == {'development_paper_shadow','development_sample_sha256','paper_engine'}
        if prospective and (inputs.pop('development_paper_shadow') is not True or inputs.get('paper_engine') != '2026.11'
                or not (standalone or 'generated_return_selection' in inputs)):
            return dict(report, state='NEEDS_EVIDENCE', missing=['native_development_paper_selection'])
        if 'development_sample_sha256' in inputs:
            pin = inputs.pop('development_sample_sha256')
            from pack_new import publish_development_sample
            try:
                result = publish_development_sample(root, pin, signer=signer, prospective=prospective)
            except S.LockBusy:
                result = {'state': 'WAIT_PACKAGE_LOCK'}
            except (OSError, ValueError, KeyError, TypeError) as error:
                reason = str(error)
                allowed = r'[a-z0-9_]+' if prospective else r'development_[a-z_]+'
                result = {'state': 'DEVELOPMENT_PACKAGE_INSPECT',
                          'error': reason if re.fullmatch(allowed, reason) else type(error).__name__}
            if standalone:
                return dict(report,state=result['state'],package_id=result.get('package_id'),development_sample=result)
            report['development_sample'] = result
        elif prospective:
            return dict(report, state='NEEDS_EVIDENCE', missing=['native_development_paper_selection'])
        generated_return = 'generated_return_selection' in inputs
        candidate_fee_stage=inputs.pop('candidate_fee_stage',False)
        if type(candidate_fee_stage) is not bool or (candidate_fee_stage and not generated_return):
            raise ValueError('native_current_commission_stage_scope')
        if generated_return:
            if ('paper_shadow' in inputs or 'paper_shadow_rollover' in inputs
                    or inputs['generated_return_selection'] is None):
                return dict(report, state='NEEDS_EVIDENCE', missing=['native_return_mixed_selection'])
        rollover = inputs.pop('paper_shadow_rollover',False)
        if 'paper_shadow' in inputs:
            selection = inputs.pop('paper_shadow')
            if type(selection) is not dict:
                raise ValueError('native_paper_shadow_selection')
            if set(selection) == {'selection_id'}:
                request_id = selection['selection_id']
                if type(request_id) is not str or not re.fullmatch('[0-9a-f]{64}',request_id):
                    raise ValueError('native_paper_selection_id')
            elif (type(selection.get('package_id')) is not str
                    or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',selection['package_id'])):
                raise ValueError('native_paper_shadow_selection')
        else:
            selection = None
        paper_engine = inputs.get('paper_engine', P.E.LEGACY_CAPTURE_ENGINE)
        paper_binding = {} if paper_engine == P.E.LEGACY_CAPTURE_ENGINE else {'paper_engine':paper_engine}
        automatic_paper_selection = selection is not None and set(selection) == {'selection_id'}
        if paper_engine == '2026.11' and (shadow_provider is not None
                or (selection is not None and not automatic_paper_selection)):
            return dict(report, state='NEEDS_EVIDENCE', missing=['native_forward_ft11_root_shadow_required'])
        if type(rollover) is not bool or rollover and not automatic_paper_selection:
            raise ValueError('native_paper_rollover_selection')
        if not generated_return:
            inputs=_native_execution_commission_inputs(root,inputs,signer=signer,opener_factory=opener_factory,diagnostics=report)
        registration_identity = (inputs.get('eligibility_inputs') or {}).get('registration_identity')
        if inputs.get('execution_probe')is not None and not generated_return:
            P.E.probe_scope(inputs['execution_probe'],registration_identity=registration_identity)
            report['purpose']=P.E.PROBE_KIND

        def publish(prepared, *, marker=None, provider=None):
            kw = prepared.get('publish_kwargs') or {}
            report.update(state=prepared['state'], missing=prepared['missing'],
                package_id=prepared.get('package_id') or kw.get('package_id'), reused=prepared.get('reused',False))
            if signer is None or prepared['state'] not in ('PREPARED_UNSIGNED','PREPARED_SIGNED_RECOVERY'):
                return None
            recover_only = prepared['state']=='PREPARED_SIGNED_RECOVERY'
            if paper_engine == '2026.11' and marker is None:
                if not recover_only and not generated_return:
                    report.update(state='NEEDS_EVIDENCE',missing=['native_forward_ft11_root_shadow_required'])
                    return None
                # For generated returns the fixed checkpoint names the unsigned request.
                # Both fresh and recovered signatures require its own Root paper arm.
                if generated_return:
                    marker = _fixed_return_paper_selection(root,prepared,
                        inputs['generated_return_selection']['prereg_sha256'],signed=recover_only,predecessor=return_predecessor)
                else:
                    from continuing_plan import _safe
                    deployment = _safe(root,kw['outbox_metadata']['deployment_ref']['path'])
                    _, raw_marker = P._raw(deployment.with_name('PREPARED.json'))
                    marker = S.digest(raw_marker)
            import pack_new,consume_feedback
            registration={}
            def before_outbox(directory, manifest, digest, *, shadow_arm=None):
                if recover_only and paper_engine == '2026.11':
                    from executor.account_native_client import paper_run_id
                    if not shadow_arm or shadow_arm.get('run_id') != paper_run_id(digest, paper_engine):
                        raise ValueError('native_paper_shadow_recovery_run_changed')
                registration.update(consume_feedback.freeze_forward_package_replay(
                    root,prepared,directory,manifest,digest,shadow_arm=shadow_arm))
            if marker is not None:
                def provider(raw_manifest, manifest_sha256):
                    return _native_shadow_ready(raw_manifest, manifest_sha256, marker, **paper_binding)
            check_shadow = None
            if provider is not None:
                pairs = json.loads(kw['files']['config_fragment.json'])['pairs']

                def check_shadow(raw_manifest, manifest_sha256):
                    arm = provider(raw_manifest, manifest_sha256)
                    if arm is not None:
                        if generated_return and paper_engine == '2026.11':
                            from generated_return_replay import check_signing_arm
                            check_signing_arm(arm, manifest_sha256, paper_engine)
                            if prepared.get('before_arm') is not None:
                                # Validate and persist the fresh observation before registering a sign intent.
                                prepared['before_arm'](datetime.now(timezone.utc))
                                # Saving a full original can outlive the 15-second custody gate.
                                latest = provider(raw_manifest, manifest_sha256)
                                if latest is None:
                                    return None
                                if latest != arm:
                                    raise ValueError('return_prepare_signing_arm_changed')
                        else:
                            consume_feedback.validate_nr_shadow_arm(arm, pairs)
                    return arm

            row=pack_new.publish_frozen(root,signer=signer,before_outbox=before_outbox,shadow_provider=check_shadow,
                require_prospective=marker is not None, recover_only=recover_only,
                before_sign=prepared.get('before_sign'),
                report_expired_recovery=generated_return or paper_engine == '2026.11', **kw)
            report.update(state='FORWARD_PACKAGE_'+row['status'],package_id=row['package_id'])
            report['replay_registration']=registration
            if paper_engine == '2026.11' and row.get('native_package_state')=='EXPIRED_ABSENT_NO_RESIGN':
                report.update(state='FORWARD_PACKAGE_EXPIRED_NO_RESIGN',missing=[])
            elif row['status']=='SIGNED_EXPIRED_NOT_QUEUED':
                report['missing']=['signed_original_expired_before_queue']
            elif row.get('signed_expired') and row['status'] not in _NATIVE_PACKAGE_FINAL:
                report.update(state='FORWARD_PACKAGE_EXPIRED_EXISTING_RECEIPT',
                              missing=['inspect_original_delivery_receipt'], original_status=row['status'])
            if row['status']=='WAIT_SHADOW':
                report['missing']=['independent_pre_sign_paper_arm']
            return row

        if automatic_paper_selection:
            if signer is None:
                return dict(report,state='WAIT_NATIVE_PAPER_SIGNER')
            selection, waiting = _next_native_paper_selection(root,inputs,selection['selection_id'])
            if waiting is not None:
                publish(waiting)
                return report

        if selection is not None and 'checkpoint_id' in selection:
            if set(selection) != {'package_id','prepared_sha256','checkpoint_id'}:
                raise ValueError('native_paper_shadow_selection')
            package_id = selection['package_id']
            package = Path(root)/'packages'/package_id
            receipt = Path(root)/'outbox'/(package_id+'.queued')
            signed_files = (package, package.with_suffix('.zip'), receipt)
            pending = Path(root)/'freeze'/'forward_signing'/(package_id+'.json')
            fields = ('package_version','strategy_class','execution_probe','runtime_commission',
                      'execution_commission_path','paper_engine')
            resume_inputs = {key: inputs[key] for key in fields if key in inputs}
            if registration_identity is not None:
                resume_inputs['registration_identity'] = registration_identity
            risk_original_sha256=P.E.configured_drawdown_policy_digest(inputs.get('eligibility_inputs') or {})
            if risk_original_sha256 is not None:
                resume_inputs['risk_original_sha256']=risk_original_sha256

            def terminal(row):
                if not row or row.get('package_id') != package_id or row.get('checkpoint_id') != selection['checkpoint_id']:
                    return False
                if row.get('native_package_state') == 'EXPIRED_ABSENT_NO_RESIGN':
                    return True
                return (row.get('native_package_state') == 'CONFIRMED' and row['status'] in _NATIVE_PACKAGE_FINAL
                    and (row.get('receipt') or {}).get('manifest_sha256') == row['manifest_sha256'])

            selected = None
            equal_expiry = confirm_unsigned = None
            try:
                selected = P.resume_selected(root, selection, **resume_inputs)
            except (OSError, ValueError, KeyError, TypeError) as error:
                reason=str(error) if isinstance(error,P.E.MissingOriginal) else type(error).__name__
                report.update(state='NEEDS_EVIDENCE', package_id=package_id, missing=[reason])
                # A read or profile failure must not discard an original attempt whose
                # signature or receipt could still be recovered.
                if (rollover or any(os.path.lexists(file) for file in (*signed_files, pending))) and not terminal(S.load(receipt)):
                    return report
            else:
                # A publication error may leave an original signature or receipt.
                # Let the existing outer error path retain it before preparing anything else.
                row = publish(selected, marker=selection['prepared_sha256'])
                awaiting_unsigned_paper = (automatic_paper_selection and row is not None
                    and row['status']=='WAIT_SHADOW' and not any(os.path.lexists(file) for file in signed_files))
                if rollover and awaiting_unsigned_paper:
                    unstarted = _unsigned_paper_unstarted(root, package_id, **paper_binding)
                    if unstarted is None:
                        return report
                    _, origin, _ = P.E._registration(registration_identity)
                    equal_expiry = _equal_expiry_running_predecessor(
                        root, request_id, origin, unstarted[0], signer, **paper_binding)
                    if equal_expiry is None:
                        return report

                    def confirm_unsigned():
                        return (_unsigned_paper_unstarted(root, package_id, **paper_binding) == unstarted
                                and _equal_expiry_running_predecessor(
                                    root, request_id, origin, unstarted[0], signer, **paper_binding) == equal_expiry)
                if selected['state'] != 'EXPIRED_UNSIGNED' and not terminal(row) and not awaiting_unsigned_paper:
                    return report
                if selected['state'] == 'EXPIRED_UNSIGNED' and any(os.path.lexists(file) for file in signed_files):
                    old = S.load(receipt)
                    if not terminal(old):
                        report.update(state='WAIT_ORIGINAL_PACKAGE_RECEIPT', missing=['original_package_receipt'])
                        return report
                    report.update(state='FORWARD_PACKAGE_'+old['status'], missing=[])
            if rollover:
                # An unclaimed equal-deadline request can make room before
                # expiry. Every replacement still waits for its own paper.
                successor_after = equal_expiry
                prior = S.load(receipt)
                if (terminal(prior) and prior['native_package_state'] == 'CONFIRMED'
                        and (selected is None or selected['state'] != 'EXPIRED_UNSIGNED')):
                    # Hub rejection completes delivery; it does not release the local paper.
                    _, raw_manifest = P._raw(package/'manifest.json')
                    manifest, _ = _confirmed_paper_manifest(raw_manifest, prior['manifest_sha256'], signer)
                    successor_after = manifest['expires_at']
                replacement, waiting = _next_native_paper_selection(
                    root,inputs,request_id,previous=selection,successor_after=successor_after,
                    confirm_unsigned=confirm_unsigned)
                if waiting is not None:
                    # With no later checkpoint the ordinary search can return the signed
                    # predecessor as expired. Keep its verified delivery disposition.
                    if (paper_engine == '2026.11' and waiting['state'] == 'EXPIRED_UNSIGNED'
                            and waiting.get('package_id') == package_id and terminal(prior)
                            and selected is not None and selected['state'] == 'PREPARED_SIGNED_RECOVERY'):
                        return report
                    publish(waiting)
                else:
                    refreshed = P.resume_selected(root,replacement,**resume_inputs)
                    publish(refreshed,marker=replacement['prepared_sha256'])
                return report
            # A known unsigned selection may await its arm while an unrelated
            # rolling candidate proceeds. An unknown signed receipt still holds.
            report['paper_selection'] = {key: report[key] for key in ('state','package_id','missing')}
            prepared = P.prepare(root, **inputs)
            other = prepared.get('publish_kwargs') or {}
            if other and other['package_id'] != package_id:
                publish(prepared)
            return report

        if generated_return:
            def refresh_quote(pairs, *, policy_recheck=None, adopted_package=None):
                try:
                    _native_execution_commission_inputs(root,dict(inputs),signer=signer,opener_factory=opener_factory,
                        diagnostics=report,rule_pairs=pairs,policy_recheck=policy_recheck,
                        candidate_fee_stage=candidate_fee_stage,adopted_package=adopted_package)
                except (ValueError,OSError,S.LockBusy) as exc:
                    if policy_recheck is not None:
                        raise
                    report['commission_refresh_error']=str(exc)[:160]
            return_predecessor = None
            options = {}
            if signer is not None and paper_engine == '2026.11':
                return_predecessor = _registered_return_generation(root, inputs['generated_return_selection']['prereg_sha256'],
                                                                  signer, datetime.now(timezone.utc),
                                                                  active_handoff=candidate_fee_stage)
                if return_predecessor is not None:
                    options['_return_predecessor'] = return_predecessor
            prepared=P.prepare(root,**inputs,_return_fee_refresh=refresh_quote if signer is not None else None,
                               _return_candidate_fee_stage=candidate_fee_stage,**options)
            if 'rule_inputs' in prepared:
                report['rule_inputs']=prepared['rule_inputs']
            delivery=publish(prepared)
            # Only a verified registration can refresh paper fees after an original delivery decision.
            paper = prepared.get('rule_inputs')
            if (candidate_fee_stage and signer is not None and paper is not None
                    and isinstance(return_predecessor,dict)
                    and return_predecessor.get('handoff')=='ACTIVE_CONFIRMED_V1'):
                try:
                    from generated_return_package import refresh_paper_fee_from_candidate
                    report['paper_current_fee_state']=refresh_paper_fee_from_candidate(
                        root,inputs['execution_commission_read'],paper['pairs'],return_predecessor)
                except (ValueError,OSError,KeyError,TypeError,S.LockBusy) as error:
                    report['paper_current_fee_error']=type(error).__name__
            if signer is not None and paper is not None and (
                    prepared['state'] in ('PREPARED_SIGNED_RECOVERY', 'EXPIRED_UNSIGNED')
                    or prepared['missing'] == ['return_prepare_original_delivery_inspect']):
                try:
                    window = paper['sampling_window']
                    if P.E._time(window['start']) <= P.E._time(S.now()) < P.E._time(window['end']):
                        adopted=None
                        if (candidate_fee_stage and prepared['state']=='PREPARED_SIGNED_RECOVERY'
                                and delivery and delivery.get('native_package_state')=='CONFIRMED'
                                and delivery.get('status') in ('VERIFIED','LIVE')
                                and (return_predecessor or {}).get('handoff')=='ACTIVE_CONFIRMED_V1'):
                            adopted=delivery['manifest_sha256']
                        refresh_quote(paper['pairs'],adopted_package=adopted)
                except Exception as error:
                    report['commission_refresh_error'] = type(error).__name__
            return report
        prepared = P.prepare(root, **inputs)
        kw = prepared.get('publish_kwargs') or {}
        if signer is not None and selection is not None and kw.get('package_id') == selection['package_id']:
            if (set(selection) != {'package_id','prepared_sha256'} or type(selection['prepared_sha256']) is not str
                    or not re.fullmatch('[0-9a-f]{64}',selection['prepared_sha256'])):
                raise ValueError('native_paper_shadow_selection')
            from continuing_plan import _safe
            marker = _safe(root,kw['outbox_metadata']['deployment_ref']['path']).with_name('PREPARED.json')
            if marker.is_symlink() or S.file_hash(marker) != selection['prepared_sha256']:
                raise ValueError('native_paper_shadow_prepared_changed')
            publish(prepared, marker=selection['prepared_sha256'])
        else:
            publish(prepared, provider=shadow_provider if selection is None else None)
    except Exception as error:
        reason = str(error)
        report.update(state='NEEDS_EVIDENCE',missing=[reason if re.fullmatch('return_prepare_[a-z_]{1,96}|native_paper_shadow_recovery_run_changed', reason)
                                                     else type(error).__name__])
    return report


def native_prepare_nominated_development(root, *, signer):
    """Consume Root's S24 decisions through the existing signer and outbox."""
    from executor.account_native_client import read_fixed
    from pack_new import publish_development_sample

    if signer is None:
        return {'state': 'WAIT_DEVELOPMENT_SIGNER'}
    root = Path(root)
    try:
        nominations = read_fixed(root / 'development_nominations.json', 0, MAX_RESPONSE)
        directory = root.lstat()
        if directory.st_uid != 0 or not stat.S_ISDIR(directory.st_mode) or directory.st_mode & 0o022:
            raise ValueError('development_nomination_directory')
        if (type(nominations) is not dict or set(nominations) != {'schema', 'registrations'}
                or nominations['schema'] != 'qf.native.development-nominations.v1'
                or type(nominations['registrations']) is not dict):
            raise ValueError('development_nomination_shape')
    except FileNotFoundError:
        return {'state': 'NO_DEVELOPMENT_NOMINATIONS'}
    except (OSError, ValueError):
        return {'state': 'DEVELOPMENT_NOMINATIONS_INSPECT'}

    inspection = []
    try:
        pending = _native_package_rows(root, development_inspect=inspection)
    except Exception:
        return {'state': 'DEVELOPMENT_NOMINATIONS_OUTBOX_INSPECT'}
    # A native cycle may still produce one configured development package,
    # one forward package and one H9 package before its next outbox scan.
    legacy_cycle_slots = 3
    remaining = _NATIVE_PENDING_PACKAGE_LIMIT - len(pending) - len(inspection) - legacy_cycle_slots
    results = {}
    for request, registration in nominations['registrations'].items():
        if (not re.fullmatch('[0-9a-f]{64}', request)
                or type(registration) is not str or not re.fullmatch('[0-9a-f]{64}', registration)):
            results[request[:64]] = 'DEVELOPMENT_NOMINATION_IDENTITY'
            continue
        queued = root / 'outbox' / ('research-01-dev-' + request + '.queued')
        already_queued = queued.exists()
        if not already_queued and remaining <= 0:
            results[request] = 'WAIT_PACKAGE_OUTBOX_CAPACITY'
            continue
        try:
            result = publish_development_sample(root, request, signer=signer,
                                                nominated_registration=registration)
            results[request] = result['state']
            if not already_queued and queued.exists():
                remaining -= 1
        except S.LockBusy:
            results[request] = 'WAIT_PACKAGE_LOCK'
        except Exception as error:
            reason = str(error)
            results[request] = reason if re.fullmatch(r'development_[a-z_]{1,96}', reason) else type(error).__name__
    return {'state': 'DEVELOPMENT_NOMINATIONS_READ', 'results': results}


def native_cycle(root, *, signer, opener_factory):
    """Receipt GET -> all durable feedback/ACK -> bounded original outbox.

    No status snapshot, transport cursor, remote ACK or economic effect is
    inferred from a chat heartbeat, file mtime, process liveness or local plan.
    """
    import time
    import consume_feedback as F
    import result_delivery as D
    root=Path(root);control=root/'state/native_transport_io.json';prior=S.load(control,{})
    if prior.get('state')=='WAIT_NATIVE_TRANSPORT_REPAIR':
        restored=False
        if prior.get('error_signature')=='None:public_metadata_original_changed':
            # Restored pinned bytes are new evidence, not a blind retry or ACK edit.
            from producer.runtime_context_v1 import public_input_pin
            try:restored=public_input_pin(root)is not None
            except (OSError,ValueError):pass
        if not restored:return _repair_feedback_get(root,control,prior,signer,opener_factory)
    if prior.get('next_attempt_epoch',0)>time.time():return {'state':'NATIVE_TRANSPORT_BACKOFF'}
    try:
        receipts=native_reconcile_results(root,signer=signer,opener_factory=opener_factory)
        if not receipts['complete']:return {'state':'WAIT_RECEIPT_BACKLOG',**receipts}
        packages=native_reconcile_packages(root,signer=signer,opener_factory=opener_factory)
        pages=events=0
        while pages<16:  # Existing 1024-record bound / 64 per page; continue next tick if still growing.
            _native_ack_pending(root,signer,opener_factory)
            meta=F.transport_cursor(root);after=meta['fetch_cursor']
            raw=native_signed_get('/api/research/feedback/'+str(after)+'/64',signer=signer,opener_factory=opener_factory)
            page=F.validate_transport_page(_native_json(raw),after,64)
            if page['ack_cursor']<meta['remote_ack_cursor']:
                F.transport_rewind_ack(root,page['ack_cursor']);continue
            report=F.receive_transport_page(root,raw,after,limit=64);pages+=1;events+=report['events']
            _native_ack_pending(root,signer,opener_factory)
            if not report['has_more']:break
        else:return {'state':'WAIT_FEEDBACK_BACKLOG','pages':pages,'events':events,'outbox_uploaded':False}
        if S.control(root)['pause_upload']:
            upload={'state':'UPLOAD_PAUSED'}
        else:
            upload=native_replay_saved_result(root,opener_factory=opener_factory)
            if upload is None:upload=D.upload_once(root,signer=signer,opener=opener_factory)
        forward_prepare=native_prepare_forward_paper(root,signer=None if S.control(root)['pause_upload']else signer,
            opener_factory=opener_factory)
        package=native_prepare_h9_package(root,signer=signer)
        nominations = (
            native_prepare_nominated_development(root, signer=signer)
            if packages['complete'] and not S.control(root)['pause_upload']
            else {'state': 'DEVELOPMENT_NOMINATIONS_HELD'}
        )
        if not S.control(root)['pause_upload']and packages['complete']:
            package_upload=native_upload_h9_package(root,opener_factory=opener_factory)
        else:package_upload={'state':'PACKAGE_UPLOAD_HELD'}
        S.atomic(control,{'state':'SIGNED_CURSOR_SYNCHRONIZED','failures':0,'next_attempt_epoch':0,
            'at':S.now(),'pages':pages,'events':events,'G2':False})
        summary = {'state': 'DAILY_SUMMARY_UPLOAD_PAUSED'}
        try:
            if not S.control(root)['pause_upload']:
                from producer.native_daily_summary import publish_closed_day
                summary = publish_closed_day(root, signer=signer,
                    post=lambda path, wire: _native_post(path, wire, opener_factory=opener_factory, timeout=5))
        except S.LockBusy:
            summary = {'state': 'DAILY_SUMMARY_WAIT_SOURCE_LOCK'}
        except Exception as exc:
            # Optional reporting cannot move the existing result or feedback state.
            summary = {'state': 'DAILY_SUMMARY_RECEIPT_UNKNOWN', 'reason': type(exc).__name__}
        return {'state':'SIGNED_CURSOR_SYNCHRONIZED','pages':pages,'events':events,'G2':False,'upload':upload,
            'package_receipts':packages,'package':package,'package_upload':package_upload,
            'forward_prepare':forward_prepare,'development_nominations':nominations,'daily_summary':summary}
    except S.LockBusy as exc:
        # Only acquisition failed. Keep network uncertainty and exact saved
        # requests intact; the existing SideWork tick starts with receipt GET.
        return {'state':'WAIT_LOCAL_LOCK','lock':exc.lock_name,'at':S.now()}
    except Exception as exc:
        import re
        failures=prior.get('failures',0)+1
        code=exc.code if isinstance(exc,urllib.error.HTTPError)else None
        reason=str(exc)if type(exc)is ValueError and re.fullmatch(r'[A-Za-z0-9_.:-]{1,120}',str(exc))else type(exc).__name__
        signature=str(code)+':'+reason
        repeated=prior.get('error_signature')==signature and failures>=2
        repair=repeated and (type(exc)is ValueError or code in(400,401,403,404,409,410,415,422))
        S.atomic(control,{'state':'WAIT_NATIVE_TRANSPORT_REPAIR'if repair else'UNKNOWN_RETAIN_ORIGINALS',
            'error':type(exc).__name__,'error_signature':signature,'failures':failures,
            'at':S.now(),'next_attempt_epoch':int(time.time()+min(3600,60*2**min(failures-1,6)))})
        raise


def _native_transport_expired(envelope):
    stamp=envelope.get('sent_at')
    if type(stamp)is not str or not stamp.endswith('Z'):raise ValueError('native_transport_sent_at_UTC')
    sent=datetime.fromisoformat(stamp.replace('Z','+00:00'))
    return abs((datetime.now(timezone.utc)-sent).total_seconds())>300


def _native_finish_result_refresh(root,path,row):
    """Recover the saved signing intent without reading a key or minting a nonce."""
    import result_delivery as D
    pending=row.get('native_refresh_pending')
    if pending is None:return row
    if type(pending)is not dict or set(pending)!={'raw','replacement'}:raise ValueError('native_refresh_intent')
    raw=pending['raw'].encode();env=_native_json(raw);link=pending['replacement']
    if (len(raw)>D.MAX_BYTES or C.canonical_bytes(env)!=raw or S.digest(raw)!=link.get('new_raw_sha256')
            or env.get('result')!=row['result']or env.get('result_sha256')!=row['result_sha256']
            or env.get('producer_id')!=row['producer_id']or env.get('kind')!='RESEARCH_RESULT'
            or link.get('reason')!='SIGNED_RECEIPT_GET_TYPED_404_EXPIRED_TRANSPORT'
            or link.get('negative_read',{}).get('body')!={'detail':'research_result_not_received'}):
        raise ValueError('native_refresh_intent_binding')
    import re
    oldref=link.get('old_raw_ref')
    if type(oldref)is not str or not re.fullmatch('outbox/result_transports/[0-9a-f]{64}\\.json',oldref):raise ValueError('native_refresh_original_reference')
    original=Path(root)/oldref
    if original.is_symlink()or not original.is_file()or original.stat().st_size>D.MAX_BYTES:raise ValueError('native_refresh_original_bound')
    oldraw=original.read_bytes();oldenv=_native_json(oldraw)
    if (S.digest(oldraw)!=link.get('old_raw_sha256')or original.name!=S.digest(oldraw)+'.json'
            or {k:v for k,v in oldenv.items()if k not in('sent_at','nonce','signature')}
               !={k:v for k,v in env.items()if k not in('sent_at','nonce','signature')}):
        raise ValueError('native_refresh_original_identity_changed')
    ref=Path(root)/'outbox/result_transports'/(S.digest(raw)+'.json')
    if str(ref.relative_to(root))!=link.get('new_raw_ref'):raise ValueError('native_refresh_new_reference')
    with S.lock(Path(root)/'state/.core-result-queue.lock'):
        D._budget(root,D._capacity(root),add_transports=0 if ref.exists()else 1,add_bytes=(0 if ref.exists()else len(raw))+S.MAX_STATE)
        S.exclusive(ref,raw)
        history=row.setdefault('native_transport_replacements',[])
        if link not in history:history.append(link)
        row.update(native_saved_raw_ref=str(ref.relative_to(root)),native_saved_raw_sha256=S.digest(raw),
                   native_receipt_state='NOT_FOUND_SAME_RAW_PENDING',status='NEEDS_REPAIR',
                   hold_reason='CONFIRMED_ABSENT_FRESH_TRANSPORT_AFTER_FEEDBACK')
        del row['native_refresh_pending'];S.atomic(path,row)
    return row


def _native_prepare_result_refresh(root,path,row,request_path,old_raw,envelope,proof,signer):
    import result_delivery as D
    if not _native_transport_expired(envelope):raise ValueError('native_refresh_old_transport_not_expired')
    if (type(proof)is not dict or proof.get('http_status')!=404
            or proof.get('body')!={'detail':'research_result_not_received'}
            or proof.get('request',{}).get('path')!='/api/research/result_receipt/'+row['producer_id']+'/'+row['result_sha256']):
        raise ValueError('native_refresh_requires_authoritative_signed_GET404')
    fresh={k:v for k,v in envelope.items()if k!='signature'}
    fresh.update(sent_at=C.rfc3339_z(datetime.now(timezone.utc)),nonce=os.urandom(16).hex())
    fresh['signature']=signer.sign(C.canonical_bytes(fresh)).hex();raw=C.canonical_bytes(fresh)
    if len(raw)>D.MAX_BYTES:raise ValueError('native_refresh_transport_bound')
    link={'reason':'SIGNED_RECEIPT_GET_TYPED_404_EXPIRED_TRANSPORT','old_raw_ref':str(request_path.relative_to(root)),
          'old_raw_sha256':S.digest(old_raw),'new_raw_ref':'outbox/result_transports/'+S.digest(raw)+'.json',
          'new_raw_sha256':S.digest(raw),'negative_read':proof,'at':S.now()}
    row['native_refresh_pending']={'raw':raw.decode(),'replacement':link}
    # Intent precedes request publication/network. A crash resumes these exact
    # bytes, never a second signing operation for the same pending replacement.
    with S.lock(Path(root)/'state/.core-result-queue.lock'):
        D._budget(root,D._capacity(root),add_transports=1,add_bytes=len(raw)+S.MAX_STATE)
        S.atomic(path,row)
    return _native_finish_result_refresh(root,path,row)


def _native_ack_pending(root,signer,opener_factory):
    import consume_feedback as F
    raw=F.transport_ack_request(root,signer)
    if raw is None:return
    try:reply=_native_post('/api/research/feedback/ack',raw,opener_factory=opener_factory,limit=16000)
    except urllib.error.HTTPError as exc:
        if exc.code!=422:raise
        rejected=exc.read(4097);url,code,reason,headers=exc.url,exc.code,exc.reason,exc.headers;exc.close()
        try:typed=len(rejected)<=4096 and _native_json(rejected)=={'detail':'feedback_ack_time_window'}
        except (ValueError,TypeError,UnicodeError):typed=False
        if not typed:
            import io
            raise urllib.error.HTTPError(url,code,reason,headers,io.BytesIO(rejected))from None
        request=_native_json(raw);before=request['before_cursor'];count=len(request['events'])
        # GET is newly signed and all page fields/prefix/payloads are rechecked
        # against durable original dispositions before any transport refresh.
        page=native_signed_get('/api/research/feedback/'+str(before)+'/'+str(count),signer=signer,opener_factory=opener_factory)
        replacement=F.renew_expired_transport_ack(root,page,rejected,signer)
        if replacement is None:return
        reply=_native_post('/api/research/feedback/ack',replacement,opener_factory=opener_factory,limit=16000)
    F.confirm_transport_ack(root,reply)


# Full TEST packages keep the existing signed archive and outbox. They are not
# lightweight transports and their manifest is never renewed during recovery.
_NATIVE_PACKAGE_FINAL={'RECEIVED','VERIFIED','DRYRUN','LIVE','REJECTED'}
_NATIVE_PENDING_PACKAGE_LIMIT = 4096


def _native_package_frozen_plan(root,row,result,param):
    """Read the original frozen plan; never rerun/re-sign an old research result.

    The signed archive binds the immutable result hash, which binds this exact
    original manifest. A new uploader release is not a new execution authority.
    """
    import json
    import re
    import pack_new as P
    if row.get('kind')=='NATIVE_CONFIGURED_FULL_TEST_PACKAGE':
        projected=result
        if result.get('configured_test_profile') is None:
            from analysis_gate_v1 import configured_packaging_view
            projected,_=configured_packaging_view(root,result)
        if result.get('configured_test_selected') is not True:
            from analysis_gate_v1 import configured_package_selection
            selection = configured_package_selection(root,result)
            if selection is None or row.get('configured_package_selection_ref') != selection:
                raise ValueError('native_configured_package_selection_original')
        relative='freeze/native_plans/'+str(result.get('local_plan_id'))+'.json'
        ref=row.get('configured_plan_ref');path=Path(root)/relative
        if (type(ref)is not dict or set(ref)!={'path','sha256'}or ref['path']!=relative
                or path.is_symlink()or path.resolve()!=path or not path.is_file()or not 0<path.stat().st_size<=S.MAX_STATE
                or S.file_hash(path)!=ref['sha256']):
            raise ValueError('native_configured_package_plan_original')
        plan=json.loads(path.read_bytes(),object_pairs_hook=P._unique_pairs);identity=plan.get('identity',{})
        binding=result.get('input_binding',{})
        if (plan.get('plan_id')!=S.digest(identity)or plan['plan_id']!=result.get('local_plan_id')
                or plan.get('param_id')!=param or plan.get('continuing_plan_id')!=plan['plan_id']
                or any(plan.get('binding',{}).get(k)!=binding.get(k)for k in('input_version','config_sha256','evaluation_sha256'))
                or identity.get('data_sha256')!=binding.get('data_sha256')
                or projected.get('strategy_class')!='QFThin'+param
                or result.get('research_status')!='LOCAL_UNSIGNED_COMPLETE'
                or projected.get('configured_test_profile')!='R55_CONFIGURED_STUDY_TEST_V1'
                or plan.get('strategy_sha256')!=binding.get('strategy_sha256')
                or S.digest(plan.get('strategy_source','').encode())!=plan.get('strategy_sha256')):
            raise ValueError('native_configured_package_frozen_identity')
        from producer.node_runtime_v1 import LOCAL_ENGINES, _check_local_result_engine
        runtime, actual = result.get('runtime'), result.get('actual_engine')
        image = runtime.get('engine_image') if type(runtime) is dict else None
        if (type(actual) is not dict or type(image) is not str or image not in LOCAL_ENGINES
                or LOCAL_ENGINES[image]['version'] != actual.get('freqtrade')):
            raise ValueError('native_configured_package_engine_binding')
        _check_local_result_engine(plan,result,actual)
        return plan
    version=row['native_h9_version'];relative='freeze/native_h9_inputs/'+version+'/MANIFEST.json'
    ref=result.get('frozen_h9_manifest_ref');path=Path(root)/relative
    if (type(ref)is not dict or set(ref)!={'path','sha256'}or ref.get('path')!=relative
            or path.is_symlink()or path.resolve()!=path or not path.is_file()
            or not 0<path.stat().st_size<=S.MAX_STATE):
        raise ValueError('native_h9_package_frozen_reference')
    raw=path.read_bytes()
    if S.digest(raw)!=ref.get('sha256'):raise ValueError('native_h9_package_frozen_changed')
    frozen=json.loads(raw,object_pairs_hook=P._unique_pairs);plan=frozen.get('native_h9_plan',{})
    identity=frozen.get('identity');economic=plan.get('identity');binding=result.get('input_binding',{})
    from analysis_gate_v1 import native_h9_arm_fields
    markers=native_h9_arm_fields(param)
    reserved={'native_h9_arm','param_id','strategy_class','analysis_config_policy'}
    if (type(identity)is not dict or type(economic)is not dict or type(binding)is not dict
            or frozen.get('schema')!='qf.native.h9.frozen-input.v1'
            or frozen.get('version')!=version or S.digest(identity)!=version
            or plan.get('native_profile')!='R55_NATIVE_H9_ETH_TEST_V1'
            or plan.get('native_h9_version')!=version or plan.get('param_id')!=param
            or plan.get('plan_id')!=S.digest(economic)or plan.get('continuing_plan_id')!=plan['plan_id']
            or result.get('local_plan_id')!=plan['plan_id']or result.get('continuing_plan_id')!=plan['plan_id']
            or any(plan.get('binding',{}).get(k)!=binding.get(k)for k in ('input_version','native_h9_version','config_sha256','evaluation_sha256'))
            or binding.get('input_version')!=version or binding.get('native_h9_version')!=version
            or any(type(binding.get(k))is not str or not re.fullmatch('[0-9a-f]{64}',binding[k])
                   for k in ('input_version','native_h9_version','config_sha256','evaluation_sha256'))
            or economic.get('data_sha256')!=binding.get('data_sha256')
            or result.get('strategy_class')!='QFThin'+param
            or param!='P1'and any(d.get(k)!=v for d in (identity,economic)for k,v in markers.items())
            or param=='P1'and any(k in d for d in (identity,economic)for k in reserved)):
        raise ValueError('native_h9_package_frozen_parameter_identity')
    source=plan.get('strategy_source')
    if (type(source)is not str or not 0<len(source.encode())<=S.MAX_STATE
            or plan.get('strategy_sha256')!=S.digest(source.encode())
            or binding.get('strategy_sha256')!=plan['strategy_sha256']):
        raise ValueError('native_h9_package_frozen_strategy_identity')
    return plan


def _queued_package_paths(outbox):
    try:
        entries = os.scandir(outbox)
    except (FileNotFoundError, NotADirectoryError):
        return
    with entries:
        for entry in entries:
            if entry.name.endswith('.queued'):
                yield outbox / entry.name


def _native_package_rows(root, *, development_inspect=None):
    import re,zipfile,json
    import pack_new as P
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    root = Path(root)
    rows = []
    def forward_row(path,row):
        # This is a frozen-file reader, not another paper qualification evaluator.
        from producer.forward_paper_eligibility import LEGACY_CAPTURE_ENGINE
        public=S.load(root/'handoff/HANDOFF.json');producer=public.get('producer_id')
        experiment=row.get('experiment_id');origin=row.get('origin_trial_record_id');timeframe=row.get('timeframe')
        if (type(producer)is not str or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',producer)
                or type(experiment)is not str or not experiment or type(timeframe)is not str or not timeframe
                or type(origin)is not str or not re.fullmatch('[0-9a-f]{64}',origin)):
            raise ValueError('native_forward_package_declared_identity')
        qualification='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION';engine=LEGACY_CAPTURE_ENGINE
        checkpoint=row.get('checkpoint_id')
        if checkpoint is not None and (type(checkpoint)is not str or not re.fullmatch('[0-9a-f]{64}',checkpoint)):
            raise ValueError('native_forward_package_checkpoint')
        package=producer+'-forward-'+(checkpoint or S.digest([origin,'freqai','TEST']))[:32]
        if (path.is_symlink()or path.resolve()!=path or path.name!=package+'.queued'
                or row.get('schema_version')!=1 or row.get('package_id')!=package
                or row.get('producer_id')!=producer
                or type(row.get('strategy_class'))is not str
                or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,95}',row['strategy_class'])
                or any(type(row.get(k))is not str or not re.fullmatch('[0-9a-f]{64}',row[k])
                    for k in('archive_sha256','manifest_sha256'))):
            raise ValueError('native_forward_package_outbox_identity')
        checked=[]
        def original(ref,*,document=False):
            if (type(ref)is not dict or not {'path','sha256'}<=set(ref)<={'path','sha256','bytes','record_digest_algorithm'}
                    or type(ref.get('path'))is not str or type(ref.get('sha256'))is not str
                    or not re.fullmatch('[0-9a-f]{64}',ref['sha256'])):
                raise ValueError('native_forward_package_reference')
            if ref.get('record_digest_algorithm','FREQAI_DEFAULT_JSON_V1')not in('CORE_CANONICAL_V1','FREQAI_DEFAULT_JSON_V1'):
                raise ValueError('native_forward_package_record_digest_algorithm')
            relative=Path(ref['path']);source=root/relative
            if (relative.is_absolute()or relative.as_posix()!=ref['path'] or '..'in relative.parts
                    or not relative.parts or relative.parts[0]not in('freeze','packages')
                    or source.is_symlink()or source.resolve()!=source or not source.is_file()
                    or not 0<source.stat().st_size<=(S.MAX_STATE if document else 1_000_000)):
                raise ValueError('native_forward_package_original_bound')
            raw=source.read_bytes()
            if S.digest(raw)!=ref['sha256']:raise ValueError('native_forward_package_original_changed')
            checked.append((ref,document))
            return json.loads(raw,object_pairs_hook=P._unique_pairs)if document else raw
        refs={name:row.get(name)for name in('prereg_ref','validation_ref','deployment_ref','source_refs')}
        prereg,validation,deployment=[original(refs[name],document=True)for name in('prereg_ref','validation_ref','deployment_ref')]
        typed_return = row['strategy_class']=='QFFrozenReturnCostProbe'
        paper_engine = validation.get('paper_engine')
        if paper_engine is not None:
            if (paper_engine != dict(capture='2026.11', reader_sdk='2026.11')
                    or checkpoint is None or (not typed_return and validation.get('execution_probe') is not None)):
                raise ValueError('native_forward_package_paper_engine')
            engine = paper_engine['capture']
        if typed_return:
            from generated_return_package import verify_financial_evidence
            from generated_return_replay import _utc
            from producer.cost_quote_window_v2 import registered_probe_engine
            if (registered_probe_engine(prereg['result']) != engine or prereg.get('result',{}).get('family')!='GENERATED_PAST_RETURN_1H'
                    or not checkpoint
                    or checkpoint!=deployment.get('checkpoint_id') or row.get('not_after')!=deployment.get('not_after')
                    or deployment.get('producer_id')!=producer or validation.get('execution_probe') is None
                    or 'model_valid_until' in deployment):
                raise ValueError('return_prepare_reader_binding')
            verify_financial_evidence(root,deployment,validation,original,at=_utc(deployment['prepared_at']))
        if checkpoint is not None and not typed_return and (type(row.get('not_after'))is not str
                or deployment.get('checkpoint_id')!=checkpoint
                or deployment.get('not_after')!=row.get('not_after')
                or type(deployment.get('model_valid_until'))is not dict
                or not deployment['model_valid_until']
                or any(type(t)is not str for t in deployment['model_valid_until'].values())):
            raise ValueError('native_forward_package_checkpoint_binding')
        execution_commission=deployment.get('execution_commission')
        runtime_commission=deployment.get('execution_commission_read')
        if runtime_commission is not None and execution_commission is None and not typed_return:
            raise ValueError('native_runtime_commission_original_required')
        if execution_commission is not None:
            from forward_paper_prepare import _execution_commission,runtime_commission_policy
            fee_ref=execution_commission['source_ref'];fee_raw=original(fee_ref)
            if checkpoint is None or execution_commission['basis']!='MAX_OBSERVED_MAKER_TAKER_NOT_FILLED_FEES':
                raise ValueError('native_forward_package_execution_commission')
            _execution_commission(root/fee_ref['path'],execution_commission['observations'],
                deployment['model_valid_until'],execution_commission['prepared_at'])
            if runtime_commission is not None and runtime_commission!=runtime_commission_policy(
                    fee_raw,deployment['model_valid_until'],producer):
                raise ValueError('native_runtime_commission_policy_binding')
        if checkpoint is not None and not typed_return:
            deadlines=list(deployment['model_valid_until'].values())
            if execution_commission is not None and runtime_commission is None:
                deadlines.extend(c['60']['valid_until']for c in execution_commission['observations'].values())
            if validation.get('execution_probe') is not None and 'execution_cost_sampling' in prereg['result']:
                deadlines.append(prereg['result']['execution_cost_sampling']['end'])
            if min(datetime.fromisoformat(t.replace('Z','+00:00'))for t in deadlines)!=datetime.fromisoformat(row['not_after'].replace('Z','+00:00')):
                raise ValueError('native_forward_package_checkpoint_binding')
        algorithm=refs['prereg_ref'].get('record_digest_algorithm','FREQAI_DEFAULT_JSON_V1')
        body={k:v for k,v in prereg.items()if k!='record_id'}
        if algorithm=='CORE_CANONICAL_V1':record_hash=S.digest(body)
        elif algorithm=='FREQAI_DEFAULT_JSON_V1':record_hash=S.digest(json.dumps(body,sort_keys=True,allow_nan=False).encode())
        else:raise ValueError('native_forward_package_record_digest_algorithm')
        if (prereg.get('record_id')!=origin or prereg.get('experiment_id')!=experiment
                or prereg.get('classification')!='FREQAI_EXPERIMENT'
                or prereg.get('result',{}).get('classification')!='FORWARD_PREREGISTRATION'
                or prereg.get('result',{}).get('experiment_id')!=experiment
                or prereg.get('result',{}).get('promotion',{}).get('kind')!=qualification or record_hash!=origin):
            raise ValueError('native_forward_package_original_trial')
        probe=validation.get('execution_probe')
        if probe is not None:
            from producer.forward_paper_eligibility import (trial_probe_scope, PROBE_KIND, ORIGINAL_CHECKS,
                                                           COMPARISON_CHECKS, EXPERIMENT, ORIGIN)
            trial_probe_scope(probe, experiment, origin)
            if (experiment, origin) != (EXPERIMENT, ORIGIN):
                from producer.cost_quote_window_v2 import cost_probe_window
                cost_probe_window(prereg['result'], probe['source'])
            checks=validation.get('comparison_checks',{})
            if (type(checks)is not dict or set(checks)!=ORIGINAL_CHECKS|COMPARISON_CHECKS
                    or probe['experiment_id']!=experiment or probe['origin_trial_record_id']!=origin
                    or validation.get('economic_qualification')!='NOT_GRANTED' or validation.get('counts_as_trial')is not False
                    or any(checks[k]is not True for k in ORIGINAL_CHECKS)
                    or (not typed_return and any(type(checks[k])is not bool for k in COMPARISON_CHECKS))
                    or S.canonical(validation.get('net_after_cost_positive'))!=S.canonical(checks['net_positive'])
                    or S.canonical(validation.get('beats_same_input_rule_baseline'))!=S.canonical(checks['beats_baseline'])):
                raise ValueError('native_forward_package_probe_evidence')
            qualification=PROBE_KIND
        if (validation.get('kind')!=qualification or validation.get('decision')!='TEST'
                or any(doc.get('experiment_id')!=experiment or doc.get('origin_trial_record_id')!=origin
                    for doc in(validation,deployment))
                or deployment.get('strategy_class')!=row['strategy_class']or deployment.get('timeframe')!=timeframe
                or deployment.get('freqtrade_version')!=engine
                or type(refs['source_refs'])is not dict or set(refs['source_refs'])!=set(P.FILES)):
            raise ValueError('native_forward_package_frozen_identity')
        payload_refs={name:ref for name,ref in refs['source_refs'].items()if name!='evidence.json'}
        if deployment.get('source_refs')!=payload_refs:
            raise ValueError('native_forward_package_deployment_sources')
        files={name:original(refs['source_refs'][name])for name in P.FILES}
        config=json.loads(files['config_fragment.json'],object_pairs_hook=P._unique_pairs)
        evidence=json.loads(files['evidence.json'],object_pairs_hook=P._unique_pairs)
        if evidence.get('execution_commission_read')!=runtime_commission:
            raise ValueError('native_runtime_commission_evidence_binding')
        if typed_return:
            import consume_feedback as feedback
            import generated_return_replay as replay
            rule=feedback._bar_replay_rule(root,row['manifest_sha256'])
            if (rule is None or rule.get('generated_return_replay_ref')!=deployment['generated_return_replay_ref']
                    or evidence.get('execution_fee_basis')!=deployment['execution_fee_quote']['sha256']):
                raise ValueError('return_prepare_reader_replay_binding')
            replay.verify_rule(root,rule)
        if execution_commission is not None and (evidence.get('execution_fee_basis')!=fee_ref['sha256']
                or set(config.get('pairs',[]))!=set(execution_commission['observations'])):
            raise ValueError('native_forward_package_execution_commission')
        if (config.get('timeframe')!=timeframe or evidence.get('timeframe')!=timeframe or type(json.loads(files['params.json'],object_pairs_hook=P._unique_pairs))is not dict
                or len(files['strategy.py'])>1_000_000
                or evidence.get('experiment_id')!=experiment or evidence.get('origin_trial_record_id')!=origin
                or evidence.get('decision')!='TEST' or evidence.get('freqtrade_version')!=engine
                or evidence.get('qualification')!=qualification or evidence.get('formal_qualification')!='NOT_GRANTED'
                or evidence.get('forward_refs')!=dict(refs,source_refs=payload_refs)):
            raise ValueError('native_forward_package_evidence_identity')
        if (evidence.get('execution_probe')!=probe or probe is not None
                and evidence.get('comparison_checks')!=validation['comparison_checks']):
            raise ValueError('native_forward_package_probe_evidence')
        if probe is None and ('comparison_checks'in validation or 'comparison_checks'in evidence
                or validation.get('beats_same_input_rule_baseline')is False
                or validation.get('net_after_cost_positive')is False):
            raise ValueError('native_forward_package_probe_relabelled')
        if probe is None and checkpoint is not None:
            rounds=validation.get('completed_paper_rounds');ids=validation.get('completed_paper_round_ids')
            minimum=prereg['result']['promotion'].get('minimum_completed_paper_rounds')
            if (validation.get('beats_same_input_rule_baseline')is not True
                    or validation.get('net_after_cost_positive')is not True
                    or type(rounds)is not int or type(minimum)is not int or not 0<minimum<=rounds
                    or type(ids)is not list or len(ids)!=rounds):
                raise ValueError('native_forward_package_probe_relabelled')
        archive=P._archive_identity(root,row)
        with zipfile.ZipFile(archive)as z:
            if (sorted(z.namelist())!=sorted(P.FILES+('manifest.json',))
                    or any(a.is_dir()or a.flag_bits&1 or not 0<a.file_size<=1_000_000 for a in z.infolist())):
                raise ValueError('native_forward_package_archive_members')
            manifest=_native_json(z.read('manifest.json'))
            # Retain expired originals for receipt GET; the original uploader handles TTL.
            if (set(manifest)!={'schema_version','producer_id','package_version','test','strategy_class',
                    'generated_at','expires_at','files','signature'} or manifest.get('schema_version')!=1
                    or type(manifest.get('schema_version'))is not int
                    or type(manifest.get('files'))is not dict or set(manifest['files'])!=set(P.FILES)
                    or type(manifest.get('package_version'))is not str
                    or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',manifest['package_version'])
                    or any(type(manifest.get(k))is not str or not re.fullmatch(
                        r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z',manifest[k])for k in('generated_at','expires_at'))
                    or datetime.fromisoformat(manifest['expires_at'].replace('Z','+00:00'))<=
                        datetime.fromisoformat(manifest['generated_at'].replace('Z','+00:00'))):
                raise ValueError('native_forward_package_manifest_schema')
            unsigned={k:v for k,v in manifest.items()if k!='signature'}
            if typed_return:
                from generated_return_package import checkpoint_id
                if checkpoint != checkpoint_id(manifest['package_version'], refs['prereg_ref']['sha256'],
                        S.digest(files['strategy.py']), runtime_commission, deployment['risk_policy_ref']['sha256'],
                        deployment.get('registered_predecessor')):
                    raise ValueError('return_prepare_reader_checkpoint')
            # contract_v1 emits manifest timestamps at whole-second precision.
            if execution_commission is not None and datetime.fromisoformat(execution_commission['prepared_at'].replace('Z','+00:00')).replace(microsecond=0)>datetime.fromisoformat(manifest['generated_at'].replace('Z','+00:00')):
                raise ValueError('native_forward_package_execution_commission')
            if (checkpoint is not None and datetime.fromisoformat(manifest['expires_at'].replace('Z','+00:00'))>
                    datetime.fromisoformat(row['not_after'].replace('Z','+00:00'))):
                raise ValueError('native_forward_package_model_expiry')
            if (manifest['producer_id']!=producer or manifest['test']is not True
                    or manifest['strategy_class']!=row['strategy_class']
                    or S.digest(C.canonical_bytes(unsigned))!=row['manifest_sha256']):
                raise ValueError('native_forward_package_manifest_identity')
            public=S.load(root/'handoff/HANDOFF.json')
            if public.get('producer_id')!=producer:raise ValueError('native_forward_package_public_identity')
            key=Ed25519PublicKey.from_public_bytes(bytes.fromhex(public['public_key']))
            if not C.verify_hex(key,manifest.get('signature'),C.canonical_bytes(unsigned)):
                raise ValueError('native_forward_package_signature')
            for name,raw in files.items():
                if (z.read(name)!=raw or manifest['files'][name]!={'bytes':len(raw),'sha256':S.digest(raw)}):
                    raise ValueError('native_forward_package_file_changed')
        for ref,document in tuple(checked):original(ref,document=document)
        P._archive_identity(root,row)
        return path,row,archive,manifest

    for path in _queued_package_paths(root / 'outbox'):
        row = S.load(path)
        kind = row.get('kind')
        if kind not in ('NATIVE_FORWARD_PAPER_TEST_PACKAGE', 'NATIVE_H9_FULL_TEST_PACKAGE',
                        'NATIVE_CONFIGURED_FULL_TEST_PACKAGE', P.DEVELOPMENT_SAMPLE_KIND):
            continue
        final = row.get('status') in _NATIVE_PACKAGE_FINAL
        # Final queue rows still prove that an original was already packaged.
        # Keep them in place without charging them to the pending upload budget.
        if not final and len(rows) >= _NATIVE_PENDING_PACKAGE_LIMIT:
            raise ValueError('native_package_pending_bound')
        if kind == P.DEVELOPMENT_SAMPLE_KIND:
            if not final:
                try:
                    rows.append(P.development_sample_outbox(root, path, row))
                except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
                    if development_inspect is None:
                        raise
                    # Leave the exact row and any unknown send in place. A bad
                    # development payload must not block ordinary acknowledgments or packages.
                    development_inspect.append({'package': path.name, 'error': type(error).__name__})
            continue
        if kind == 'NATIVE_FORWARD_PAPER_TEST_PACKAGE':
            if not final:
                rows.append(forward_row(path, row))
            continue
        configured = kind == 'NATIVE_CONFIGURED_FULL_TEST_PACKAGE'
        package=row.get('package_id','');match=re.fullmatch(
            r'research-01-item([1-9][0-9]{0,11})-(NR[0-9a-f]{16})-r55cfgv1'if configured else
            r'research-01-item([1-9][0-9]{0,11})-(P1|BO1|MR1)-r55h9v1',package)
        digest_field='configured_result_sha256'if configured else'native_h9_result_sha256'
        if (path.is_symlink()or path.name!=package+'.queued' or match is None
                or row.get('producer_id')!='research-01' or row.get('item')!=match[1]or row.get('param_id')!=match[2]
                or any(type(row.get(k))is not str or not re.fullmatch('[0-9a-f]{64}',row[k])
                       for k in ((digest_field,'attempt_id','manifest_sha256','archive_sha256')if configured else
                           ('native_h9_version',digest_field,'attempt_id','manifest_sha256','archive_sha256')))):
            raise ValueError('native_h9_package_outbox_identity')
        if final:
            continue
        original=root/'items'/match[1]/'result.json'
        if original.is_symlink()or not original.is_file()or not 0<original.stat().st_size<=S.MAX_STATE:
            raise ValueError('native_h9_package_original_bound')
        result=S.load(original)
        if (S.file_hash(original)!=row[digest_field]
                or not configured and (result.get('native_h9_version')!=row['native_h9_version']
                    or result.get('native_h9_profile')!='R55_NATIVE_H9_ETH_TEST_V1')
                or result.get('attempt_id')!=row['attempt_id']or result.get('item')!=match[1]
                or result.get('param_id')!=match[2]):
            raise ValueError('native_h9_package_original_changed')
        plan=_native_package_frozen_plan(root,row,result,match[2])
        archive=P._archive_identity(root,row)
        with zipfile.ZipFile(archive)as z:
            members=z.infolist()
            if (sorted(z.namelist())!=sorted(P.FILES+('manifest.json',))
                    or any(a.is_dir()or a.flag_bits&1 or not 0<a.file_size<=1_000_000 for a in members)):
                raise ValueError('native_h9_package_archive_members')
            manifest=_native_json(z.read('manifest.json'))
            unsigned={k:v for k,v in manifest.items()if k!='signature'}
            if (manifest.get('producer_id')!='research-01'or manifest.get('test')is not True
                    or manifest.get('strategy_class')!='QFThin'+match[2]
                    or S.digest(C.canonical_bytes(unsigned))!=row['manifest_sha256']):
                raise ValueError('native_h9_package_manifest_identity')
            public=S.load(root/'handoff/HANDOFF.json')
            if public.get('producer_id')!='research-01':raise ValueError('native_h9_package_public_identity')
            key=Ed25519PublicKey.from_public_bytes(bytes.fromhex(public['public_key']))
            if not C.verify_hex(key,manifest.get('signature'),C.canonical_bytes(unsigned)):
                raise ValueError('native_h9_package_signature')
            for name in P.FILES:
                raw=z.read(name)
                if manifest['files'].get(name)!={'bytes':len(raw),'sha256':S.digest(raw)}:
                    raise ValueError('native_h9_package_file_changed')
                if name=='strategy.py'and raw!=plan['strategy_source'].encode():
                    raise ValueError('native_h9_package_strategy_changed')
            evidence=json.loads(z.read('evidence.json'),object_pairs_hook=P._unique_pairs)
            engine = plan['identity']['engine'] if configured else '2026.10'
            if (evidence.get('research_result_sha256')!=row[digest_field]
                    or evidence.get('decision')!='TEST'or evidence.get('freqtrade_version')!=engine
                    or configured and (evidence.get('configured_test_profile')!='R55_CONFIGURED_STUDY_TEST_V1'
                        or evidence.get('configured_result_sha256')!=row[digest_field]
                        or evidence.get('research_question_sha256')!=result.get('research_question_sha256'))
                    or not configured and evidence.get('native_h9_version')!=row['native_h9_version']):
                raise ValueError('native_h9_package_evidence_changed')
        rows.append((path,row,archive,manifest))
    return sorted(rows, key=lambda entry: entry[0])


def _native_package_receipt(root,path,row,raw,*,method):
    reply=_native_json(raw);keys={'receipt_id','manifest_sha256','status','reason','checks','duplicate'}
    if (type(reply)is not dict or set(reply)!=keys or reply.get('duplicate')not in(True,False)
            or type(reply['duplicate'])is not bool or reply.get('manifest_sha256')!=row['manifest_sha256']
            or reply.get('receipt_id')!='package-'+row['manifest_sha256']
            or reply.get('status')not in _NATIVE_PACKAGE_FINAL
            or type(reply.get('reason'))is not str or len(reply['reason'])>4096 or type(reply.get('checks'))is not dict
            or method=='SIGNED_RECEIPT_GET'and reply['duplicate']is not True):
        raise ValueError('native_package_receipt_identity')
    ref=Path(root)/'outbox/package_receipts'/(S.digest(raw)+'.json');S.exclusive(ref,raw)
    row.update(status=reply['status'],receipt=reply,received_at=S.now(),native_package_state='CONFIRMED',
        receipt_ref=str(ref.relative_to(root)),receipt_sha256=S.digest(raw),native_confirmation=method)
    S.atomic(path,row)


def _native_package_failure(root,path,row,exc,*,operation):
    import time,re,pack_new as P
    failures=row.get('native_failures',0)+1
    detail=P.safe_upload_error(exc)
    reason=str(exc)if type(exc)is ValueError and re.fullmatch(r'native_[a-z0-9_]{1,110}',str(exc))else None
    row.update(native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP',native_failures=failures,
        native_last_error={'operation':operation,'exception':type(exc).__name__,'local_reason':reason,**detail},
        next_attempt_epoch=int(time.time()+min(3600,60*2**min(failures-1,6))))
    S.atomic(path,row)
    return {'state':'PACKAGE_UNKNOWN_HOLD','operation':operation,'http_status':detail['http_status']}


def native_reconcile_packages(root,*,signer,opener_factory):
    """Bounded exact GETs only; uncertain responses never authorize a POST."""
    import time
    root=Path(root);queries=0;complete=True
    development_inspect = []
    try:
        with S.lock(root/'state/.core-upload.lock',wait=False):
            for path,row,archive,manifest in _native_package_rows(root, development_inspect=development_inspect):
                if row.get('native_package_state')=='EXPIRED_ABSENT_NO_RESIGN':continue
                if row.get('native_package_state')=='ATTEMPT_BOUND_HOLD':complete=False;continue
                if row.get('next_attempt_epoch',0)>time.time():complete=False;continue
                if row.get('native_package_state')=='CONFIRMED_ABSENT_SAME_ARCHIVE_PENDING':continue
                if not row.get('attempts',0) and row.get('native_package_state')!='UNKNOWN_HOLD_RECEIPT_LOOKUP':continue
                if queries>=32:return {'complete':False,'state':'PACKAGE_LOOKUP_BATCH_BOUND','queries':queries}
                proof={};queries+=1
                try:
                    raw=native_signed_get('/api/research/package_receipt/research-01/'+row['manifest_sha256'],
                        signer=signer,opener_factory=opener_factory,missing=True,missing_proof=proof)
                    if raw is not None:_native_package_receipt(root,path,row,raw,method='SIGNED_RECEIPT_GET')
                    else:
                        # The exact signed GET and typed404 stay bound to this
                        # same immutable archive. Admission TTL is never extended.
                        ref=root/'outbox/package_receipts'/(S.digest(C.canonical_bytes(proof))+'.negative.json')
                        S.exclusive(ref,C.canonical_bytes(proof))
                        row.update(native_package_state='CONFIRMED_ABSENT_SAME_ARCHIVE_PENDING',
                            native_negative_read_ref=str(ref.relative_to(root)),native_negative_read_sha256=S.file_hash(ref))
                        S.atomic(path,row)
                except Exception as exc:
                    _native_package_failure(root,path,row,exc,operation='GET');complete=False
    except Exception as exc:
        return {'complete':False,'state':'PACKAGE_LOOKUP_REPAIR_REQUIRED','error':type(exc).__name__,'queries':queries}
    result = {'complete':complete,'queries':queries}
    if development_inspect:
        result['development_inspect'] = development_inspect
    return result


def _native_h9_light_fallback(root,job):
    import result_delivery as D
    path=Path(root)/'items'/job['item']/'result.json'
    try:
        if path.is_symlink()or S.file_hash(path)!=job.get('result_sha256'):
            raise ValueError('native_h9_light_original_changed')
        row=D.queue(root,job['item'],job['param_id'],S.load(path),'TEST')
        return {'state':'LIGHT_RESULT_QUEUED'if row else'WAIT_LIGHT_RESULT_POLICY'}
    except Exception as exc:return {'state':'WAIT_LIGHT_RESULT_REPAIR','error':type(exc).__name__}


def _native_h9_original_analysis_hold(root,job):
    """Read an old immutable conclusion, never validate it as this new release.

    This is a negative eligibility check only. PASS or incomplete legacy rows
    still require P/Gate's full original verification before any signature.
    A stable per-item hold avoids rewriting the original job/result or writing
    the same observation on every loop tick.
    """
    import json
    import re
    if (not re.fullmatch(r'[1-9][0-9]{0,11}',str(job.get('item','')))
            or job.get('param_id')not in ('P1','BO1','MR1')):
        raise ValueError('native_h9_package_job_scope')
    directory=Path(root)/'items'/job['item'];path=directory/'result.json'
    if path.is_symlink()or not path.is_file()or not 0<path.stat().st_size<=S.MAX_STATE:
        raise ValueError('native_h9_package_original_bound')
    raw=path.read_bytes();digest=S.digest(raw);original=json.loads(raw)
    if (digest!=job.get('result_sha256')or type(original)is not dict
            or any(original.get(k)!=job.get(k)for k in ('item','param_id','native_h9_version'))
            or 'attempt_id'in job and original.get('attempt_id')!=job['attempt_id']):
        raise ValueError('native_h9_package_original_changed')
    statuses={tag:original.get(tag,{}).get('analysis_status')
              if type(original.get(tag))is dict else None for tag in ('lookahead','recursive')}
    if not all(s in ('PASS','UNKNOWN','FAIL')for s in statuses.values())or all(s=='PASS'for s in statuses.values()):
        return None
    hold={'schema_version':1,'state':'WAIT_H9_ANALYSIS_ORIGINALS','item':job['item'],
        'param_id':job['param_id'],'native_h9_version':job['native_h9_version'],
        'source_attempt_id':original.get('attempt_id'),'result_sha256':digest,
        'analysis_status':statuses,'evidence':'IMMUTABLE_RESULT_NEGATIVE_CONCLUSION_ONLY',
        'current_source_revalidation':False,'signature_or_full_package':False}
    held=directory/'native_package_hold.json';prior=S.load(held,{})
    if {k:v for k,v in prior.items()if k!='observed_at'}!=hold:
        S.atomic(held,dict(hold,observed_at=S.now()))
    return {'state':'WAIT_H9_ANALYSIS_ORIGINALS','item':job['item'],
            'reason':'immutable_original_analysis_not_PASS','blocks_L1':False,
            'hold_ref':str(held.relative_to(root)),'hold_sha256':S.file_hash(held)}


def native_prepare_h9_package(root,*,signer):
    """Prepare the selected configured TEST or a retained H9; L1 keeps running."""
    import pack_new as P
    from analysis_gate_v1 import AnalysisEvidenceRequired,select_pending_configured_test
    root=Path(root);waits=[]
    select_pending_configured_test(root)
    selected=S.state_locked(root).get('native_test',{}).get('configured_candidate')
    if type(selected)is dict and selected.get('state')=='PACKAGED':
        package=selected['package_id'];path=root/'outbox'/(package+'.queued')
        row=S.load(path)
        if row.get('manifest_sha256')!=selected.get('package_sha256'):
            return {'state':'WAIT_CONFIGURED_PACKAGE_REPAIR','item':selected['item'],'blocks_L1':False}
        return {'state':'CONFIGURED_FULL_TEST_PACKAGE_'+row['status'],'package_id':package,'blocks_L1':False}
    if type(selected)is dict and selected.get('state') not in ('ANALYSIS_PASS','TEST_SELECTED'):
        return {'state':'CONFIGURED_TEST_'+str(selected.get('state')),'item':selected.get('item'),'blocks_L1':False}
    if type(selected)is dict and selected.get('state') in ('ANALYSIS_PASS','TEST_SELECTED'):
        item=selected['item'];jobs=[j for j in S.jobs(root)if j.get('item')==item]
        if len(jobs)!=1:raise ValueError('native_configured_package_selected_job')
        job=jobs[0]
        if job.get('status')!='LOCAL_RESULT_READY':return {'state':'WAIT_CONFIGURED_ORIGINAL_PUBLICATION','blocks_L1':False}
        try:
            row=P.package(root,item,job['param_id'],signer=signer)
            if row.get('kind')!='NATIVE_CONFIGURED_FULL_TEST_PACKAGE':raise ValueError('native_configured_full_package_required')
            return {'state':'CONFIGURED_FULL_TEST_PACKAGE_QUEUED','package_id':row['package_id'],'blocks_L1':False}
        except Exception as exc:
            return {'state':'WAIT_CONFIGURED_PACKAGE_REPAIR','item':item,'error':type(exc).__name__,
                'reason':str(exc)[:160],'blocks_L1':False}
    for job in S.jobs(root):
        if (not job.get('native_h9_version')or job.get('stage')!='LOCAL_DEV_H9'
                or job.get('status')!='LOCAL_RESULT_READY'):continue
        param=job.get('param_id')
        pid='research-01-item'+job['item']+'-'+str(param)+'-r55h9v1';path=root/'outbox'/(pid+'.queued')
        if path.exists():continue
        try:
            hold=_native_h9_original_analysis_hold(root,job)
            if hold is not None:
                hold['light_result']=_native_h9_light_fallback(root,job)
                waits.append(hold);continue
            row=P.package(root,job['item'],param,signer=signer)
            if row.get('kind')!='NATIVE_H9_FULL_TEST_PACKAGE':raise ValueError('native_h9_full_package_required')
            return {'state':'H9_FULL_TEST_PACKAGE_QUEUED','package_id':pid,'held_originals_before':len(waits)}
        except AnalysisEvidenceRequired as exc:
            light=_native_h9_light_fallback(root,job)
            waits.append({'light_result':light,'state':'WAIT_H9_ANALYSIS_ORIGINALS','item':job['item'],'reason':str(exc)[:160],'blocks_L1':False});continue
        except Exception as exc:
            if str(exc)=='native_h9_sample_insufficient_no_execution_package':
                light=_native_h9_light_fallback(root,job)
                waits.append({'light_result':light,'state':'WAIT_H9_ECONOMIC_SAMPLE','item':job['item'],'blocks_L1':False});continue
            return {'state':'WAIT_H9_PACKAGE_REPAIR','item':job['item'],'error':type(exc).__name__,'blocks_L1':False}
    if waits:return dict(waits[0],held_originals=len(waits))
    return {'state':'NO_UNPACKAGED_H9_ORIGINAL'}


def native_upload_h9_package(root,*,opener_factory):
    """At most one original archive; a lost response requires exact GET first."""
    import time
    root=Path(root)
    try:
        with S.lock(root/'state/.core-upload.lock',wait=False):
            for path,row,archive,manifest in _native_package_rows(root, development_inspect=[]):
                if row.get('next_attempt_epoch',0)>time.time():continue
                if row.get('attempts',0)and row.get('native_package_state')!='CONFIRMED_ABSENT_SAME_ARCHIVE_PENDING':continue
                if row.get('native_package_state')in {'EXPIRED_ABSENT_NO_RESIGN','ATTEMPT_BOUND_HOLD','UNKNOWN_HOLD_RECEIPT_LOOKUP'}:continue
                if row.get('attempts',0)>=64:
                    row['native_package_state']='ATTEMPT_BOUND_HOLD';S.atomic(path,row)
                    return {'state':'PACKAGE_ATTEMPT_BOUND_HOLD'}
                expiry=datetime.fromisoformat(manifest['expires_at'].replace('Z','+00:00'))
                if expiry.tzinfo is None or datetime.now(timezone.utc)>=expiry:
                    row.update(native_package_state='EXPIRED_ABSENT_NO_RESIGN');S.atomic(path,row)
                    return {'state':'PACKAGE_EXPIRED_NO_RESIGN'}
                raw=archive.read_bytes()
                if S.digest(raw)!=row['archive_sha256']:raise ValueError('native_package_archive_changed_before_send')
                row.update(status='UNKNOWN',native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP',
                    attempts=row.get('attempts',0)+1,native_send_intent_at=S.now())
                S.atomic(path,row)  # crash/lost reply cannot cause a blind second POST
                request=urllib.request.Request(HUB+'/api/research/package',data=raw,method='POST',headers={'Content-Type':'application/zip'})
                try:
                    with opener_factory().open(request,timeout=20)as response:
                        reply=response.read(MAX_RESPONSE+1)
                        if response.status!=200 or len(reply)>MAX_RESPONSE or _content_encoding(response)!='identity':
                            raise ValueError('native_package_reply_status_or_bound')
                    _native_package_receipt(root,path,row,reply,method='ORIGINAL_ARCHIVE_POST')
                    return {'state':row['status'],'package_sha256':row['manifest_sha256']}
                except Exception as exc:return _native_package_failure(root,path,row,exc,operation='POST')
    except Exception as exc:
        return {'state':'PACKAGE_UPLOAD_REPAIR_REQUIRED','error':type(exc).__name__}
    return {'state':'NO_DUE_H9_PACKAGE'}
