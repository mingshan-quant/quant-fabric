"""Isolated ABI/boundary tests. No installed Freqtrade run or capacity proof."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
MODULE=ROOT/'runtime/worker/qf_freqtrade_engineering_compare.py'
spec=importlib.util.spec_from_file_location('comparison_candidate',MODULE)
q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)


def record(version):
    return dict(version=version,python='/bound/venv/python',python_sha256='a'*64,
                source_root='/bound/source',sys_prefix='/bound/venv')


def report(rec):
    data=q.fixture();cases=[]
    for short in (False,True):
        closing=90 if short else 110
        for leverage in (1,3):
            for funding in ('-0.25','0','0.25'):
                value=(10-(0.19 if short else 0.21))+float(funding)
                cases.append(dict(short=short,leverage=leverage,funding=funding,
                                  native_profit_abs=value,native_profit_ratio=value/(100/leverage),
                                  diagnostic=q.cost_diagnostic(short,closing,funding,value,leverage)))
    return dict(schema=q.SCHEMA,status='ENGINEERING_SYNTHETIC_ONLY',complete=True,runtime=rec,
                cache='none',economic_evidence=False,full_backtest=False,
                input_sha256=hashlib.sha256(q.canonical(data)).hexdigest(),
                cost_sha256=hashlib.sha256(q.canonical(data['cost'])).hexdigest(),
                strategy_sha256=q.profiles()['strategy_sha256'],rows=96,
                vectors={k:[0]*96 for k in ('enter_long','enter_short','exit_long','exit_short')},cases=cases,
                funding_reprocessing_fragment={'scope':'MOCK_PARENT_TEST_NOT_NATIVE'},
                measurements={'child_elapsed_seconds':0.01,'child_cpu_seconds':0.01,'strategy_seconds':0.001,
                              'calculator_seconds':0.001,'peak_memory':{'bytes':None,'method':'UNKNOWN'}})


class FinishedProcess:
    """Explicit parent test double; never starts a process or Freqtrade."""
    pid=12345
    returncode=0
    def poll(self):return self.returncode


class Tests(unittest.TestCase):
    def test_profiles_and_strategy_are_fixed(self):
        self.assertEqual(q.sha_file(MODULE.with_name('qf_freqtrade_engineering_profiles.json')),q.PROFILE_SHA)
        self.assertEqual(q.sha_file(MODULE.with_name('qf_freqtrade_engineering_strategy.py')),q.profiles()['strategy_sha256'])

    def test_fixed_synthetic_rows_cost_and_no_capacity_claim(self):
        f=q.fixture();self.assertEqual(len(f['rows']),96)
        self.assertEqual(f['rows'][0]['date'],'2000-01-01T00:00:00+00:00')
        self.assertEqual(f['cache'],'none');self.assertIs(f['economic_evidence'],False)
        a=report(record('2026.8'));b=report(record('2026.9'))
        result=q.compare_reports([a,b]);self.assertTrue(result['synthetic_cases_equal'])
        self.assertEqual(result['daily_capacity'],'NOT_MEASURED_DO_NOT_EXTRAPOLATE')

    def test_funding_once_and_not_leverage_scaled(self):
        for short in (False,True):
            close=90 if short else 110;base=9.81 if short else 9.79
            for leverage in (1,3):
                self.assertTrue(q.cost_diagnostic(short,close,'0.25',base+.25,leverage)['consistent'])
                self.assertFalse(q.cost_diagnostic(short,close,'0.25',base+.50,leverage)['consistent'])
        for v in (True,'NaN','Infinity'):
            with self.assertRaises(Exception):q.decimal(v)

    def test_real_selected_funding_fragment_counterexample(self):
        fragments=json.loads((Path(__file__).parent/'fixtures/funding_fragments.json').read_text())
        observed=[]
        for version in ('2026.8','2026.9'):
            f=fragments[version]
            self.assertEqual(f['source_sha256'],q.profiles()[version]['pins']['freqtrade/persistence/trade_model.py'])
            wrapped='class LocalTrade:\n    def update_trade(self, order):\n'+''.join('        '+line+'\n' for line in f['source'].splitlines())
            observed.append(q.funding_fragment(wrapped)['order_funding_after'])
        self.assertEqual(observed,[0.0,0.25])

    def test_terminal_and_scope_counterexamples(self):
        good=report(record('2026.8'))
        for key,value in [('complete',False),('complete',1),('status','ACCEPTED'),('full_backtest',True),('cache','day'),('economic_evidence',True)]:
            with self.subTest(key=key,value=value):
                bad=copy.deepcopy(good);bad[key]=value
                with self.assertRaises(ValueError):q.validate_report(bad,good['runtime'])

    def test_same_wrong_hashes_cannot_pass_as_fixed_data(self):
        for key in ('input_sha256','cost_sha256','strategy_sha256','rows'):
            a=report(record('2026.8'));b=report(record('2026.9'))
            a[key]=b[key]=97 if key=='rows' else 'f'*64
            with self.assertRaises(ValueError):q.compare_reports([a,b])

    def test_missing_duplicate_boolean_case_and_vector_rejected(self):
        good=report(record('2026.8'))
        for variant in range(5):
            bad=copy.deepcopy(good)
            if variant==0:bad['cases'].pop()
            elif variant==1:bad['cases'][1]=bad['cases'][0]
            elif variant==2:bad['cases'][0]['leverage']=True
            elif variant==3:bad['vectors']['enter_long'][0]=True
            else:bad['vectors']['enter_long'].pop()
            with self.assertRaises(ValueError):q.validate_report(bad,good['runtime'])

    def test_wrong_profit_diagnostic_and_unknown_memory_not_zero(self):
        good=report(record('2026.8'));q.validate_report(good,good['runtime'])
        bad=copy.deepcopy(good);bad['cases'][0]['native_profit_abs']=123
        with self.assertRaises(ValueError):q.validate_report(bad,good['runtime'])
        bad=copy.deepcopy(good);bad['measurements']['peak_memory']={'bytes':0,'method':'UNKNOWN'}
        with self.assertRaises(ValueError):q.validate_report(bad,good['runtime'])

    def parent_run(self,edit=None,oversize=False):
        with tempfile.TemporaryDirectory() as directory:
            calls=[]
            def launch(argv,**kw):
                calls.append((argv,kw));capsule=json.loads(Path(argv[-1]).read_text())
                r=report(capsule['runtime'])
                if edit:edit(r)
                Path(argv[-1]).with_name('result.json').write_bytes(q.canonical(r))
                if oversize:kw['stdout'].write(b'x'*(q.MAX_RAW+1));kw['stdout'].flush()
                return FinishedProcess()
            with patch.object(q,'validate_runtime',side_effect=lambda x:x),patch.object(q.subprocess,'Popen',side_effect=launch):
                result=q.run_comparison([record('2026.8'),record('2026.9')],directory,run_name='qf-ft-engineering-unit')
            persisted=json.loads((Path(directory)/'qf-ft-engineering-unit/receipt.json').read_text())
            self.assertEqual(result,persisted)
            return result,calls

    def test_parent_fixed_abi_preserves_venv_and_measurements(self):
        result,calls=self.parent_run()
        self.assertEqual(result['status'],'COMPLETE_ENGINEERING_ONLY');self.assertEqual(len(calls),2)
        for argv,kw in calls:
            self.assertEqual(argv[0],'/bound/venv/python');self.assertEqual(argv[1:3],['-B','-I'])
            self.assertIs(kw['shell'],False);self.assertNotIn('API_KEY',kw['env'])
        self.assertEqual(len(result['slots']),2)
        self.assertTrue(all(x['result_size_bytes']>0 for x in result['slots']))
        self.assertGreater(result['storage_bytes_before_final_receipt'],0)

    def test_exit_zero_incomplete_stops_before_second_runtime(self):
        result,calls=self.parent_run(edit=lambda r:r.update(complete=False))
        self.assertEqual(result['status'],'HELD');self.assertEqual(len(calls),1)

    def test_fast_exit_oversize_is_not_missed(self):
        result,calls=self.parent_run(oversize=True)
        self.assertEqual(result['status'],'HELD');self.assertEqual(len(calls),1)
        self.assertIn('raw_output_limit',result['failure'])

    def test_nonzero_child_stops_without_retry(self):
        with tempfile.TemporaryDirectory() as d:
            proc=FinishedProcess();proc.returncode=2
            with patch.object(q,'validate_runtime',side_effect=lambda r:r),patch.object(q.subprocess,'Popen',return_value=proc) as launch:
                result=q.run_comparison([record('2026.8'),record('2026.9')],d,run_name='qf-ft-engineering-nonzero')
            self.assertEqual(result['status'],'HELD');self.assertEqual(launch.call_count,1)
            self.assertEqual(result['slots'][0]['exit_code'],2)

    def test_timeout_and_unconfirmed_exit_are_distinct(self):
        for unknown in (False,True):
            with tempfile.TemporaryDirectory() as d:
                proc=FinishedProcess();proc.poll=lambda:None
                proc.terminate=lambda:None;proc.kill=lambda:None
                def wait(timeout):
                    if unknown:raise subprocess.TimeoutExpired('FIXED_CHILD_ABI',timeout)
                    proc.returncode=-15;return -15
                proc.wait=wait
                with patch.object(q,'validate_runtime',side_effect=lambda r:r),patch.object(q.subprocess,'Popen',return_value=proc) as launch,patch.object(q.time,'monotonic',side_effect=[0,.1,.2,2,3]):
                    result=q.run_comparison([record('2026.8'),record('2026.9')],d,run_name='qf-ft-engineering-timeout',timeout_seconds=1)
                self.assertEqual(launch.call_count,1)
                self.assertEqual(result['status'],'UNKNOWN' if unknown else 'HELD')
                self.assertEqual(result['slots'][0]['status'],'UNKNOWN_PROCESS_EXIT' if unknown else 'TIMEOUT')

    def test_source_pin_drift_and_interpreter_drift(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);python=root/'python';python.write_bytes(b'NOT_AN_EXECUTABLE')
            source=root/'freqtrade';source.mkdir();file=source/'__init__.py';file.write_bytes(b'fixed')
            r=dict(version='2026.8',python=str(python),python_sha256=q.sha_file(python),source_root=d,sys_prefix=d)
            with patch.object(q,'profiles',return_value={'2026.8':{'pins':{'freqtrade/__init__.py':q.sha_file(file)}}}):
                q.validate_runtime(r);file.write_bytes(b'drift')
                with self.assertRaisesRegex(ValueError,'source_drift'):q.validate_runtime(r)
            python.write_bytes(b'drift')
            with self.assertRaisesRegex(ValueError,'python_drift'):q.validate_runtime(r)

    def test_old_run_no_overwrite_and_deadline_types(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d,'qf-ft-engineering-old').mkdir()
            with self.assertRaisesRegex(ValueError,'existing_run'):q.run_comparison([],d,run_name='qf-ft-engineering-old')
            for value in (True,0,121,1.5):
                with self.assertRaises(ValueError):q.run_comparison([],d,run_name='qf-ft-engineering-other',timeout_seconds=value)

    def test_typed_request_cannot_select_executable_strategy_or_cost(self):
        good={'schema':'qf_freqtrade_engineering_micro_request_v1','input_id':'synthetic-hourly-96-cost-v1','run_name':'qf-ft-engineering-request','timeout_seconds':90}
        with patch.object(q,'run_comparison',return_value={'status':'MOCK_NOT_RUN'}) as call:
            q.run_comparison_request(good,[], '/trusted/workspace')
            call.assert_called_once_with([], '/trusted/workspace',run_name=good['run_name'],timeout_seconds=90)
        for key in ('python','source_root','argv','strategy','cost','runtime_records'):
            bad={**good,key:'UNTRUSTED'}
            with self.assertRaises(ValueError):q.run_comparison_request(bad,[], '/trusted/workspace')
        with self.assertRaises(ValueError):q.run_comparison_request({**good,'input_id':'research-original'},[], '/trusted/workspace')

    def test_boundary_network_nested_process_private_read_write(self):
        # Audit hooks are permanent: isolate this standard-library-only probe.
        script='''import importlib.util, json, pathlib, socket, subprocess, sys, tempfile
spec=importlib.util.spec_from_file_location('q',sys.argv[1]);q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)
with tempfile.TemporaryDirectory() as d:
 root=pathlib.Path(d);home=root/'scratch';home.mkdir();private=root/'.env';private.write_text('SYNTHETIC_NOT_A_SECRET')
 denied=q.install_boundary({'source_root':d},home)
 cases=[lambda:socket.socket(),lambda:subprocess.Popen([sys.executable,'-V']),lambda:private.read_text(),lambda:(root/'outside.txt').write_text('x')]
 for fn in cases:
  try:fn();raise AssertionError('unexpected allow')
  except PermissionError:pass
 (home/'allowed.txt').write_text('synthetic');assert len(denied)==4
 print(json.dumps({'denied':len(denied),'private_body_read':False,'network_sent':False}))
'''
        result=subprocess.run([sys.executable,'-B','-I','-c',script,str(MODULE)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['denied'],4)


if __name__=='__main__':unittest.main(verbosity=2)
