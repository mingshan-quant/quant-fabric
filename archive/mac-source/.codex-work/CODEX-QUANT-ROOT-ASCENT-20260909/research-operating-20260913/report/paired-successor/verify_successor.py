"""Local tests and guarded ephemeral Hub read only; all artifacts stay here."""
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import runpy
import sys
import time
import unittest

B=Path(__file__).resolve().parent
N=B.parents[1]
sys.path.insert(0,str(B))
import reporting_snapshot as source
import operating_report as report


def save(name,value):
    (B/name).write_bytes(source.json_bytes(value))


def tests():
    import test_paired_report as paired
    old=N.parent/'monitor-daily-20260911/tests/test_reporting.py'
    spec=importlib.util.spec_from_file_location('unchanged_report_test',old)
    legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy);legacy.BASE=B
    suite=unittest.TestSuite();loader=unittest.defaultTestLoader
    for cls in ('PureTests','PreviousWindowTests','StorageTests','DeliveryTests'):
        suite.addTests(loader.loadTestsFromTestCase(getattr(legacy,cls)))
    suite.addTests(loader.loadTestsFromModule(paired.previous))
    suite.addTests(loader.loadTestsFromModule(paired))
    stream=io.StringIO();started=time.monotonic()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    deps=[N/'hub-paired/research_program_controller.py',N/'hub-paired/paired_program_runtime.py',N/'hub-paired/paired_research_contract.py',
          N/'paired/qf_paired_calibration.py',N/'worker/qf_paired_worker.py',N/'hub-paired/test_hub_paired.py']
    save('tests-result.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'scope':'BUILDER_SYNTHETIC_REAL_HUB_CONSUMER_AND_CORE_PLUS_PRIOR_REPORT_TESTS',
        'run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
        'elapsed_ms':round((time.monotonic()-started)*1000,3),'raw_output':stream.getvalue(),
        'dependencies':[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in deps],
        'real_dispatch':False,'real_delivery':False,'independent_acceptance':False})
    print(stream.getvalue())
    if not result.wasSuccessful():raise SystemExit(1)


def snapshot():
    run=runpy.run_path(str(N/'context.py'),run_name='readonly_successor_context')['run']
    code='SOURCES='+repr({n:(B/(n+'.py')).read_text() for n in ('reporting_snapshot','reporting_dimensions')})+r'''
import sys,types,datetime,time,json,hashlib
from pathlib import Path
root=Path('/opt/quant-fabric');sys.path.insert(0,str(root/'10_scripts'))
preimage=[]
for n in ('reporting_snapshot.py','reporting_dimensions.py','operating_report.py','research_program_controller.py','paired_research_contract.py','qf_paired_calibration.py'):
 p=root/'10_scripts'/n
 preimage.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None,'bytes':p.stat().st_size if p.exists() else None})
for name in SOURCES:sys.modules[name]=types.ModuleType(name)
for name in ('reporting_snapshot','reporting_dimensions'):
 exec(compile(SOURCES[name],'<ephemeral-report-successor-'+name+'>','exec'),sys.modules[name].__dict__)
s=sys.modules['reporting_snapshot'];now=datetime.datetime.now(datetime.timezone.utc);started=time.monotonic()
value=s.collect_snapshot(root,window_end=s.window_for(now)['end'],observed_at=now)
print(json.dumps({'at':now.isoformat(),'scope':'READ_ONLY_EPHEMERAL_NOT_DEPLOYED_NOT_DELIVERED',
 'hub_runtime_ms':round((time.monotonic()-started)*1000,3),'preimages':preimage,'snapshot':value},ensure_ascii=False))
'''
    raw=run(code,90);save('fresh-staged-snapshot.json',raw)
    snap=raw['snapshot'];value=report.project_report(snap,as_of=source.stamp(snap['window']['end']),generated_at=source.stamp(snap['source_observed_at']))
    save('fresh-local-report.json',value);(B/'fresh-local-report.md').write_text(report.render_markdown(value))
    assert report.render_markdown(json.loads((B/'fresh-local-report.json').read_bytes()))==(B/'fresh-local-report.md').read_text()
    save('runtime-proof.json',{'at':raw['at'],'hub_runtime_ms':raw['hub_runtime_ms'],
        'paired_selector':snap['source_watermarks']['paired_receipts'],'preimages':raw['preimages'],
        'report_artifacts':[{'path':str(B/n),'bytes':(B/n).stat().st_size,'sha256':hashlib.sha256((B/n).read_bytes()).hexdigest()} for n in ('fresh-local-report.json','fresh-local-report.md')],
        'real_paired_execution_proven':False,'live_deployment':False,'owner_delivery':False})
    print((B/'runtime-proof.json').read_text())


if __name__=='__main__':
    tests() if sys.argv[-1]=='tests' else snapshot()
