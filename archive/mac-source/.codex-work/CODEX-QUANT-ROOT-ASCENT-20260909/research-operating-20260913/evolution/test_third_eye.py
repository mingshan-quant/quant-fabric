"""Actual staged consumer functions; isolated stores, no economic/model/QQ work."""
import ast
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import types
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from test_evolution import B, Fixtures, evo


def load_third(fixture, version='stage'):
    spec=importlib.util.spec_from_file_location('third_eye_'+version,B/version/'10_scripts/third_eye_breathing_cycle.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.ROOT=fixture.root;module.LEDGER=fixture.root/'14_ledgers';module.now=fixture.now
    return module


def caller_function():
    source=B/'stage/10_scripts/hub_cognitive_observer.py'
    tree=ast.parse(source.read_text());func=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_third_eye_consumer')
    namespace=dict(Path=Path,subprocess=subprocess,uuid=uuid,hashlib=hashlib,datetime=datetime,
                   timezone=timezone,timedelta=timedelta,json=json,os=os,sys=sys)
    exec(compile(ast.Module(body=[func],type_ignores=[]),str(source),'exec'),namespace)
    return namespace['run_third_eye_consumer']


class ConsumerTests(Fixtures):
    def setUp(self):
        super().setUp()
        self.now=datetime.now(timezone.utc)
        self.write_json('14_ledgers/cognitive_compute_router.json',{})
        self.write_json('14_ledgers/strategy_pool_ranking.json',{'rankings':[]})
        self.write_json('14_ledgers/execution_quality_ledger.jsonl',{})
        self.write_json('14_ledgers/self_growth_decision.jsonl',{
            'event':'self_growth_decision','date':'2026-08-01','generated_at':'2026-08-01T00:00:00Z','strategy_promoted':[]})
        self.module=load_third(self)

    def result_report(self, count=1, *, negative=1, zero_trade=0, positive=0):
        self.publish()
        period=self.report['seven_dimensions']['retrospective']['1d']
        period.update(window=self.report['window'],as_of=self.report['as_of'],source_identity=self.report['source_identity'])
        period['source_scope']='ISOLATED_DEVELOPMENT_COHORT'
        period['metrics']={k:{'value':v} for k,v in {
            'development_evaluable':count,'development_positive':positive,'development_negative':negative,
            'development_zero_trade':zero_trade,'development_zero_net':0}.items()}
        self.publish_body()

    def read(self):
        return self.module.cognitive_compute_routing_check()['operating_report_receipt']

    def rows(self):
        return [json.loads(line) for line in (self.root/'14_ledgers/model_usage_log.jsonl').read_text().splitlines()]

    def test_original_stale_drought_reproduced_and_actual_consumer_fixed(self):
        self.result_report();old_hashes=self.ledger_hashes()
        old=load_third(self,'preimage');result=old.cognitive_compute_routing_check()
        self.assertEqual(result['trigger'],'fee_positive_strategy_drought')
        fresh=self.read()
        self.assertEqual(fresh['status'],'DEVELOPMENT_RESULTS_OBSERVED')
        self.assertIsNone(fresh['operating_report']['fee_positive_drought_days'])
        self.assertEqual(old_hashes,self.ledger_hashes())
        self.assertFalse(fresh['model_call_executed']);self.assertFalse(fresh['economic_evidence_created'])

    def test_zero_scoped_results_is_not_healthy_or_global_exhaustion(self):
        self.result_report(0,negative=0);r=self.read()
        self.assertEqual(r['status'],'NO_EVALUABLE_DEVELOPMENT_RESULT_IN_WINDOW')
        self.assertIn('NOT_GLOBAL',r['operating_report']['reason'])
        self.assertNotIn('all rule-based checks passed',self.rows()[-1]['reason'])

    def test_zero_trade_and_negative_are_observations_not_promotion(self):
        self.result_report(2,negative=1,zero_trade=1);r=self.read()
        self.assertEqual(r['operating_report']['metrics']['development_zero_trade'],1)
        self.assertIn('NOT_ECONOMIC_ACCEPTANCE',r['operating_report']['authority'])

    def test_unknown_metric_does_not_turn_into_zero_or_healthy(self):
        self.publish();r=self.read()
        self.assertEqual(r['status'],'SOURCE_OR_COVERAGE_UNKNOWN')
        self.assertEqual(self.rows()[-1]['route'],'none')

    def test_missing_report_failure_recorded_not_silent_success(self):
        r=self.read();self.assertEqual(r['status'],'SOURCE_OR_COVERAGE_UNKNOWN')
        self.assertIn('MISSING_OR_INVALID',r['operating_report']['reason'])
        self.assertEqual(len(self.rows()),1)

    def test_source_read_age_coverage_and_hash_failures_unknown(self):
        self.result_report()
        original=copy.deepcopy(self.report)
        mutations=[lambda r:r['source_watermarks']['canonical'].update(status='UNKNOWN'),
                   lambda r:r['source_watermarks']['canonical'].update(source_observed_at='2026-01-01T00:00:00Z'),
                   lambda r:r['seven_dimensions']['retrospective']['1d'].update(coverage_complete=False),
                   lambda r:r['seven_dimensions']['retrospective']['1d'].update(economic_coverage_complete=False)]
        for mutate in mutations:
            self.report=copy.deepcopy(original);mutate(self.report);self.publish_body()
            self.assertEqual(self.read()['status'],'SOURCE_OR_COVERAGE_UNKNOWN')
        self.report=original;self.publish_body()
        p=self.folder/'revisions/0001.json';p.write_bytes(p.read_bytes()+b' ')
        self.assertEqual(self.read()['status'],'SOURCE_OR_COVERAGE_UNKNOWN')

    def test_illegal_counter_semantics_fail_closed(self):
        self.result_report();period=self.report['seven_dimensions']['retrospective']['1d']
        for value in (True,-1,'1',2):
            period['metrics']['development_evaluable']['value']=value;self.publish_body()
            self.assertEqual(self.read()['status'],'SOURCE_OR_COVERAGE_UNKNOWN')

    def test_period_scope_mismatch_does_not_consume_current_report_as_current_metrics(self):
        self.result_report();p=self.report['seven_dimensions']['retrospective']['1d']
        for key,value in [('source_identity','other'),('as_of','2026-08-01T00:00:00Z'),('window',{})]:
            old=p[key];p[key]=value;self.publish_body()
            self.assertEqual(self.read()['status'],'SOURCE_OR_COVERAGE_UNKNOWN')
            p[key]=old

    def test_pending_old_seal_keeps_unknown_or_pending_without_rewrite(self):
        self.publish(dimensions=False);before=(self.folder/'revisions/0001.json').read_bytes()
        with patch.object(evo,'MIGRATION_EFFECTIVE_AT','2026-09-14T06:00:00+08:00'):
            self.assertEqual(self.read()['status'],'PENDING_NEXT_NATURAL_SEAL')
        self.assertEqual(before,(self.folder/'revisions/0001.json').read_bytes())

    def test_other_high_value_gate_preserved_with_independent_operating_unknown(self):
        self.write_json('14_ledgers/opportunity_density_ledger.jsonl',{'density_score':80})
        r=self.module.cognitive_compute_routing_check()
        self.assertEqual(r['escalation'],'Pro');self.assertEqual(r['action'],'regime_shift_assessment')
        self.assertEqual(r['operating_report_receipt']['status'],'SOURCE_OR_COVERAGE_UNKNOWN')
        self.assertFalse(self.rows()[-1]['model_call_executed'])

    def test_missing_router_does_not_hide_operating_unknown(self):
        (self.root/'14_ledgers/cognitive_compute_router.json').unlink()
        r=self.module.cognitive_compute_routing_check()
        self.assertIn('routing UNKNOWN',r['reason'])
        self.assertEqual(r['operating_report_receipt']['status'],'SOURCE_OR_COVERAGE_UNKNOWN')

    def test_replay_restart_new_revision_failure_and_recovery(self):
        self.result_report();a=self.read();self.module=load_third(self);b=self.read()
        self.assertEqual(a['observation_id'],b['observation_id']);self.assertEqual(len(self.rows()),1)
        self.assertEqual(b['persistence_action'],'unchanged_skip')
        self.result_report(0,negative=0);c=self.read()
        self.assertNotEqual(a['observation_id'],c['observation_id']);self.assertEqual(len(self.rows()),2)
        self.result_report();d=self.read();self.assertEqual(d['status'],'DEVELOPMENT_RESULTS_OBSERVED')
        self.assertEqual(len(self.rows()),3)

    def test_restored_consumer_behavior_keeps_new_receipts_and_historical_rows(self):
        self.result_report();self.read();before=(self.root/'14_ledgers/model_usage_log.jsonl').read_bytes()
        old=load_third(self,'preimage');r=old.cognitive_compute_routing_check()
        self.assertEqual(r['trigger'],'fee_positive_strategy_drought')
        self.assertTrue((self.root/'14_ledgers/model_usage_log.jsonl').read_bytes().startswith(before))

    def install_consumer_fixture(self):
        for p in (B/'stage/10_scripts').glob('*.py'):
            target=self.root/'10_scripts'/p.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        for name in ('operating_report.py','reporting_dimensions.py','reporting_snapshot.py'):
            shutil.copyfile(B.parent/'report'/name,self.root/'10_scripts'/name)
        # Child uses the new report reader. Produce its complete native render,
        # not the preimage renderer used by the old-compatibility fixture tests.
        fixture_counts=self.report['seven_dimensions']['retrospective']['1d']['metrics']
        full=json.loads((B.parent/'report/fresh-local-report.json').read_bytes())
        period=full['seven_dimensions']['retrospective']['1d']
        period.update(coverage_complete=True,economic_coverage_complete=True)
        for key,value in fixture_counts.items():
            period['metrics'][key]['value']=value['value']
            for dim in full['seven_dimensions']['dimensions']:
                if key in dim['metrics']:dim['metrics'][key]['value']=value['value']
        full['seal']={'report_id':full['report_id'],'window':full['window'],
                      'sealed_at':full['generated_at'],'scope':'ISOLATED_SYNTHETIC_COUNTS_NOT_PUBLISHED'}
        spec=importlib.util.spec_from_file_location('consumer_test_report',B.parent/'report/operating_report.py')
        renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
        folder=renderer.directory(self.root,evo.stamp(full['window']['end']))
        self.write_json(str(folder.relative_to(self.root)/'seal.json'),full['seal'])
        pointer={'report_id':full['report_id'],'source_identity':full['source_identity']}
        for kind,raw in [('json',renderer.json_bytes(full)),('md',renderer.render_markdown(full).encode())]:
            p=folder/'revisions'/('0001.'+kind);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
            pointer[kind]={'path':'revisions/0001.'+kind,'sha256':hashlib.sha256(raw).hexdigest()}
        self.write_json(str(folder.relative_to(self.root)/'current.json'),pointer)

    def actual_runner(self, cmd, **kwargs):
        # Execute the real routing function and its persistence in a child process.
        # Exclude unrelated market perception DB writers and economic functions.
        script=Path(cmd[1]);code=(
            'import runpy,sys,json;from pathlib import Path;'
            'sys.path.insert(0,'+repr(str(script.parent))+');import evolution_sentinel as e;'
            'e.MIGRATION_EFFECTIVE_AT="2026-09-13T06:00:00+08:00";'
            'ns=runpy.run_path('+repr(str(script))+',run_name="isolated_actual_consumer");'
            'f=ns["cognitive_compute_routing_check"];f.__globals__.update(ROOT=Path('+repr(str(self.root))+'),LEDGER=Path('+repr(str(self.root/'14_ledgers'))+'));'
            'r=f();print("THIRD_EYE_OPERATING_REPORT "+json.dumps(r["operating_report_receipt"]))')
        return subprocess.run([sys.executable,'-B','-c',code],**kwargs)

    def test_real_child_transport_receiver_persistence_and_receipt_binding(self):
        self.result_report();self.install_consumer_fixture();caller=caller_function()
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            a=caller(self.root,sys.executable,runner=self.actual_runner)
            b=caller(self.root,sys.executable,runner=self.actual_runner)
        self.assertEqual(a['event'],'third_eye_report_consumed')
        self.assertEqual(a['status'],'DEVELOPMENT_RESULTS_OBSERVED')
        self.assertEqual(b['persistence_action'],'unchanged_skip');self.assertEqual(len(self.rows()),1)
        self.assertNotEqual(a['request_id'],b['request_id'])
        self.assertEqual(a['observation_id'],b['observation_id'])

    def test_concurrent_actual_consumers_only_one_new_receipt_row(self):
        from concurrent.futures import ThreadPoolExecutor
        self.result_report();self.install_consumer_fixture()
        def call(i):return self.actual_runner([sys.executable,str(self.root/'10_scripts/third_eye_breathing_cycle.py')],
            capture_output=True,text=True,timeout=30,env={**os.environ,'QF_THIRD_EYE_REQUEST_ID':str(i)})
        with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(call,range(3)))
        self.assertTrue(all(r.returncode==0 for r in results),[r.stderr for r in results])
        self.assertEqual(len(self.rows()),1)

    def test_caller_rejects_zero_exit_without_receipt_nonzero_timeout_and_replay(self):
        self.result_report();self.install_consumer_fixture();caller=caller_function()
        cases=[lambda *a,**kw:types.SimpleNamespace(returncode=0,stdout='THIRD_EYE normal old output',stderr=''),
               lambda *a,**kw:types.SimpleNamespace(returncode=3,stdout='',stderr='failed'),
               lambda *a,**kw:(_ for _ in ()).throw(subprocess.TimeoutExpired('fixture',30))]
        raw=self.actual_runner([sys.executable,str(self.root/'10_scripts/third_eye_breathing_cycle.py')],
            capture_output=True,text=True,timeout=30,env={**os.environ,'QF_THIRD_EYE_REQUEST_ID':'previous-request'})
        cases.extend([lambda *a,**kw:raw,
                      lambda *a,**kw:types.SimpleNamespace(returncode=0,stdout=raw.stdout*2,stderr='')])
        for runner in cases:
            out=io.StringIO()
            with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):r=caller(self.root,sys.executable,runner=runner)
            self.assertEqual(r['status'],'UNKNOWN_CONSUMER_FAILURE');self.assertIn('THIRD_EYE_FAILED',out.getvalue())

    def test_caller_receipt_hash_and_mutation_are_fail_closed(self):
        self.result_report();self.install_consumer_fixture();caller=caller_function()
        def mutated(cmd,**kwargs):
            result=self.actual_runner(cmd,**kwargs)
            p=Path(cmd[1]);p.write_bytes(p.read_bytes()+b'\n')
            return result
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=caller(self.root,sys.executable,runner=mutated)
        self.assertEqual(result['status'],'UNKNOWN_CONSUMER_FAILURE')


if __name__=='__main__':unittest.main(verbosity=2)
