"""Freeze local raw test output and cross-branch consumer proof; never deploy."""
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B))
import test_evolution
import test_third_eye


def tests():
    loader=unittest.defaultTestLoader
    suite=loader.loadTestsFromModule(test_evolution)
    suite.addTests(loader.loadTestsFromModule(test_third_eye))
    old=B.parents[1]/'monitor-daily-20260911/tests/test_attention.py'
    spec=importlib.util.spec_from_file_location('legacy_attention',old);legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
    legacy.VARIANT=str(B/'stage/10_scripts')
    suite.addTests(loader.loadTestsFromTestCase(legacy.GateTests))
    suite.addTests(loader.loadTestsFromTestCase(legacy.InstalledConsumerTests))
    output=io.StringIO();start=time.monotonic()
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    shell=subprocess.run(['bash','-n',str(B/'stage/09_configs/hermes/scripts/evolution_sentinel.sh')],capture_output=True,text=True)
    data={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'BUILDER_MAC_ISOLATED_ONLY',
          'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
          'elapsed_seconds':time.monotonic()-start,'shell_check_exit':shell.returncode,
          'stdout_stderr':output.getvalue(),'real_qq_calls':0,'economic_model_calls':0,
          'live_state_writes':0,'inherited_test_sha256':hashlib.sha256(old.read_bytes()).hexdigest()}
    p=B/('tests-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');print(output.getvalue());print(p)
    if not result.wasSuccessful() or shell.returncode:raise SystemExit(1)


def combined():
    import tempfile
    from test_evolution import evo
    branch=B.parent/'report';sys.path.insert(0,str(branch))
    spec=importlib.util.spec_from_file_location('candidate_report',branch/'operating_report.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    report=json.loads((branch/'fresh-local-report.json').read_bytes())
    source_sha=hashlib.sha256((branch/'fresh-local-report.json').read_bytes()).hexdigest()
    fixture=test_evolution.SourceTests();fixture.setUp()
    try:
        end=evo.stamp(report['window']['end']);fixture.now=evo.stamp(report['generated_at'])
        folder=module.directory(fixture.root,end)
        report['seal']={'report_id':report['report_id'],'window':report['window'],'sealed_at':report['generated_at'],'scope':'ISOLATED_CONSUMER_TEST_NOT_PRODUCTION_SEAL'}
        fixture.write_json(str(folder.relative_to(fixture.root)/'seal.json'),report['seal'])
        pointer={'report_id':report['report_id'],'source_identity':report['source_identity']}
        for kind,raw in [('json',module.json_bytes(report)),('md',module.render_markdown(report).encode())]:
            p=folder/'revisions'/('0001.'+kind);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
            pointer[kind]={'path':'revisions/0001.'+kind,'sha256':hashlib.sha256(raw).hexdigest()}
        fixture.write_json(str(folder.relative_to(fixture.root)/'current.json'),pointer)
        result=evo.evaluate(fixture.root,fixture.now,report_reader=module.read_ready,migration_effective_at=end)
        assert result['migration_status']=='DUTIES_REPRESENTED_BY_CURRENT_REPORT',result
        assert not any(i['code'] in ('OPERATING_DUTY_INVALID','REPORT_PUBLICATION_MISSING_OR_INVALID') for i in result['issues']),result
        out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'FRESH_READONLY_SNAPSHOT_RENDERED_AND_CHECKED_IN_MAC_FIXTURE_NOT_PUBLISHED',
             'source_report_sha256':source_sha,'report_branch_source_hashes':{n:hashlib.sha256((branch/n).read_bytes()).hexdigest() for n in ('operating_report.py','reporting_dimensions.py','reporting_snapshot.py')},
             'monitor_source_sha256':hashlib.sha256((B/'stage/10_scripts/evolution_sentinel.py').read_bytes()).hexdigest(),
             'result':result,'real_qq_calls':0,'live_state_writes':0}
        out['activation_override']='ISOLATED_INTERFACE_PROOF_ONLY; PRODUCTION_NEXT_SEAL_NOT_REWRITTEN'
        p=B/('combined-consumer-proof-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json');p.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps({'path':str(p),'status':result['status'],'issues':result['issues'],'migration':result['migration_status']}))
    finally:fixture.tmp.cleanup()


if __name__=='__main__':
    combined() if sys.argv[-1]=='combined' else tests()
