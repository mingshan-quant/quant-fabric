"""Bounded authenticated status read; never prints secrets or response bodies."""
import argparse
import os
import ssl
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from datetime import datetime, timezone
import contract_v1 as C
import supply_core as S

ROOT = Path(r"D:\qf_thin")
CA = r"C:\quant-fabric\workers\local-01\work\worker_releases\V1.1.23.214\cloud_hub_worker_ca.pem"
HUB = "https://47.239.19.85:18080"
MAX_RESPONSE = 50000
MAX_GZIP_LOGICAL_BYTES = 256 * 1024  # explicit candidate, not the wire limit
MAX_GZIP_RATIO = 64


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect_rejected")


def opener():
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


def native_signed_get(path, *, signer, opener_factory, missing=False, missing_proof=None):
    """Existing read authentication, literal full path and no query/proxy fallback."""
    import re
    if not (re.fullmatch(r'/api/research/feedback/[0-9]+/[0-9]+',path)
            or re.fullmatch(r'/api/research/result_receipt/(?:research-01|local-01-qfthin)/[0-9a-f]{64}',path)):
        raise ValueError('native_read_path')
    env={'schema_version':1,'domain':'qf.research.read.v1','method':'GET','path':path,'query':'',
         'producer_id':'research-01','generated_at':datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
         'nonce':os.urandom(16).hex()}
    env['signature']=signer.sign(C.canonical_bytes(env)).hex()
    request=urllib.request.Request(HUB+path,method='GET',headers={'x-qf-read-envelope':C.canonical_bytes(env).decode()})
    try:
        with opener_factory().open(request,timeout=20) as response:
            raw=response.read(MAX_RESPONSE+1)
            if response.status!=200 or len(raw)>MAX_RESPONSE or _content_encoding(response)!='identity':
                raise ValueError('native_read_status_or_bound')
            return raw
    except urllib.error.HTTPError as exc:
        if missing and exc.code==404:
            rejected=exc.read(4097);exc.close()
            try:doc=_native_json(rejected)
            except (ValueError,TypeError,UnicodeError):raise ValueError('native_receipt_404_not_authoritative')from None
            if len(rejected)>4096 or doc!={'detail':'research_result_not_received'}:raise ValueError('native_receipt_404_not_authoritative')
            if missing_proof is not None:missing_proof.update(request=env,http_status=404,body=doc,body_sha256=S.digest(rejected),body_utf8=rejected.decode(),received_at=S.now())
            return None
        raise


def _native_post(path, raw, *, opener_factory, limit=MAX_RESPONSE):
    if path not in('/api/research/feedback/ack','/api/research/result'):
        raise ValueError('native_post_path')
    request=urllib.request.Request(HUB+path,data=raw,method='POST',headers={'Content-Type':'application/json'})
    with opener_factory().open(request,timeout=20)as response:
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
            except Exception:
                row.update(status='NEEDS_REPAIR',native_receipt_state='UNKNOWN',
                           hold_reason='SAME_RAW_POST_UNKNOWN_RECEIPT_GET_FIRST')
                S.atomic(path,row)
                raise
            return {'state':'SAVED_RAW_CONFIRMED','result_sha256':row['result_sha256']}
    return None


def native_cycle(root, *, signer, opener_factory):
    """Receipt GET -> all durable feedback/ACK -> bounded original outbox.

    No status snapshot, transport cursor, remote ACK or economic effect is
    inferred from a chat heartbeat, file mtime, process liveness or local plan.
    """
    import time
    import consume_feedback as F
    import result_delivery as D
    root=Path(root);control=root/'state/native_transport_io.json';prior=S.load(control,{})
    if prior.get('state')=='WAIT_NATIVE_TRANSPORT_REPAIR':return {'state':'WAIT_NATIVE_TRANSPORT_REPAIR'}
    if prior.get('next_attempt_epoch',0)>time.time():return {'state':'NATIVE_TRANSPORT_BACKOFF'}
    try:
        receipts=native_reconcile_results(root,signer=signer,opener_factory=opener_factory)
        if not receipts['complete']:return {'state':'WAIT_RECEIPT_BACKLOG',**receipts}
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
        S.atomic(control,{'state':'SIGNED_CURSOR_SYNCHRONIZED','failures':0,'next_attempt_epoch':0,
            'at':S.now(),'pages':pages,'events':events,'G2':False})
        return {'state':'SIGNED_CURSOR_SYNCHRONIZED','pages':pages,'events':events,'G2':False,'upload':upload}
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
