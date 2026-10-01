"""Local regression plus optional guarded, read-only Hub snapshot in an ephemeral process."""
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

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B))
import reporting_snapshot as source
import operating_report as report


def tests():
    import test_dimensions
    old = B.parents[1] / 'monitor-daily-20260911/tests/test_reporting.py'
    spec = importlib.util.spec_from_file_location('inherited_report_tests', old)
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    legacy.BASE = B
    suite = unittest.TestSuite()
    loader = unittest.defaultTestLoader
    for cls in ('PureTests', 'PreviousWindowTests', 'StorageTests', 'DeliveryTests'):
        suite.addTests(loader.loadTestsFromTestCase(getattr(legacy, cls)))
    suite.addTests(loader.loadTestsFromModule(test_dimensions))
    output = io.StringIO()
    started = time.monotonic()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'kind': 'BUILDER_LOCAL_SYNTHETIC',
        'run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'skipped': len(result.skipped), 'elapsed_seconds': time.monotonic()-started,
        'raw_output': output.getvalue(), 'economic_writes': 0, 'real_delivery_calls': 0,
        'legacy_suite': str(old), 'legacy_suite_sha256': hashlib.sha256(old.read_bytes()).hexdigest()}
    (B / 'tests-result.json').write_text(json.dumps(out, ensure_ascii=False, indent=2)+'\n')
    print(output.getvalue())
    if not result.wasSuccessful():
        raise SystemExit(1)


def snapshot():
    run = runpy.run_path(str(B.parent / 'context.py'), run_name='report_readonly_context')['run']
    code = "SOURCES="+repr({name:(B/(name+'.py')).read_text() for name in ('reporting_snapshot','reporting_dimensions')})+r'''
import sys,types,datetime,json,time
from pathlib import Path
for name in SOURCES:sys.modules[name]=types.ModuleType(name)
for name in ('reporting_snapshot','reporting_dimensions'):
 exec(compile(SOURCES[name],'<staged-readonly-'+name+'>','exec'),sys.modules[name].__dict__)
s=sys.modules['reporting_snapshot'];now=datetime.datetime.now(datetime.timezone.utc);t=time.monotonic()
value=s.collect_snapshot(Path('/opt/quant-fabric'),window_end=s.window_for(now)['end'],observed_at=now)
print(json.dumps({'execution_mode':'EPHEMERAL_PYTHON_PROCESS_READONLY_NO_DEPLOY_NO_GENERATE_NO_SEND',
 'elapsed_seconds':time.monotonic()-t,'snapshot':value},ensure_ascii=False))
'''
    raw = run(code, 45)
    (B/'fresh-staged-snapshot.json').write_text(json.dumps(raw,ensure_ascii=False,indent=2)+'\n')
    data = raw['snapshot']
    value = report.project_report(data, as_of=source.stamp(data['window']['end']),
                                  generated_at=source.stamp(data['source_observed_at']))
    (B/'fresh-local-report.json').write_bytes(source.json_bytes(value))
    (B/'fresh-local-report.md').write_text(report.render_markdown(value))
    assert report.render_markdown(json.loads((B/'fresh-local-report.json').read_bytes())) == (B/'fresh-local-report.md').read_text()
    print(json.dumps({'elapsed_seconds':raw['elapsed_seconds'],'current':value['seven_dimensions']['retrospective']['1d']['metrics'],
          'coverage':{k:{name:p.get(name) for name in ('coverage_complete','economic_coverage_complete','observed_event_count','event_gap_count')}
                      for k,p in value['seven_dimensions']['retrospective'].items() if p}},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    tests() if sys.argv[-1] == 'tests' else snapshot()
