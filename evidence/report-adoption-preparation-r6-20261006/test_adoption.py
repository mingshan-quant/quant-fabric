"""Isolated synthetic projections and temporary-directory generation; no sends/collection."""
import ast
import contextlib
import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R3 = Path(os.environ.get('QF_REPORT_R3', '/workspace/report-live-compat-r3'))
R5 = Path(os.environ.get('QF_REPORT_R5', '/workspace/report-delivery-shape-r5'))
sys.path.insert(0, str(R3))
from replay_support import code, original_report, forbidden

@contextlib.contextmanager
def candidate():
    saved = {name: sys.modules.get(name) for name in ('reporting_front', '_report_adoption_test')}
    with code('r3'):
        try:
            for name, filename in (('reporting_front', 'reporting_front.py'), ('_report_adoption_test', 'operating_report.py')):
                spec = importlib.util.spec_from_file_location(name, HERE/'candidate'/filename)
                module = importlib.util.module_from_spec(spec)
                sys.modules[name] = module
                spec.loader.exec_module(module)
            report = sys.modules['_report_adoption_test']
            report.collect_snapshot = report.native_sender = forbidden
            report._publication_status_line = lambda: 'SYNTHETIC OFFLINE publication UNKNOWN'
            report._result_dispositions = lambda: []
            yield report, sys.modules['reporting_front']
        finally:
            for name, old in saved.items():
                if old is None: sys.modules.pop(name, None)
                else: sys.modules[name] = old

# Callable source bound to this test file. It never consults production.
SNAPSHOT = None
CALLS = 0
def synthetic_collector(*args, **kwargs):
    global CALLS
    CALLS += 1
    return copy.deepcopy(SNAPSHOT)


def snapshot(m):
    r = original_report()
    r['events'] = []
    for field in ('changes', 'corrections', 'metrics', 'owner_evidence', 'owner_operating_summary', 'seal'):
        r.pop(field, None)
    r['source_observed_at'] = '2026-10-03T22:00:13Z'
    r['source_watermarks']['synthetic_fixture'] = {'status': 'UNKNOWN', 'reason': 'EXPLICIT_OFFLINE_OVERLAY'}
    r['source_identity'] = m.digest(r['source_watermarks'])
    r['coverage_complete'] = False
    return r


class Adoption(unittest.TestCase):
    def test_five_json_items_match_short_render_and_preserve_input(self):
        with candidate() as (m, front):
            r = original_report(); original = copy.deepcopy(r)
            view = front.first_screen(r, m.owner_operating_summary(r))
            lines = front.render_first_screen(view)
            self.assertEqual([i['id'] for i in view['items']], ['G1','G2','O1','BLOCKERS','COST_RESOURCE_OWNER'])
            self.assertEqual(lines[3:], ['- '+i['display'] for i in view['items']])
            self.assertLess(len('\n'.join(lines)), 1400)
            self.assertEqual(r, original)
            self.assertLessEqual(len(view['items'][3]['items']), 3)

    def test_collection_clock_and_canonical_fact_clock_are_distinct(self):
        with candidate() as (m, front):
            r = original_report()
            r['generation_provenance'] = {'collection_returned_at':'2026-10-03T22:00:13Z', 'code_sources':{'generator':{'sha256':'SYNTHETIC'}}}
            r['source_watermarks']['canonical']['watermark'] = {'created_at':'2026-10-03T20:49:41Z'}
            r['source_watermarks']['acceptance_registry']['last_recorded_at'] = '2026-10-03T08:30:24Z'
            view = front.first_screen(r,m.owner_operating_summary(r))
            self.assertEqual(view['collection']['canonical_last_recorded_at'],'2026-10-03T20:49:41Z')
            note = front.render_first_screen(view)[2]
            self.assertIn('22:00:13',note)
            self.assertIn('20:49:41',note)
            self.assertIn('08:30:24',note)

    def test_unknown_is_not_zero_and_scope_is_not_all_mission(self):
        with candidate() as (m, front):
            r = original_report(); r['metrics']['economic_runs']['value'] = None
            r['metrics']['economic_runs']['observed_count'] = 0
            view = front.first_screen(r, m.owner_operating_summary(r))
            self.assertIn('执行 UNKNOWN', view['items'][0]['display'])
            self.assertEqual(view['items'][0]['scope'], 'BOUND_DECLARED_DEVELOPMENT_NOT_ALL_MISSION')
            self.assertIsNone(view['items'][4]['actual_paid_cny'])
            self.assertEqual(view['items'][4]['owner_required_decision'], 'UNKNOWN')

    def test_estimate_and_bytes_keep_raw_values(self):
        with candidate() as (m, front):
            r = original_report(); ext = r.setdefault('seven_dimensions', {})
            ext['cost_observation'] = {'projection': {'window_days': 7, 'estimated_cost_cny_derived': 18.65568344}}
            ext['capacity_observation'] = {'latest': {'available_bytes': 2*1024**3, 'recovery_floor_bytes': 1024**3}}
            item = front.first_screen(r, m.owner_operating_summary(r))['items'][4]
            self.assertEqual(item['available_bytes'], 2147483648)
            self.assertIn('2.00 GiB（2147483648B）', item['display'])
            self.assertIn('7日估计 18.65568344 CNY（非本窗/实付）', item['display'])
            self.assertEqual(front.human_bytes(True), 'UNKNOWN')

    def test_planned_consumer_or_wrong_receipt_is_not_handoff(self):
        with candidate() as (m, front):
            r = original_report(); s = m.owner_operating_summary(r)
            s['first_observed_barrier'].update(task_id='SYNTHETIC-T', next_consumer='SYNTHETIC-Hermes')
            for task in [dict(task_id='OTHER',status='running',status_at=r['as_of'],target_node='node'),
                         dict(task_id='SYNTHETIC-T',status='ACK',status_at=r['as_of'],target_node='node'),
                         dict(task_id='SYNTHETIC-T',status='running',status_at=None,target_node='node'),
                         dict(task_id='SYNTHETIC-T',status='running',status_at='2999-01-01T00:00:00Z',target_node='node')]:
                r['current_state']['active_tasks'] = [task]
                self.assertIsNone(front.first_screen(r,s)['items'][2]['observed_handoff'])
            r['current_state']['active_tasks'] = [dict(task_id='SYNTHETIC-T',status='claimed',status_at=r['as_of'],target_node='node')]
            r['current_state']['observed_at'] = r['as_of']
            self.assertEqual(front.first_screen(r,s)['items'][2]['observed_handoff']['status'], 'claimed')

    def test_watermark_code_and_clock_fail_closed(self):
        with candidate() as (m, front):
            r = snapshot(m); pins = {'generator': {'sha256':'synthetic'}, 'collector': {'sha256':'synthetic'}}
            good = front.generation_binding(r,pins,pins,completed_at=r['source_observed_at'],clock='EXPLICIT_OFFLINE_CLOCK')
            self.assertIsNone(good['source_reads']['synthetic_fixture']['successful_read_completed_at'])
            for field in ('last_recorded_at','source_observed_at'):
                self.assertEqual(good['source_reads']['canonical']['original_watermark'].get(field), r['source_watermarks']['canonical'].get(field))
            with self.assertRaisesRegex(ValueError,'CODE_DRIFT'): front.generation_binding(r,pins,{},completed_at=r['source_observed_at'],clock='EXPLICIT_OFFLINE_CLOCK')
            r['source_identity'] = '0'*64
            with self.assertRaisesRegex(ValueError,'WATERMARK_IDENTITY'): front.generation_binding(r,pins,pins,completed_at=r['source_observed_at'],clock='EXPLICIT_OFFLINE_CLOCK')
            r = snapshot(m)
            with self.assertRaisesRegex(ValueError,'BEFORE_OBSERVATION'): front.generation_binding(r,pins,pins,completed_at='2026-10-03T22:00:00Z',clock='EXPLICIT_OFFLINE_CLOCK')

    def test_real_generate_abi_synthetic_seal_revision_and_no_repeat_collection(self):
        global SNAPSHOT, CALLS
        with candidate() as (m, front), tempfile.TemporaryDirectory() as directory:
            SNAPSHOT = snapshot(m); CALLS = 0
            first = m.generate(directory,end=SNAPSHOT['window']['end'],now=SNAPSHOT['source_observed_at'],collector=synthetic_collector,publish_compat=False)
            folder = m.directory(directory,m.stamp(SNAPSHOT['window']['end']))
            frozen = {p.name:p.read_bytes() for p in (folder/'revisions').iterdir()}
            seal = (folder/'seal.json').read_bytes()
            self.assertEqual(first['owner_first_screen'],front.first_screen(first,m.owner_operating_summary(first)))
            self.assertEqual(first['generation_provenance']['code_sources']['generator']['sha256'],m.hashlib.sha256((HERE/'candidate/operating_report.py').read_bytes()).hexdigest())
            self.assertEqual(first['generation_provenance']['clock'],'EXPLICIT_OFFLINE_CLOCK')
            self.assertIsNotNone(m.read_ready(folder,m.stamp(SNAPSHOT['window']['end'])))
            m.generate(directory,end=SNAPSHOT['window']['end'],now=SNAPSHOT['source_observed_at'],collector=forbidden,publish_compat=False)
            self.assertEqual(CALLS,1)
            SNAPSHOT['source_observed_at'] = '2026-10-03T22:01:00Z'
            second = m.generate(directory,end=SNAPSHOT['window']['end'],now=SNAPSHOT['source_observed_at'],collector=synthetic_collector,revise=True,publish_compat=False)
            self.assertEqual(second['revision'],2)
            self.assertEqual((folder/'seal.json').read_bytes(),seal)
            for name,raw in frozen.items(): self.assertEqual((folder/'revisions'/name).read_bytes(),raw)
            self.assertFalse((folder/'delivery.json').exists())

    def test_generation_code_drift_rejected_before_revision_or_pointer(self):
        global SNAPSHOT
        with candidate() as (m, front), tempfile.TemporaryDirectory() as directory:
            SNAPSHOT = snapshot(m)
            pins = {'generator': {'sha256': 'synthetic-before'}, 'collector': {'sha256': 'synthetic'}}
            drift = copy.deepcopy(pins); drift['generator']['sha256'] = 'synthetic-after'
            with patch.object(front, 'source_files', side_effect=[pins, drift]):
                with self.assertRaisesRegex(ValueError, 'CODE_DRIFT'):
                    m.generate(directory, end=SNAPSHOT['window']['end'], now=SNAPSHOT['source_observed_at'], collector=synthetic_collector, publish_compat=False)
            folder = m.directory(directory, m.stamp(SNAPSHOT['window']['end']))
            self.assertFalse((folder/'current.json').exists())
            self.assertFalse((folder/'revisions').exists())

    def test_old_original_sealed_pair_remains_ready_without_rewrite(self):
        import shutil
        from replay_support import INPUTS
        with candidate() as (m, front), tempfile.TemporaryDirectory() as directory:
            r = original_report(); folder = m.directory(directory, m.stamp(r['window']['end']))
            shutil.copytree(INPUTS/'report-originals', folder)
            before = {str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
            # The old capture omits delivery_message.md; a changed-renderer history
            # cannot be reopened without that existing guard's physical body witness.
            self.assertIsNone(m.read_ready(folder, m.stamp(r['window']['end'])))
            with self.assertRaisesRegex(ValueError, 'EXISTING_REPORT_IDENTITY_NOT_READY'):
                m.generate(directory, end=r['window']['end'], now=r['as_of'], collector=forbidden, publish_compat=False)
            after = {str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
            self.assertEqual({name:after[name] for name in before},before)
            self.assertEqual(set(after)-set(before), {'generation.lock'})
            self.assertEqual(after['generation.lock'], b'')
            # Explicit isolated fixture derivation from the same original sealed MD;
            # no claim that this test constructed a production delivery message.
            (folder/'delivery_message.md').write_bytes((folder/'revisions/0001.md').read_bytes())
            with_message = {str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
            self.assertIsNotNone(m.read_ready(folder, m.stamp(r['window']['end'])))
            self.assertEqual(with_message,{str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()})

    def test_same_json_summary_tamper_fails(self):
        with candidate() as (m, front):
            r = original_report(); r['owner_first_screen'] = front.first_screen(r,m.owner_operating_summary(r))
            r['owner_first_screen']['items'][0]['display'] = 'SYNTHETIC forged profit'
            with self.assertRaisesRegex(ValueError,'JSON_DRIFT'): m._owner_first_screen(r)

    def test_occupied_control_functions_unchanged(self):
        base = R5/'candidate/operating_report.py'
        functions=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        old,new = functions(base),functions(HERE/'candidate/operating_report.py')
        changed = {key for key in old if key in new and old[key]!=new[key]}
        self.assertEqual(changed, {'_owner_first_screen','generate'})
        self.assertEqual(old['_owner_first_screen'],new['_owner_first_screen_details'].replace("name='_owner_first_screen_details'", "name='_owner_first_screen'", 1))
        for name in ('seal','_main_delivery_bound','_correction_delivery_bound','closed_fact_identity','deliver','native_sender','run_delivery','main'):
            self.assertEqual(old[name],new[name])

if __name__ == '__main__': unittest.main()
