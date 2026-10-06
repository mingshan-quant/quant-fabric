"""Fixed typed status operation callable from original observer/receiver.

No queue/scheduler, models, Git, credentials, source or ledger writes. This reader
must run in the qualified readonly child; only original parent publishes output.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import readonly_sources as readers
import runtime_visibility as v

QUERY_SCHEMA='quant-fabric/runtime-state-query/1'
RESPONSE_SCHEMA='quant-fabric/runtime-state-response/1'
TARGET='cloud-hub-01'
AUDIENCE='private_repository_1400728485_project'

def reader_identity():
    modules={'state_consumer.py':sys.modules[__name__],'readonly_sources.py':readers,
             'canonical_headers.py':readers.canonical_headers,'runtime_visibility.py':v}
    return {name:{'sha256':hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                  'resolved_path_sha256':v.digest(str(Path(module.__file__).resolve(strict=True)))}
            for name,module in modules.items()}

def validate_query(doc,now):
    v.bounded(doc)
    v.require(type(doc) is dict and set(doc)=={'schema','target','audience','request'},'STATE_QUERY_SHAPE')
    v.require(doc['schema']==QUERY_SCHEMA and doc['target']==TARGET and doc['audience']==AUDIENCE,'STATE_TARGET_OR_AUDIENCE')
    v.request(doc['request'],now)
    return v.digest(doc)

def consume(doc,*,root,service_probe=None,service_observation=None,report_observation=None,clock=readers.utc_now):
    identity=validate_query(doc,clock())
    sources=readers.collect(root,service_probe=service_probe,report_observation=report_observation,clock=clock)
    if service_observation is not None:sources['services']=service_observation
    now=clock();snapshot=v.project(doc['request'],sources,generated_at=now)
    diagnostics=[]
    for role,source in sources.items():
        raw=source['data'];error=raw.get('diagnostic') or raw.get('sqlite_failure') if type(raw) is dict else None
        if type(error) is dict:
            diagnostics.append({'source':role,'error_class':v.code(error.get('error_class')),
                'sqlite_error_code':v.integer(error.get('sqlite_error_code',error.get('code'))),
                'sqlite_error_name':v.code(error.get('sqlite_error_name',error.get('name'))),
                'validation_reason':v.code(error.get('validation_reason'))})
    result={'schema':RESPONSE_SCHEMA,'target':TARGET,'audience':AUDIENCE,'business_identity':identity,
        'request_id':doc['request']['request_id'],'request_identity':v.digest(doc['request']),
        'collected_at':now,'status':'OBSERVED_WITH_GAPS' if snapshot['gaps'] else 'BOUNDED_STATE_OBSERVED',
        'snapshot':snapshot,'read_diagnostics':diagnostics,
        'reader_sources':reader_identity(),
        'authority':'READ_ONLY_STATE_NOT_CUSTODY_ACCEPTANCE_CLAIM_OR_ENGINE_EXECUTION',
        'production_source_writes':0,'model_or_provider_or_worker_calls':0,'independent_acceptance':False}
    v.require(len(v.encoded(result))<=65536,'STATE_RESPONSE_BYTE_LIMIT')
    return result

def validate_response(doc,response,now):
    identity=validate_query(doc,now);v.bounded(response)
    keys={'schema','target','audience','business_identity','request_id','request_identity','collected_at','status',
          'snapshot','read_diagnostics','reader_sources','authority','production_source_writes','model_or_provider_or_worker_calls','independent_acceptance'}
    v.require(type(response) is dict and set(response)==keys,'STATE_RESPONSE_SHAPE')
    v.require(response['schema']==RESPONSE_SCHEMA and response['target']==TARGET and response['audience']==AUDIENCE and
              response['business_identity']==identity and response['request_id']==doc['request']['request_id'] and
              response['request_identity']==v.digest(doc['request']),'STATE_RESPONSE_ASSOCIATION')
    v.require(response['status'] in ('OBSERVED_WITH_GAPS','BOUNDED_STATE_OBSERVED') and
              response['authority']=='READ_ONLY_STATE_NOT_CUSTODY_ACCEPTANCE_CLAIM_OR_ENGINE_EXECUTION' and
              type(response['production_source_writes']) is int and response['production_source_writes']==0 and
              type(response['model_or_provider_or_worker_calls']) is int and response['model_or_provider_or_worker_calls']==0 and
              response['independent_acceptance'] is False,'STATE_RESPONSE_AUTHORITY')
    snapshot=response['snapshot']
    sources=response['reader_sources']
    v.require(type(sources) is dict and set(sources)=={'state_consumer.py','readonly_sources.py','canonical_headers.py','runtime_visibility.py'} and
              all(type(item) is dict and set(item)=={'sha256','resolved_path_sha256'} and v.pin(item['sha256']) and
                  v.pin(item['resolved_path_sha256']) for item in sources.values()),'STATE_LOADED_READER_IDENTITY')
    v.require(type(snapshot) is dict and snapshot.get('schema')==v.SCHEMA and
              snapshot.get('business_request_id')==doc['request']['request_id'] and
              snapshot.get('business_request_identity')==v.digest(doc['request']) and
              snapshot.get('authority')=='DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE' and
              snapshot.get('formal_acceptance') is False and snapshot.get('production_execution') is False,
              'STATE_SNAPSHOT_ASSOCIATION_OR_AUTHORITY')
    body=dict(snapshot);sha=body.pop('snapshot_identity',None)
    v.require(v.pin(sha) is not None and sha==v.digest(body),'STATE_SNAPSHOT_HASH')
    v.require(snapshot['generated_at']==response['collected_at'] and
              v.stamp(doc['request']['issued_at'])<=v.stamp(response['collected_at'])<=v.stamp(now),'STATE_RESPONSE_CLOCK')
    v.require(type(snapshot.get('gaps')) is list and response['status']==('OBSERVED_WITH_GAPS' if snapshot['gaps'] else 'BOUNDED_STATE_OBSERVED'),
              'STATE_RESPONSE_COVERAGE_LABEL')
    v.require(type(snapshot.get('model_or_network_calls')) is int and snapshot['model_or_network_calls']==0 and
              type(snapshot.get('ledger_writes')) is int and snapshot['ledger_writes']==0 and
              snapshot.get('account_trades')=='UNKNOWN' and snapshot.get('real_account_orders') is None and
              snapshot.get('realized_net') is None,'STATE_RESPONSE_FINANCIAL_OR_WRITE_ASSERTION')
    v.require(len(v.encoded(response))<=65536,'STATE_RESPONSE_BYTE_LIMIT')
    return identity

def main():
    # --root is FIXED trusted installed argv; a Git business request cannot set it.
    parser=argparse.ArgumentParser();parser.add_argument('--root',required=True);args=parser.parse_args()
    try:
        raw=sys.stdin.buffer.read(16385);v.require(len(raw)<=16384,'STATE_QUERY_BYTE_LIMIT')
        incoming=readers.parse_json(raw)
        v.require(type(incoming) is dict and set(incoming)=={'query','preobservations'} and
                  type(incoming['preobservations']) is dict and set(incoming['preobservations'])<={'services','report_summary'},'STATE_CHILD_INPUT')
        doc=incoming['query'];pre=incoming['preobservations']
        result=consume(doc,root=args.root,service_observation=pre.get('services'),report_observation=pre.get('report_summary'))
        sys.stdout.buffer.write(v.encoded(result));return 0
    except (ValueError,OSError,TypeError,KeyError,OverflowError):
        sys.stdout.write('{"status":"FAILED_CLOSED","reason":"INVALID_OR_UNAVAILABLE_TYPED_STATE_OPERATION"}\n');return 2

if __name__=='__main__':raise SystemExit(main())
