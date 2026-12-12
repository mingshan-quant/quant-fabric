"""Synthetic originals, real file reads, no backtest, reservation or grant."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if ROOT.name == 'tests':
    ROOT = ROOT.parent
with patch.object(sys, 'path', [str(ROOT), str(ROOT / 'core/producer'), str(ROOT / 'producer'), *sys.path]):
    import loop
    from tools import forward_research_handoff as reader


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.directory = self.root / 'items/1'
        self.directory.mkdir(parents=True)
        self.job = j = dict(item='1', attempt_id='a'*64, candidate_hash='c'*64,
            stage='FINE_ANALYSIS', analysis_plan_schema='qf.fine-analysis-plan.v4-research',
            analysis_terminal_id='0'*64, analysis_request_id='8'*64, analysis_selection_sha256='e'*64, analysis_plan_id='b'*64,
            analysis_input_version='d'*64, strategy_sha256=digest(b'finite'), analysis_experiment_id='exp',
            status='FINE_ANALYSIS_RESULT_READY', reason='FINE_ANALYSIS_NOT_GRANTED')
        self.jobs = [j]
        self.look = self.stage('lookahead')
        self.look.update(analysis_artifacts=[dict(sha256=self.write('lookahead.csv', b'csv'))],
                         analysis_status='PASS')
        bounded = dict(status='PASS', qualification='NOT_GRANTED', decision_count=1,
                       scope='ORIGINAL_DECISIONS_FULL_POOL_DECLARED_AND_STRATEGY')
        self.result = dict(schema='qf.fine-analysis-result.v1', item='1', candidate_hash=j['candidate_hash'],
            attempt_id=j['attempt_id'], analysis_plan_id=j['analysis_plan_id'], analysis_request_id=j['analysis_request_id'],
            qualification='NOT_GRANTED', execution_status='COMPLETE', diagnostic_scope='GENERIC_ADAPTED_FULL_POOL',
            source_code={'manifest_sha256':'f'*64}, bounded_recursive=bounded,
            decision_coverage=dict(coverage=bounded, stages=[self.stage('generic_recursive_1000')]),
            reports=dict(lookahead=self.look, recursive=self.stage('recursive')))
        self.pin()
        target = dict(executable_open_ms=1000, packet_sha256='9'*64)
        target['identity_sha256'] = digest(json.dumps(target, sort_keys=True, separators=(',', ':')).encode())
        fields = dict(finite_plan_id=j['analysis_plan_id'], finite_request_id=j['analysis_request_id'],
                      finite_source_sha256=j['strategy_sha256'], finite_last_execution_ms=1000,
                      packet_sha256=target['packet_sha256'], strategy_class='Forward',
                      strategy_sha256=digest(b'forward'), terminal_target_sha256=target['identity_sha256'])
        req = dict(schema='qf.fine-analysis-forward-request-research.v1', **fields)
        identity = dict(schema='qf.fine-analysis-plan.v5-forward-research', **fields, fee_multiplier=2,
                        source_manifest_sha256='f'*64, input_version=j['analysis_input_version'],
                        request_id=reader.bridge.F.digest(req))
        self.plan = dict(request=req, identity=identity, plan_id=reader.bridge.F.digest(identity),
                         terminal_target=target, finite_strategy_source='finite', strategy_source='forward',
                         state='ISOLATED_UNREGISTERED', qualification='NOT_GRANTED', writer='NOT_CONNECTED')

    def write(self, name, raw):
        (self.directory/name).write_bytes(raw)
        return digest(raw)

    def pin(self):
        self.job['result_sha256'] = self.write('result.json', json.dumps(self.result).encode())

    def stage(self, tag):
        streams = {s+'_sha256':self.write(tag+'.'+s+'.txt', s.encode()) for s in ('stdout','stderr')}
        j = self.job
        bind = dict(fine_analysis_execution=True, stage_tag=tag, attempt_id=j['attempt_id'], candidate_hash=j['candidate_hash'],
                    strategy_sha256=j['strategy_sha256'], input_version=j['analysis_input_version'])
        core = dict(tag=tag, exit_code=0, timed_out=False, resource_stop=None, attempt_id=j['attempt_id'], **streams)
        invocation = dict(input_binding=bind)
        core['invocation_binding'] = digest(json.dumps(invocation, sort_keys=True, separators=(',', ':')).encode())
        receipt = dict(status='EXITED', result=core, invocation=invocation, binding=core['invocation_binding'])
        pin = self.write(tag+'.execution.json', json.dumps(receipt).encode())
        return dict(tag=tag, core_receipt_sha256=pin, core_result=core, analysis_status='UNKNOWN', **streams)

    def read(self, *, during=None, selection='e'*64):
        def prepare(root, experiment, version, *, runner, minimum_trades):
            self.assertEqual((root, experiment, version, minimum_trades), (self.root, 'exp', 'd'*64, 30))
            if during:
                during()
            return self.plan
        with patch.object(reader, '_jobs', return_value=self.jobs), patch.object(loop, '_local_job_binding') as check, \
             patch.object(reader.bridge, 'published_request', return_value={}), \
             patch.object(reader.bridge, 'require_request_selection', return_value=selection), \
             patch.object(reader.plans, 'prepare_forward', side_effect=prepare):
            out = reader.preview(self.root, '1', result_sha256=self.job['result_sha256'], runner=object())
            check.assert_called_once_with(self.root, self.job)
            return out

    def test_repeated_read_preserves_originals_and_never_grants(self):
        before = deepcopy(self.jobs)
        first = self.read()
        self.assertEqual(first, self.read())
        self.assertEqual(self.jobs, before)
        self.assertEqual(first['request_id'], self.plan['identity']['request_id'])
        self.assertEqual(first['qualification'], 'NOT_GRANTED')
        self.assertEqual(first['writer'], 'NOT_CONNECTED')
        self.assertNotIn('selection_sha256', first)

    def test_wrong_source_terminal_or_selection(self):
        original = deepcopy(self.plan)
        for key in ('finite_strategy_source', 'strategy_source', 'terminal_target', 'old_selection'):
            self.plan = deepcopy(original)
            if key == 'terminal_target':
                self.plan[key]['executable_open_ms'] += 1
            elif key == 'old_selection':
                self.plan['identity']['request_id'] = self.job['analysis_selection_sha256']
                self.plan['plan_id'] = reader.bridge.F.digest(self.plan['identity'])
            else:
                self.plan[key] += ' '
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'forward_identity'):
                self.read()

    def test_finite_result_cannot_be_forward_or_cross_attempt(self):
        for name in ('diagnostic_scope', 'attempt_id', 'analysis_request_id'):
            with patch.dict(self.result, {name:'FORWARD_ADAPTED_FULL_POOL'}):
                self.pin()
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'handoff_result'):
                    self.read()

    def test_failed_and_duplicate_jobs_are_not_replayed(self):
        with patch.dict(self.job, status='FINE_ANALYSIS_FAILED'):
            with self.assertRaisesRegex(ValueError, 'finite_job'):
                self.read()
        row = dict(item='2', analysis_request_id=self.plan['identity']['request_id'])
        with self.assertRaisesRegex(ValueError, 'already_seen'):
            self.read(during=lambda: self.jobs.append(row))

    def test_stage_drift_during_planning_fails_closed(self):
        with self.assertRaisesRegex(ValueError, 'changed_original'):
            self.read(during=lambda: self.write('recursive.stderr.txt', b'different'))

    def test_missing_stage_cannot_reuse_coverage(self):
        self.result['decision_coverage']['stages'].clear()
        self.pin()
        with self.assertRaisesRegex(ValueError, 'coverage'):
            self.read()

    def test_changed_selection_or_invocation_refused(self):
        with self.assertRaisesRegex(ValueError, 'handoff_selection'):
            self.read(selection='b'*64)
        path = self.directory / 'lookahead.execution.json'
        receipt = json.loads(path.read_bytes())
        receipt['invocation']['input_binding']['attempt_id'] = '2'*64
        self.look['core_receipt_sha256'] = self.write(path.name, json.dumps(receipt).encode())
        self.pin()
        with self.assertRaisesRegex(ValueError, 'handoff_stage'):
            self.read()

    def test_symlinked_original_refused(self):
        path = self.directory / 'recursive.stderr.txt'
        path.rename(self.root / 'copy')
        path.symlink_to(self.root / 'copy')
        with self.assertRaisesRegex(ValueError, 'handoff_path'):
            self.read()
