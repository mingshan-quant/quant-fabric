"""Recompute scoped Builder chain from raw Worker and canonical receipts."""
import hashlib
import json
from context import B, REMOTE, save, stage_files

def digest(raw): return hashlib.sha256(raw).hexdigest()
def main():
    r=json.loads((B/'runtime/final-runtime.json').read_bytes())
    e=r['evidence']['parsed'];raw=r['evidence']['raw_utf8'].encode()
    assert json.loads(raw)==e and digest(raw)==r['evidence']['sha256']
    p=B/'runtime/worker-original-evidence.json'
    if p.exists(): assert p.read_bytes()==raw
    else:
        with p.open('xb') as f:f.write(raw)
    tr=e['transport'];obs=tr['events'][-1]['observation']
    assert tr['attempts']==1 and tr['cache_hit'] is False
    assert tr['bytes']==obs['bytes_received']==obs['bytes_written']==obs['declared_content_length']==268972
    assert tr['sha256']==obs['content_sha256']=='ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131'
    assert obs['phase']=='verified' and all(obs[x] for x in ('response_complete','integrity_verified','fsync_completed'))
    server=[s for s in r['server_transfer_records'] if s['transfer_id']==obs['transfer_id']]
    assert len(server)==1 and server[0]['api_loaded_source_sha256']==obs['api_source_sha256']==r['deployed'][0]['sha256']
    assert server[0]['content_bytes']==tr['bytes'] and server[0]['content_sha256']==tr['sha256']
    assert server[0]['stage']=='body_sent_to_asgi' and server[0]['receiver_completion_proven'] is False
    assert '127.0.0.1:55066 - "GET /api/research-artifact/private/' in r['tls_journal']
    mux=[line for line in r['mux_journal'].splitlines() if "('127.0.0.1', 55066)" in line]
    assert mux,'MUX_BACKEND_CONNECTION_CORRELATION_MISSING'
    records=r['records'];commits=sorted(set(x['commit'] for x in records))
    assert commits==[3393,3398,3399,3400]
    claims=[x['record'] for x in records if x['record'].get('status')=='claimed'];assert len(claims)==1
    claim=claims[0];binding=e['preflight_binding']
    assert binding['current_claim']=={k:claim[k] for k in ('task_id','claim_id','worker_generation')}
    results=[x['record'] for x in records if x['ledger'].endswith('/results.jsonl')];assert len(results)==1 and results[0]['status']=='success'
    for field in ('engine_started','economic_execution_performed','allocation_created','reservation_created','settlement_performed','formal_acceptance'):
        assert e[field] is False
    assert e['metering']['execution_attempts']==e['metering']['model_calls']==e['metering']['external_paid_calls']==0
    assert e['quality']['events']==73 and e['quality']['no_economic_results_computed'] is True
    proof={'schema':'qf_private_transport_live_proof_v1','fact_cutoff':r['at'],'task_id':r['task_id'],
       'claim_id':claim['claim_id'],'worker_generation':claim['worker_generation'],
       'canonical_commits':commits,'result_id':results[0]['result_id'],
       'evidence':{k:v for k,v in r['evidence'].items() if k in ('path','sha256','bytes')},
       'runtime_identity':binding['runtime_identity'],'transfer_id':obs['transfer_id'],
       'private_input_sha256':tr['sha256'],'bytes_received':tr['bytes'],'download_elapsed_seconds':tr['elapsed_seconds'],
       'fresh_get_attempts':tr['attempts'],'cache_hit':False,'api_loaded_source_sha256':obs['api_source_sha256'],
       'mux_backend_port':55066,'mux_connection_lines':mux,
       'scope':'Final deployed API and actual authenticated118 Worker, same immutable73 input; engineering preflight only',
       'historical117_failure_phase':'private_input_download/socket_timeout; finer phase unrecoverable',
       'counterfactual117_unmodified_success_ref':REMOTE+'/probe117/server-readback.json',
       'api_headers_alone_are_not_independent_attestation':True,'server_send_alone_is_not_receiver_completion':True,
       'opaque_mux_bytes_are_not_artifact_bytes':True,'long_term_failure_rate_improvement':'NOT_YET_MEASURED',
       'economic_result_increment':0,'new_economic_attempts':0,'independent_acceptance':False}
    q=save('runtime/verified-live-chain.json',proof);stage_files([p,q,B/'verify_live_chain.py'])
    print(json.dumps(proof))

if __name__=='__main__':main()
