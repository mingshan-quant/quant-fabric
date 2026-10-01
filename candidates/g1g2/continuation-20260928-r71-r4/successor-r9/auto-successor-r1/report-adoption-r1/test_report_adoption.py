"""Isolated copied-source rendering and adoption checks; no live consumers execute."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PRE = HERE / 'preimage'
SNAPSHOT = json.loads((HERE / 'SNAPSHOT.json').read_bytes())
OBS = json.loads((HERE / 'OBSERVATIONS.json').read_bytes())
CONSUMERS = json.loads((HERE / 'CONSUMER_OBSERVATIONS.json').read_bytes())
MATERIAL = json.loads((HERE / 'MATERIAL_RUNTIME_OBSERVATIONS.json').read_bytes())
RAW_CAPTURE = json.loads((HERE / 'RAW_TEXT_CAPTURE.json').read_bytes())
BASE = '04_reports/operating_daily/qf-daily-20260929-bj0600'
SKILL = '09_configs/hermes/skills/devops/quant-fabric/SKILL.md'
USER = '09_configs/hermes/memories/USER.md'


def checked(rel, pin):
    path = PRE / rel
    data = path.read_bytes()
    if rel in RAW_CAPTURE:
        original = RAW_CAPTURE[rel]['text'].encode()
        if data != original + b'\n':
            raise ValueError('review_copy_normalization')
        data = original
    if path.resolve() != path or hashlib.sha256(data).hexdigest() != pin:
        raise ValueError('copied_source_pin:' + rel)
    return data


def load(name):
    rel = '10_scripts/' + name + '.py'
    path = PRE / rel
    source = checked(rel, SNAPSHOT['files'][rel]['sha256'])
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(source, str(path), 'exec'), module.__dict__)
    return module


S = load('reporting_snapshot')
D = load('reporting_dimensions')
R = load('operating_report')
C = load('capacity_guard')


class ReportAdoptionTests(unittest.TestCase):
    def setUp(self):
        self.pointer = json.loads((PRE / BASE / 'current.json').read_bytes())
        self.report = json.loads(checked(BASE + '/' + self.pointer['json']['path'],
                                        self.pointer['json']['sha256']))
        self.golden = checked(BASE + '/' + self.pointer['md']['path'],
                              self.pointer['md']['sha256']).decode()
        self.publication = next(line for line in self.golden.splitlines()
                                if line.startswith('- Google '))
        self.enterContext(patch.object(R, '_publication_status_line', return_value=self.publication))
        self.enterContext(patch.object(R, '_result_dispositions', return_value={}))
        self.enterContext(patch.object(R.subprocess, 'run', side_effect=AssertionError('NO_COMMAND')))
        self.enterContext(patch.object(R, 'collect_snapshot', side_effect=AssertionError('NO_LEDGER')))
        self.enterContext(patch.object(R, 'atomic_write', side_effect=AssertionError('NO_WRITE')))

    def test_all_preserved_source_and_report_pins(self):
        for dataset in (SNAPSHOT, CONSUMERS, MATERIAL):
            for rel, value in dataset['files'].items():
                if value.get('missing'):
                    continue
                self.assertEqual(len(checked(rel, value['sha256'])), value['bytes'])
        for rel in (USER,):
            checked(rel, OBS['files'][rel]['sha256'])

    def test_changed_copy_fails_pin_not_fallback(self):
        with self.assertRaisesRegex(ValueError, 'copied_source_pin'):
            checked('10_scripts/operating_report.py', '0' * 64)

    def test_actual_sealed_report_replays_exactly_with_pinned_current_context_double(self):
        self.assertEqual(R.render_markdown(self.report), self.golden)

    def test_render_is_deterministic_and_readonly_no_source_refresh(self):
        before = copy.deepcopy(self.report)
        with patch.object(Path, 'open', side_effect=AssertionError('NO_FILE_IO')), \
             patch.object(Path, 'read_bytes', side_effect=AssertionError('NO_FILE_IO')):
            first = R.render_markdown(self.report)
            self.assertEqual(first, R.render_markdown(copy.deepcopy(self.report)))
        self.assertEqual(self.report, before)

    def test_seven_dimensions_0600_window_unknown_economic_boundaries(self):
        rendered = R.render_markdown(self.report)
        self.assertEqual(len(self.report['seven_dimensions']['dimensions']), 7)
        for name in D.NAMES:
            self.assertIn(name, rendered)
        self.assertIn('[09-28 06:00, 09-29 06:00)', rendered)
        self.assertIn('真实账户下单／已实现净收益：UNKNOWN', rendered)
        self.assertIn('独立OOS', rendered)
        self.assertIn('不自动晋级', rendered)
        self.assertEqual(self.report['formal_acceptance'], 'UNKNOWN')

    def test_unknown_is_not_zero_and_does_not_become_new_authority(self):
        report = copy.deepcopy(self.report)
        report['metrics']['economic_runs']['value'] = None
        report['coverage_complete'] = False
        rendered = R.render_markdown(report)
        self.assertIn('开发经济执行 UNKNOWN', rendered)
        self.assertIn('日报不新增预算/授权', rendered)
        self.assertIn('不据此推断其他范围或全局无机会', rendered)
        self.assertIn('封口', rendered)

    def test_reviewed_summary_limit_and_full_same_source_entry(self):
        rendered = R.render_markdown(self.report)
        self.assertLessEqual(len(rendered), 3900)
        self.assertIn(BASE + '/current.json', rendered)
        self.assertEqual(self.report['source_identity'], self.pointer['source_identity'])
        self.assertNotIn('SOP-2.11', rendered)
        self.assertNotIn('75%硬线', rendered)

    def test_schedule_and_delivery_script_unchanged(self):
        self.assertEqual(OBS['morning_job']['job']['schedule']['expr'], '5 6 * * *')
        self.assertIs(OBS['morning_job']['job']['no_agent'], True)
        self.assertIs(OBS['morning_job']['job']['enabled'], True)
        self.assertEqual(len(OBS['producer_cron']), 1)
        self.assertTrue(OBS['producer_cron'][0].startswith('0 6 * * * '))
        self.assertIn('operating_report.py deliver',
                      (PRE / '09_configs/hermes/scripts/daily_report_deliver_existing.sh').read_text())
        self.assertFalse((HERE / 'candidate/10_scripts').exists())

    def test_each_guidance_candidate_changes_only_one_exact_paragraph(self):
        changes = json.loads((HERE / 'DOCUMENT_DELTA.json').read_bytes())
        self.assertEqual(set(changes), {SKILL, USER})
        for rel, change in changes.items():
            before = (PRE / rel).read_text()
            after = (HERE / 'candidate' / rel).read_text()
            self.assertEqual(before.count(change['old']), 1)
            self.assertEqual(after, before.replace(change['old'], change['replacement'], 1))
            self.assertNotIn(change['old'], after)
            self.assertIn('feature_scope', change['replacement'])
            self.assertIn('mode=off', change['replacement'])

    def test_approval_guidance_matches_snapshot_without_claiming_session_consent(self):
        approvals = OBS['approval_config']['approvals']
        self.assertEqual((approvals['mode'], approvals['timeout']), ('smart', 120))
        self.assertEqual((approvals['cron_mode'], approvals['single_query_mode']), ('deny', 'approve'))
        skill = (HERE / 'candidate' / SKILL).read_text()
        self.assertIn('mode=smart', skill)
        self.assertIn('timeout=120', skill)
        self.assertIn('current session adoption', skill)
        self.assertIn('not a blanket terminal approval or new research allocation', skill)

    def test_sop215_source_and_original_signed09_sop_reference_not_rewritten(self):
        rel = '09_configs/hermes/skills/devops/quant-fabric/intake/SOP-2.15.md'
        checked(rel, '0182892f5f7d9c8591ef8716a6d0cc0565c863fdb118dae54f44d64ff82d2246')
        receipt = json.loads((PRE / rel.replace('.md', '.adoption_receipt.json')).read_bytes())
        self.assertEqual(receipt['fetch']['sha256'], hashlib.sha256((PRE / rel).read_bytes()).hexdigest())
        self.assertIn('intake/SOP-2.15.md', (HERE / 'candidate' / SKILL).read_text())
        policy = json.loads((PRE / CONSUMERS['observations']['current09']['pointer']['path']).read_bytes())
        self.assertTrue(policy['sop_source']['path'].endswith('SOP-2.14.8.md'))
        self.assertFalse((HERE / 'candidate/11_packages').exists())

    def test_existing_material_feature_scope_is_specific_not_unlimited_approval(self):
        pointer = CONSUMERS['observations']['current09']['pointer']
        material = json.loads(checked(pointer['initial_material']['path'], pointer['initial_material']['sha256']))
        ref = material['projection_reference']
        projection = json.loads(checked(ref['path'], ref['sha256']))
        scope = projection['feature_scope']
        self.assertEqual(scope['informative'], ['mark_close'])
        self.assertEqual(scope['sidecars'], [])
        self.assertIn('funding_retained_cost_events_only', scope['native_mark_and_funding'])
        self.assertEqual(projection['sample_class'], 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS')
        self.assertIs(projection['feature_materials'][0]['not_new_independent_source'], True)

    @staticmethod
    def sample(percent):
        total = 100 * C.GIB
        used = int(total * percent / 100)
        return dict(at=1790717642.0, device=1, total_bytes=total,
                    used_bytes=used, available_bytes=total-used,
                    inodes=2000000, free_inodes=1800000, recovery_floor_bytes=4*C.GIB)

    def test_75_is_not_hardline_and_85_warns_unbounded_only(self):
        self.assertIs(C.evaluate(self.sample(75))['admission_allowed'], True)
        warn = C.evaluate(self.sample(85))
        self.assertEqual(warn['pressure'], 'WARN')
        self.assertIn('unbounded_growth_at_pressure', warn['blockers'])
        bounded = C.evaluate(self.sample(85), requested_bytes=2*C.GIB, requested_inodes=20)
        self.assertIs(bounded['admission_allowed'], True)

    def test_90_blocks_new_large_work_but_preserves_small_work_with_reserves(self):
        large = C.evaluate(self.sample(90), requested_bytes=2*C.GIB, requested_inodes=20)
        self.assertEqual(large['pressure'], 'CRITICAL')
        self.assertIn('new_large_work_at_critical', large['blockers'])
        small = C.evaluate(self.sample(90), requested_bytes=1024, requested_inodes=1)
        self.assertIs(small['admission_allowed'], True)
        self.assertIs(small['automatic_deletion_authorized'], False)
        self.assertIs(small['existing_state_and_returns_preserved'], True)

    def test_absolute_and_inode_reserves_fail_closed_without_deletion(self):
        row = self.sample(97)
        small = C.evaluate(row, requested_bytes=1024, requested_inodes=1)
        self.assertIn('recovery_byte_reserve', small['blockers'])
        row = self.sample(50)
        row['free_inodes'] = 100000
        result = C.evaluate(row, requested_bytes=1024, requested_inodes=1)
        self.assertIn('inode_reserve', result['blockers'])
        self.assertIs(result['existing_state_and_returns_preserved'], True)

    def test_unknown_counters_and_invalid_budget_fail_closed(self):
        self.assertIs(C.evaluate({})['admission_allowed'], False)
        with self.assertRaisesRegex(ValueError, 'capacity_budget'):
            C.evaluate(self.sample(50), requested_bytes=True)

    def test_capacity_consumers_are_source_bound_callsites_not_new_execution_proof(self):
        evidence = CONSUMERS['observations']
        for name in ('safe_task_ingestion.py', 'observer_candidate_bridge.py',
                     'self_operating_daemon.py', 'research_supply_starvation_detector.py'):
            self.assertEqual(len(evidence[name]['sha256']), 64)
            self.assertTrue(evidence[name]['lines'])
        safe = '\n'.join(row['text'] for row in evidence['safe_task_ingestion.py']['lines'])
        self.assertIn('current_policy(ROOT, **(capacity_budget or {}))', safe)
        self.assertIn("capacity['admission_allowed']", safe)
        self.assertIn('accepted_records.clear()', safe)


if __name__ == '__main__':
    unittest.main(verbosity=2)
