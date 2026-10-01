"""Fresh real report -> actual staged consumer -> actual isolated subprocess receipt.

No producer or scheduler invocation on Hub. No protected economic output is read.
"""
import contextlib
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys

from test_third_eye import B, ConsumerTests, caller_function

if __name__=='__main__':
    source=B.parent/'report/fresh-local-report.json'
    report=json.loads(source.read_bytes());metrics=report['seven_dimensions']['retrospective']['1d']['metrics']
    f=ConsumerTests();f.setUp()
    try:
        f.result_report(metrics['development_evaluable']['value'],negative=metrics['development_negative']['value'],
                        zero_trade=metrics['development_zero_trade']['value'],positive=metrics['development_positive']['value'])
        f.report['seven_dimensions']['retrospective']['1d']['metrics']['development_zero_net']['value']=metrics['development_zero_net']['value']
        f.install_consumer_fixture();caller=caller_function();steps=[]
        def call(name):
            output=io.StringIO()
            with contextlib.redirect_stdout(output),contextlib.redirect_stderr(output):
                result=caller(f.root,sys.executable,runner=f.actual_runner)
            steps.append({'name':name,'result':result,'raw_stdout_stderr':output.getvalue(),
                          'persisted_observations':len(f.rows())})
            assert result['event']=='third_eye_report_consumed',result
            return result
        first=call('fresh_real_report_consumer')
        second=call('same_report_replay')
        assert second['persistence_action']=='unchanged_skip'
        folder=next((f.root/'04_reports/operating_daily').glob('qf-daily-*'))
        pointer=folder/'current.json';saved=pointer.read_bytes();pointer.unlink()
        missing=call('source_missing_failure')
        assert missing['status']=='SOURCE_OR_COVERAGE_UNKNOWN'
        pointer.write_bytes(saved)
        recovered=call('same_original_source_restored')
        assert recovered['status']==first['status']
        out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'scope':'BUILDER_MAC_ISOLATED_ACTUAL_CONSUMER_SUBPROCESS_NOT_HUB_DEPLOYMENT',
             'source_report':{'path':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                              'observed_at':report['source_observed_at'],'report_id':report['report_id']},
             'sources':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (B/'stage/10_scripts').glob('*.py')},
             'steps':steps,'durable_decision_rows':f.rows(),'live_writes':False,'qq_calls':0,'model_calls':0,
             'new_economic_evidence':0,'activation_override':'ISOLATED_INTERFACE_ONLY_NEXT_PRODUCTION_SEAL_UNCHANGED',
             'execution_scope':'real cognitive_compute_routing_check and caller function; unrelated market DB writers not run'}
        p=B/('consumer-runtime-proof-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        p.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps({'path':str(p),'steps':[{'name':s['name'],'status':s['result']['status'],'persistence':s['result']['persistence_action']} for s in steps]}))
    finally:f.doCleanups()
