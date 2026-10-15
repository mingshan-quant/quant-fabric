"""Main's fixed post-install report sender preflight; no sending action available.

Use the original physical Python -I -B and original HERMES_HOME. This loads the
installed closed report source, performs its bounded SDK/PM preflight and tests
one fixed synthetic text through the original body guard. PM leases are real
effects; the original exit cleanup releases them. No report/intent is created.
"""
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
SPEC_ID = '63a2b4d6a95b57566a796af6d856db538919aea5fc353873a7c86d401af02ce2'
REPORT_SHA = 'd8c1aeece3bb29d4099a8aeaf36acec0206f8904c02d2950ed4a4331c952c580'

def main():
    report=None
    try:
        sys.path.insert(0,str(ROOT/'10_scripts'))
        import operating_report as report
        identity=report._QF_REPORT_CLOSURE_IDENTITY
        if (identity.get('spec_id')!=SPEC_ID or identity.get('generation')!='new' or
            identity.get('files',{}).get('operating_report.py',{}).get('sha256')!=REPORT_SHA):
            raise ValueError('REPORT_SOURCE_BINDING')
        sender=report.native_sender(ROOT)
        proof=sender.preflight('日报发送链隔离预检：不发送。\n'.encode())
        print(json.dumps({'schema':'report_sender_native_preflight_v1',
            'status':'PREFLIGHT_VERIFIED_NOT_SENT','spec_id':SPEC_ID,
            'sdk_binding_sha256':sender.report_sdk_binding_sha256,
            'single_synthetic_body_guard':proof['native_chunks']==1,
            'native_send_attempted':False,'QQ_Email_Model_Provider_calls':0,
            'home_noop_observations':getattr(report,'_REPORT_HOME_NOOP_OBSERVATIONS',[]),
            'qualification':'Original selected dependency environment and reserved origin preflight only; not real report delivery or provider acceptance'}))
        return 0
    except Exception as exc:
        failure=(report._native_failure(exc,'SENDER_FACTORY') if report is not None else
            {'schema':'report_native_first_failure_v1','stage':'REPORT_CLOSURE','predicate':'UNMAPPED',
             'exception_class':type(exc).__name__ if type(exc).__name__ in ('ValueError','RuntimeError','OSError','ImportError') else 'OTHER',
             'raw_error_exported':False,'first_failure_preserved':True,'native_send_attempted':False,'automatic_send_retry':False})
        print(json.dumps({'schema':'report_sender_native_preflight_v1','status':'REFUSED_NOT_SENT',
            'first_failure':failure,'native_send_attempted':False,'QQ_Email_Model_Provider_calls':0,
            'home_noop_observations':getattr(report,'_REPORT_HOME_NOOP_OBSERVATIONS',[]) if report is not None else []}))
        return 2

if __name__=='__main__':raise SystemExit(main())
