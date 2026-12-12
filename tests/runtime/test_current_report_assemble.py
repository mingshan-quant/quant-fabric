"""Current deployed reader update, current rollback and protected config reads."""
from pathlib import Path
import ast
import copy
import importlib.util
import json
import os
import re
import sqlite3
import stat
import hashlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from subprocess import TimeoutExpired
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from executor.reporting_intake_v1 import _ri_dump, _ri_json, _ri_readonly, _ri_time
spec = importlib.util.spec_from_file_location('current_report_build', ROOT/'tools/r55_current_report_assemble.py')
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
M = json.loads(B.MANIFEST.read_bytes())
ADDON = B.ADDON.read_bytes()
SYNTHETIC = b"""import hashlib
CURRENT_CAPACITY_SHA = 'previous'
def _current_capacity(root):
    return _current_document(root/'capacity.json',4096,CURRENT_CAPACITY_SHA)
def preserved_history():
    return 'DO_NOT_REWRITE'
"""


def fixture(*, snapshot=SYNTHETIC, update=None, addon=ADDON):
    captured={n:b"def untouched(): return 'SYNTHETIC'\n" for n in M['external_five']}
    captured['reporting_snapshot.py']=snapshot
    previous={n:{'size_bytes':len(raw),'sha256':B.pin(raw)['sha256']} for n,raw in captured.items()}
    spec={'old':copy.deepcopy(previous),'new':copy.deepcopy(previous)}
    sid=B.pin(B.encoded(spec))['sha256']
    shim=('_SPEC_ID = '+repr(sid)+'\n_SPEC = '+repr(spec)+"\ndef keep_entry(): return 'same'\n").encode()
    if update == 'development_registry_paths_v1':
        reader = (ROOT/'runtime/hub/reporting_snapshot.py').read_bytes()
        snap = B.compose_development_registry_reader(snapshot, reader)
    elif update == 'owner_scale_v1':
        snap=B.compose_owner_scale(snapshot,addon)
    elif update == 'owner_money_sql_budget_v1':
        snap=B.compose_owner_money_sql_budget(snapshot,addon)
    elif update == 'retirement_reader_v2':
        snap=B.compose_retirement_reader(snapshot,B.RETIREMENT_READER.read_bytes(),replace_existing=True)
    elif update == 'account_sample_comparison_v1':
        snap=B.compose_account_readout(snapshot,B.ACCOUNT_READOUT.read_bytes(),
                                       B.ACCOUNT_SOURCE.read_bytes(),replace_existing=True)
    elif update == 'wallet_overview_v1':
        snap=B.compose_wallet_overview(snapshot, B.WALLET_OVERVIEW.read_bytes(),
                                      {name:(ROOT/name).read_bytes() for name in B.WALLET_SOURCES})
    else:
        snap=B.compose_snapshot(snapshot,addon)
    new=copy.deepcopy(spec);new['old']=copy.deepcopy(spec['new'])
    new['new']['reporting_snapshot.py']={'size_bytes':len(snap),'sha256':B.pin(snap)['sha256']}
    specraw=B.encoded(new);newid=B.pin(specraw)['sha256']
    entry=('_SPEC_ID = '+repr(newid)+'\n_SPEC = '+repr(new)+"\ndef keep_entry(): return 'same'\n").encode()
    active=B.encoded({'generation':'new','schema':'quant-fabric/report-closure-pointer/1','spec_id':newid})
    manifest={'external_five':{n:B.pin(raw) for n,raw in captured.items()},'external_entry_shim':B.pin(shim),'external_spec_id':sid,'git_inputs':{'addon':{'pin':B.pin(addon)}},'outputs':{k:B.pin(v) for k,v in [('snapshot',snap),('spec',specraw),('entry',entry),('active',active)]}}
    if update is not None:manifest['source_update']=update
    if update == 'development_registry_paths_v1':
        manifest['git_inputs']['development_registry_reader']={
            'path':'runtime/hub/reporting_snapshot.py','pin':B.pin(reader)}
    if update == 'account_sample_comparison_v1':
        for name,path in (('account_projection',B.ACCOUNT_READOUT),('account_source',B.ACCOUNT_SOURCE)):
            manifest['git_inputs'][name]={'path':path.relative_to(ROOT).as_posix(),'pin':B.pin(path.read_bytes())}
        manifest['outputs']['operating_report']=B.pin(captured['operating_report.py'])
    if update == 'retirement_reader_v2':
        manifest['git_inputs']['retirement_reader']={
            'path':B.RETIREMENT_READER.relative_to(ROOT).as_posix(),'pin':B.pin(B.RETIREMENT_READER.read_bytes())}
    if update == 'wallet_overview_v1':
        manifest['git_inputs']['wallet_projection']={
            'path': B.WALLET_OVERVIEW.relative_to(ROOT).as_posix(), 'pin':B.pin(B.WALLET_OVERVIEW.read_bytes())}
        manifest['git_inputs']['wallet_sources']={name:B.pin((ROOT/name).read_bytes()) for name in B.WALLET_SOURCES}
    return captured,shim,manifest


class CurrentReportBuild(unittest.TestCase):
    def test_development_registry_uses_published_active_program_only_in_held_scope(self):
        from runtime.hub import reporting_snapshot as source
        reader = (ROOT/'runtime/hub/reporting_snapshot.py').read_bytes()
        before = (b'def preserved_report_side(): return "same"\n'
                  b'def read_development_bindings(root): raise AssertionError("old reader")\n')
        captured, shim, manifest = fixture(snapshot=before, update='development_registry_paths_v1')
        built = B.build(captured, ADDON, shim, manifest, development_registry_reader=reader)
        for name, raw in captured.items():
            self.assertEqual(built['generations/old/'+name], raw)
            if name != 'reporting_snapshot.py':
                self.assertEqual(built['generations/new/'+name], raw)
        self.assertRaisesRegex(ValueError, 'DEVELOPMENT_REGISTRY_READER_PIN', B.build,
                               captured, ADDON, shim, manifest, development_registry_reader=reader+b'\n')
        ns = {k:getattr(source,k) for k in ('UNKNOWN','MISSION','PAIRED_SAMPLE','_program_digest')}
        ns.update(json=json,hashlib=hashlib)
        exec(compile(built['generations/new/reporting_snapshot.py'],'assembled-snapshot','exec'),ns)
        self.assertEqual(ns['preserved_report_side'](), 'same')
        body = json.dumps(dict(program_id='program', parent_mission=source.MISSION,
            sample_class=source.PAIRED_SAMPLE, research_only=True, no_real_funds=True,
            no_automatic_promotion=True, trials=[{'trial_id':'trial','research_identity':{'window':1}}])).encode()
        digest = hashlib.sha256(body).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'report-root'
            registry=root/'09_configs/research_programs_v1.json'
            registry.parent.mkdir(parents=True)
            for path, expected, status in (
                ('11_packages/research_supply/policy/requests/001/active-program.json', digest, 'READ'),
                ('11_packages/research_programs/legacy/program.json', digest, 'READ'),
                ('11_packages/research_supply/policy/requests/001/draft-program.json', digest, 'UNKNOWN'),
                ('11_packages/research_supply/policy/requests/02/active-program.json', digest, 'UNKNOWN'),
                ('11_packages/research_supply/policy/requests/001/active-program.json', '0'*64, 'UNKNOWN')):
                p = root/path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(body)
                registry.write_text(json.dumps(dict(schema_version='governed_research_program_registry_v1',
                    programs=[{'path':path,'sha256':expected}])))
                bindings, view = ns['read_development_bindings'](root)
                self.assertEqual(view['status'], status, path)
                self.assertEqual(bool(bindings), status=='READ')
            outside = Path(folder)/'outside.json'
            outside.write_bytes(body)
            active = root/'11_packages/research_supply/policy/requests/001/active-program.json'
            active.unlink()
            active.symlink_to(outside)
            registry.write_text(json.dumps(dict(schema_version='governed_research_program_registry_v1',
                programs=[{'path':str(active.relative_to(root)),'sha256':digest}])))
            bindings, view = ns['read_development_bindings'](root)
            self.assertEqual((bindings, view['status']), ({}, 'UNKNOWN'))
            active.unlink()
            active.write_bytes(b'[]')
            registry.write_text(json.dumps(dict(schema_version='governed_research_program_registry_v1',
                programs=[{'path':str(active.relative_to(root)),'sha256':hashlib.sha256(b'[]').hexdigest()}])))
            bindings, view = ns['read_development_bindings'](root)
            self.assertEqual((bindings, view['status']), ({}, 'UNKNOWN'))
            registry.write_bytes(b'[]')
            bindings, view = ns['read_development_bindings'](root)
            self.assertEqual((bindings, view['status']), ({}, 'UNKNOWN'))

    def test_refresh_retirement_reader_retains_other_report_sources(self):
        source=B.RETIREMENT_READER.read_bytes()
        before=b'def existing_account_projection(): return "current"\n\n'
        after=b'\ndef existing_report_delivery(): return "same"\n'
        installed=B.compose_retirement_reader(ADDON,source+b'\n# Previous source identity\n')
        captured,shim,manifest=fixture(snapshot=before+installed+after,update='retirement_reader_v2')
        result=B.build(captured,ADDON,shim,manifest,retirement_reader=source)
        updated=result['generations/new/reporting_snapshot.py']
        self.assertEqual(updated,before+B.compose_retirement_reader(ADDON,source)+after)
        for name,raw in captured.items():
            self.assertEqual(result['generations/old/'+name],raw)
            if name!='reporting_snapshot.py':
                self.assertEqual(result['generations/new/'+name],raw)
        displaced=installed.replace(b'_owner_retired_missing_reader = ',
                                    b'\ndef extra(): pass\n_owner_retired_missing_reader = ',1)
        with self.assertRaisesRegex(ValueError,'EXISTING_RETIREMENT_READER_BOUNDARY'):
            B.compose_retirement_reader(displaced,source,replace_existing=True)

    def test_paired_retirement_stops_old_reader_without_clearing_current_unknowns(self):
        source = b"""from pathlib import Path
def before(): return 'unchanged'
def read_paired_receipts(root, observed):
    raise AssertionError('historical program replay must not run')
def collect_snapshot(root, observed):
    result = {'events':[{'kind':'current'}], 'operating_input':{},
              'source_watermarks':{'venue':{'status':'UNKNOWN'}},
              'coverage_complete':False, 'gaps':[{'source':'venue'}]}
    paired_events, paired_source = witnessed(read_paired_receipts, root, observed)
    result['events'].extend(paired_events)
    result['operating_input']['paired_receipts'] = {'schema': 'paired_report_receipts_v1', 'source': paired_source}
    result['source_watermarks']['paired_receipts'] = paired_source
    return result
def after(): return 'unchanged'
"""
        rewritten = B.compose_paired_retirement(source)
        ns = {'witnessed':Mock(side_effect=AssertionError('no historical reader call'))}
        exec(compile(rewritten, '<retired-paired-collection>', 'exec'), ns)
        result = ns['collect_snapshot'](Path('/not-read'), None)
        self.assertNotIn('read_paired_receipts', ns)
        ns['witnessed'].assert_not_called()
        self.assertEqual(result['events'], [{'kind':'current'}])
        self.assertEqual(result['operating_input'], {})
        self.assertFalse(result['coverage_complete'])
        self.assertEqual(result['gaps'], [{'source':'venue'}])
        self.assertEqual(result['source_watermarks']['venue'], {'status':'UNKNOWN'})
        retired = result['source_watermarks']['paired_receipts']
        self.assertEqual(retired['status'], 'NOT_APPLICABLE')
        self.assertFalse(retired['read_attempted'])
        self.assertEqual(retired['historical_registry_path'], '/not-read/09_configs/research_programs_v1.json')
        self.assertEqual(ns['before'](), ns['after']())

    def test_original_cutover_context_preserves_stale_gate_without_calling_it_fresh(self):
        nodes=[n for n in ast.parse(ADDON).body if isinstance(n,ast.FunctionDef)
               and n.name in ('_current_document','_current_cutover')]
        ns=dict(Path=Path,os=os,stat=stat,hashlib=hashlib,re=re,_ri_json=_ri_json,_ri_time=_ri_time,
                iso=lambda t:t.isoformat())
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<cutover-context>','exec'),ns)
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp).resolve();work=root/'original-transition';work.mkdir()
            run='live-'+'a'*32;digest='b'*64
            def put(path,value):
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(json.dumps(value));path.chmod(0o600)
            marker=work/'CUTOVER_IN_PROGRESS'
            put(marker,{'old':digest,'source_commit':'c'*40})
            put(work/'ADOPTION_INTENT.json',{'old_run':run,'old_package_sha256':digest,'source_commit':'c'*40})
            put(work/'BEFORE_POST_PARENT_HELD.json',{'atUTC':'2026-11-13T06:17:46Z',
                'old_parent_stopped':True,'old_child_retained':True,'start_fence_armed':True,'old_new_entries_allowed':False})
            put(root/'09_configs/research_executor_v1/live_switch.json',
                {'run_id':run,'package_sha256':digest,'phase':'ON','manage_existing':True})
            gate=root/'14_ledgers/research_live_consumer_v1'/digest/'control/entry_gate.json'
            put(gate,{'run_id':run,'package_sha256':digest,'new_entries_allowed':False,
                'reason':'native_boot_recovery_pending_current_observation',
                'observed_at':'2026-11-13T06:17:35Z','valid_until':'2026-11-13T06:17:50Z'})
            original=gate.read_bytes();calls=[]
            def inspect(unit):
                calls.append(unit)
                return {'ActiveState':'inactive','MainPID':'0'}if unit=='qf-native-supervisor.service'else{'ActiveState':'active','MainPID':'123'}
            now=datetime(2026,11,14,7,tzinfo=timezone.utc)
            result=ns['_current_cutover'](root,now,work=work,inspect_unit=inspect)
            self.assertEqual(result['status'],'ORIGINAL_CUTOVER_HOLD_BOUND')
            self.assertEqual(result['stage'],'WAIT_MINI_HOST_ORIGINAL_PUBLICATION')
            self.assertEqual(result['gate_observed_at'],'2026-11-13T06:17:35Z')
            self.assertEqual(gate.read_bytes(),original)
            self.assertEqual(calls,['qf-native-supervisor.service','qf-native-'+run+'.service'])
            put(marker,{'old':'d'*64,'source_commit':'c'*40})
            self.assertEqual(ns['_current_cutover'](root,now,work=work,inspect_unit=inspect)['status'],'UNKNOWN')
            put(marker,{'old':digest,'source_commit':'c'*40})
            active=lambda unit:{'ActiveState':'active','MainPID':'123'}
            self.assertEqual(ns['_current_cutover'](root,now,work=work,inspect_unit=active)['status'],'UNKNOWN')
            marker.unlink()
            self.assertEqual(ns['_current_cutover'](root,now,work=work,inspect_unit=active),{'status':'NOT_PRESENT'})

    def test_daily_producer_migration_does_not_require_retired_source(self):
        spec=importlib.util.spec_from_file_location('evolution_retirement',ROOT/'runtime/hub/evolution_sentinel.py')
        sentinel=importlib.util.module_from_spec(spec);spec.loader.exec_module(sentinel)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);scripts=root/'10_scripts';scripts.mkdir()
            wrapper=scripts/'daily_report.sh'
            current=(ROOT/'runtime/hub/daily_report.sh').read_bytes()
            wrapper.write_bytes(current)
            (scripts/'daily_report_v6.py').write_bytes((ROOT/'runtime/hub/daily_report_v6.py').read_bytes())
            self.assertEqual(sentinel.producer_path(root)['status'],'CURRENT_DAILY_PATH_MIGRATED')
            for legacy in ('daily_evolution_organ.py','daily_report_v5_drilldown.sh'):
                with self.subTest(legacy=legacy):
                    wrapper.write_bytes(current+b'\npython /opt/quant-fabric/10_scripts/'+legacy.encode()+b'\n')
                    self.assertEqual(sentinel.producer_path(root)['status'],'MIGRATION_PATH_NOT_PROVEN')
            wrapper.unlink()
            self.assertEqual(sentinel.producer_path(root)['status'],'MIGRATION_PATH_UNKNOWN')

    def test_bad_gap_time_stays_visible_while_known_old_gaps_are_counted(self):
        node=next(n for n in ast.parse(ADDON).body if isinstance(n,ast.FunctionDef) and n.name=='_current_window_gaps')
        def stamp(value):
            when=datetime.fromisoformat(value.replace('Z','+00:00'))
            if when.tzinfo is None:raise ValueError('naive')
            return when
        namespace={'stamp':stamp}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<current-gaps>','exec'),namespace)
        start=stamp('2026-11-07T22:00:00Z')
        old={'received_at':'2026-11-07T21:59:59Z'}
        visible=[{'received_at':'bad'}, {'received_at':None}, {},
                 {'received_at':'2026-11-08T00:00:00'}, {'received_at':'2026-11-07T22:00:00Z'}]
        self.assertEqual(namespace['_current_window_gaps']([old,*visible],start),(1,visible))

    def test_gap_hook_is_idempotent_and_retains_unowned_source(self):
        raw=(b"def before(): return 'keep'\ndef collect_snapshot(root, observed):\n"
             b"    supply = witnessed(read_research_supply, root, observed)\n"
             b"    historical_gap_count = sum(1 for g in gaps if g.get('received_at') and stamp(g['received_at']) < end-timedelta(days=1))\n"
             b"    gaps = [g for g in gaps if not g.get('received_at') or stamp(g['received_at']) >= end-timedelta(days=1)]\n"
             b"    result = {'gaps':gaps}\n    return result\ndef after(): return 'keep'\n")
        result=B.compose_source_scopes(raw)
        self.assertIn(b'historical_gap_count, gaps = _current_window_gaps(gaps, end-timedelta(days=1))',result)
        self.assertNotIn(b'stamp(g[',result)
        self.assertEqual(B.compose_source_scopes(result),result)
        self.assertTrue(result.startswith(b"def before(): return 'keep'\n"))
        self.assertTrue(result.endswith(b"def after(): return 'keep'\n"))

    def test_invalid_optional_supply_reference_is_unknown_without_legacy_fallback(self):
        node=next(n for n in ast.parse(ADDON).body if isinstance(n,ast.FunctionDef) and n.name=='_current_research_supply')
        def unavailable(*args):raise AssertionError('invalid reference must not reach the legacy reader')
        namespace={'Path':Path,'_current_document':lambda *a:({'development_supply':None},{'path':'inert-registry'}),
                   'iso':lambda t:t.isoformat(),'read_research_supply':unavailable}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<current-supply>','exec'),namespace)
        view,source=namespace['_current_research_supply'](ROOT,datetime(2026,11,8,tzinfo=timezone.utc))
        self.assertEqual((view['status'],source['status']),('UNKNOWN','UNKNOWN'))
        self.assertFalse(view['current_supply_claim']);self.assertFalse(view['economic_acceptance'])

    def test_simulation_default_does_not_require_current_live_selection(self):
        node=next(n for n in ast.parse(ADDON).body if isinstance(n,ast.FunctionDef) and n.name=='collect_research_operating_v1')
        calls=[];engine_calls=[]
        def base(root,**kwargs):
            calls.append(kwargs)
            return {'observed_at':'2026-11-08T00:00:00Z','research_result_receipts':{'status':'UNKNOWN'},
                    'window':{'start':'2026-11-07T00:00:00Z','end':'2026-11-08T00:00:00Z'}}
        def unavailable(*args):raise AssertionError('optional selection must not block simulation reader')
        namespace={'Path':Path,'hashlib':hashlib,'CURRENT_ACTOR':'research-01',
                   '_current_capacity':lambda root:(None,{'status':'UNKNOWN'}),
                   '_capacity_collect_research_operating_v1':base,'_ri_time':lambda v:datetime.fromisoformat(v.replace('Z','+00:00')),
                   '_ri_dump':lambda v:json.dumps(v,sort_keys=True).encode(),
                   '_current_engine':lambda root,at:engine_calls.append(at)or{'status':'UNKNOWN'},'_current_execution_paths':unavailable,
                   '_current_cutover':lambda root,at:{'status':'NOT_PRESENT'},
                   '_owner_daily_money':lambda *a:{'status':'UNKNOWN'},
                   '_comment_report_intervals':lambda *a:{'status':'UNKNOWN'}}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<current-wrapper>','exec'),namespace)
        later=datetime(2026,11,8,0,0,2,tzinfo=timezone.utc)
        with patch('datetime.datetime')as clock:
            clock.now.return_value=later
            result=namespace['collect_research_operating_v1'](ROOT)
        self.assertEqual(engine_calls[-1],later)
        self.assertEqual(result['observed_at'],'2026-11-08T00:00:00Z')
        self.assertEqual(result['current_mini_hub_v1']['engine']['source_observed_at'],'2026-11-08T00:00:02Z')
        self.assertEqual(result['current_mini_hub_v1']['engine']['status'],'UNKNOWN')
        self.assertEqual(calls[-1]['consumer_db'],ROOT/'14_ledgers/research_consumer_v1/consumer.sqlite3')
        explicit=ROOT/'inert-consumer.sqlite3'
        namespace['collect_research_operating_v1'](ROOT,consumer_db=explicit)
        self.assertEqual(calls[-1]['consumer_db'],explicit)

    def failed_selected_engine(self, *, changed_selection=False, changed_record=False, missing_selection=False):
        node=next(n for n in ast.parse(ADDON).body if isinstance(n,ast.FunctionDef)and n.name=='_current_engine')
        selection=ROOT/'synthetic-native-live.json';digest='a'*64;run='live-'+'b'*32
        selected={'selected_package_sha256':digest,'limits':{'uid':1000}}
        pin={'path':str(selection),'sha256':'c'*64};reads=[]
        def document(path,*args,**kwargs):
            if missing_selection:raise FileNotFoundError(str(path))
            if path!=selection:raise FileNotFoundError(str(path))
            reads.append(path)
            return selected,({**pin,'sha256':'d'*64}if changed_selection and len(reads)>1 else pin)
        database=Mock();database.execute.return_value.fetchone.return_value=(run,'UNVERIFIED',json.dumps(
            {'package_sha256':digest,'run_id':'different'if changed_record else run,'mode':'LIVE'}))
        namespace={'Path':Path,'os':os,'re':re,'sqlite3':sqlite3,'_ri_json':_ri_json,
                   '_current_document':document,'_current_execution_paths':lambda root:(True,selection,ROOT/'synthetic-consumer'),
                   '_ri_readonly':lambda path:database}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<selected-engine>','exec'),namespace)
        result=namespace['_current_engine'](ROOT,datetime(2026,11,15,tzinfo=timezone.utc))
        if missing_selection:database.close.assert_not_called()
        else:database.close.assert_called_once()
        return result,digest,run

    def test_missing_selection_stays_unknown_without_partial_identity(self):
        result,_,_=self.failed_selected_engine(missing_selection=True)
        self.assertEqual((result['status'],result['read_failure_stage']),('UNKNOWN','selection'))
        self.assertNotIn('selected_package_sha256',result)

    def test_missing_loaded_runtime_preserves_selected_db_identity_not_loading(self):
        result,digest,run=self.failed_selected_engine()
        self.assertEqual((result['selected_package_sha256'],result['selected_run_id'],
                          result['selected_consumer_status']),(digest,run,'UNVERIFIED'))
        self.assertTrue(result['selected_stable'])
        self.assertEqual((result['read_failure_stage'],result['error_class']),('loaded_runtime','FileNotFoundError'))
        self.assertEqual(result['status'],'UNKNOWN');self.assertIsNone(result['live_process_version'])
        self.assertIsNone(result['loaded_source_version']);self.assertNotIn('run_id',result)
        self.assertIsNot(result.get('new_entries_allowed'),True);self.assertFalse(result['live_authority_granted_by_report'])

    def test_failed_runtime_read_does_not_label_changed_selection_current(self):
        result,_,_=self.failed_selected_engine(changed_selection=True)
        self.assertFalse(result['selected_stable']);self.assertEqual(result['status'],'UNKNOWN')
        self.assertFalse(result['live_authority_granted_by_report'])

    def test_mismatched_db_record_is_not_selected_run_evidence(self):
        result,digest,_=self.failed_selected_engine(changed_record=True)
        self.assertEqual(result['selected_package_sha256'],digest)
        self.assertNotIn('selected_run_id',result)
        self.assertEqual(result['read_failure_stage'],'consumer_run')
        self.assertEqual(result['status'],'UNKNOWN')

    def test_source_scope_hooks_change_only_the_actual_collector(self):
        raw = (b"def before(): return 'keep'\n"
               b"def collect_snapshot(root, observed):\n"
               b"    supply = witnessed(read_research_supply, root, observed)\n"
               b"    result = {'supply':supply}\n"
               b"    return result\n"
               b"def after(): return 'keep'\n")
        expected = raw.replace(b'witnessed(read_research_supply,', b'witnessed(_current_research_supply,')
        expected = expected.replace(b'return result\n', b'return _current_source_scopes(result)\n')
        self.assertEqual(B.compose_source_scopes(raw), expected)
        self.assertEqual(B.compose_source_scopes(expected), expected)
        for bad in (raw.replace(b'def collect_snapshot(', b'def no_collector('),
                    raw.replace(b'return result\n', b'return dict(result)\n'),
                    raw.replace(b'witnessed(read_research_supply,', b'witnessed(other_supply,')):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'EXACT_SOURCE_SCOPE'):
                B.compose_source_scopes(bad)

    def test_result_reader_replacement_preserves_other_frozen_source(self):
        prefix=b"def retained_before(): return 1\n"
        suffix=b"\ndef retained_after(): return 2\n"
        old=b"def _ri_research_result_receipts(c, **kw):\n    def pages():\n        return 'old'\n    return 'installed per-identity accounting'\n"
        new=b"def _ri_research_result_receipts(c, **kw):\n    def pages():\n        return 'new'\n    return 'unrelated source must not be copied'\n"
        expected=old.replace(b"return 'old'",b"return 'new'")
        self.assertEqual(B.compose_result_reader(prefix+old+suffix,b'import ignored\n'+new),prefix+expected+suffix)
        with self.assertRaisesRegex(ValueError,'EXACT_RESULT_READER'):
            B.compose_result_reader(prefix,new)
        captured,shim,manifest=fixture()
        manifest['source_update']='current_view'
        manifest['git_inputs']['result_reader']={'path':'executor/reporting_intake_v1.py','pin':B.pin(new)}
        with self.assertRaisesRegex(ValueError,'RESULT_READER_PIN'):
            B.build(captured,ADDON,shim,manifest,result_reader=new+b'\n')

    def test_opted_in_budget_replacement_retains_outer_reader_and_accounting(self):
        old=(b"def _ri_readonly(path, **kw):\n    def stop():\n        return 2000\n"
             b"    return 'installed connection settings'\n"
             b"def _ri_research_result_receipts(c, **kw):\n    def pages():\n        return 'old'\n"
             b"    return 'installed per-identity accounting'\n")
        reader=old.replace(b'return 2000',b'return 8000').replace(b"return 'old'",b"return 'new'")
        reader=reader.replace(b'installed connection settings',b'unrelated settings must not copy')
        reader=reader.replace(b'installed per-identity accounting',b'unrelated accounting must not copy')
        expected=old.replace(b'return 2000',b'return 8000').replace(b"return 'old'",b"return 'new'")
        self.assertEqual(B.compose_result_reader(old,reader,instruction_budget=True),expected)
        self.assertEqual(B.compose_result_reader(old,reader),old.replace(b"return 'old'",b"return 'new'"))
        with self.assertRaisesRegex(ValueError,'EXACT_READ_BUDGET'):
            B.compose_result_reader(old,reader.replace(b'def _ri_readonly(',b'def other('),instruction_budget=True)

    def test_current_view_replacement_preserves_unowned_prefix_and_suffix(self):
        marker=b'# New collections only. Frozen reports lacking this marker keep their old renderer.'
        prefix=b'\ndef historical_before():\n    return "before"\n'
        suffix=b'\ndef historical_after():\n    return "after"\n'
        old=marker+b'\nVALUE = 1\ndef render_research_operating_v1(value):\n    return VALUE\n'
        new=marker+b'\nVALUE = 2\ndef render_research_operating_v1(value):\n    return VALUE + value\n'
        self.assertEqual(B.compose_snapshot(prefix+old+suffix,new),prefix+new+suffix)

    def test_money_sql_budget_build_replaces_only_daily_cost_collection(self):
        old = (b"def _ri_readonly(path): return 'original SQL guard'\n\n"
               b"def _owner_daily_money(*args): return 'previous collector'\n\n"
               b"def retained_renderer(): return 'same seal'\n")
        captured, shim, manifest = fixture(snapshot=old, update='owner_money_sql_budget_v1')
        result = B.build(captured, ADDON, shim, manifest)
        built = result['generations/new/reporting_snapshot.py']
        self.assertTrue(built.startswith(old.split(b'def _owner_daily_money')[0]))
        self.assertTrue(built.endswith(b"def retained_renderer(): return 'same seal'\n"))
        self.assertIn(b'_OwnerMoneyConsumer(path) if mode', built)
        for name, raw in captured.items():
            self.assertEqual(result['generations/old/'+name], raw)
            if name != 'reporting_snapshot.py':
                self.assertEqual(result['generations/new/'+name], raw)

    def test_owner_scale_keeps_the_account_wrapper_and_collectors(self):
        before = ADDON.replace('ACK只证交接'.encode(), b'old wording', 1)
        self.assertNotEqual(before, ADDON)
        account_wrapper = (b'\n_account_previous_render = _owner_scale_markdown\n'
                           b'def _owner_scale_markdown(report, current, view, test_draft):\n'
                           b'    return _account_previous_render(report, current, view, test_draft)\n')
        self.assertEqual(B.compose_owner_scale(before + account_wrapper, ADDON),
                         ADDON + account_wrapper)

    def test_owner_build_executes_new_program_header_and_preserves_old_generation(self):
        before=ADDON.replace('程序来源 Hub日报程序'.encode(),b'OLD_RENDERER',1)
        self.assertNotEqual(before,ADDON)
        snapshot=B.compose_account_readout(before,B.ACCOUNT_READOUT.read_bytes(),B.ACCOUNT_SOURCE.read_bytes())
        captured,shim,manifest=fixture(snapshot=snapshot,update='owner_scale_v1')
        out=B.build(captured,ADDON,shim,manifest)
        self.assertEqual(out['generations/old/reporting_snapshot.py'],snapshot)
        ns=dict(Path=Path,hashlib=hashlib,_ri_time=_ri_time,_ri_dump=_ri_dump,_ri_json=_ri_json,
                collect_research_operating_v1=lambda *a,**k:None,
                render_research_operating_v1=lambda *a,**k:'OLD_SEAL_UNCHANGED')
        exec(compile(out['generations/new/reporting_snapshot.py'],'<built-owner-report>','exec'),ns)
        money=dict(filled_orders=0,closed_rounds=0,fees=0,funding=0,net_profit=0)
        view=dict(window=dict(start='2026-11-08T00:00:00Z',end='2026-11-09T00:00:00Z'),
                  current_mini_hub_v1=dict(schema='current_mini_hub_report_v1',
                      owner_scale_v1={m:dict(money)for m in('LIVE','TEST')},engine={},feedback={}))
        view['projection_sha256']=hashlib.sha256(_ri_dump(view)).hexdigest()
        report=dict(scheduled_at=view['window']['end'],generated_at='2026-11-09T00:05:22Z',
                    report_id='synthetic-build-only',research_operating_v1=view)
        original=copy.deepcopy(report)
        rendered=ns['render_research_operating_v1'](report)
        self.assertIn('程序来源 Hub日报程序｜原日报 synthetic-build-only｜生成 11/09 09:05:22 JST',rendered.splitlines()[0])
        self.assertNotIn('OLD_RENDERER',rendered)
        self.assertEqual(len(rendered.splitlines()),6)
        self.assertEqual(report,original)
        self.assertEqual(ns['render_research_operating_v1']({'research_operating_v1':{}}),'OLD_SEAL_UNCHANGED')
        view['current_mini_hub_v1']['owner_account_v1']={'status':'READ',
            'cashflow':{'usdt_realized_trade_cashflow':'-0.30','usdt_transfer':'1','non_usdt_trade_groups':0},
            'sample':{'status':'READ','equity':'711.28','at':'2026-11-09T00:00:15Z'}}
        del view['projection_sha256'];view['projection_sha256']=hashlib.sha256(_ri_dump(view)).hexdigest()
        account=ns['render_research_operating_v1'](report)
        self.assertEqual(account.splitlines()[0],rendered.splitlines()[0])
        self.assertIn('手续费及资金费小计 -0.30 USDT；USDT划转小计 1 USDT',account.splitlines()[1])
        self.assertEqual(account.splitlines()[2:],rendered.splitlines()[1:])

    def test_account_recipe_input_pin_update_does_not_adopt_owner_renderer(self):
        before=ADDON.replace('程序来源 Hub日报程序'.encode(),b'OLD_RENDERER',1)
        snapshot=B.compose_account_readout(before,B.ACCOUNT_READOUT.read_bytes(),B.ACCOUNT_SOURCE.read_bytes())
        captured,shim,manifest=fixture(snapshot=snapshot,update='account_sample_comparison_v1',addon=before)
        kwargs=dict(account_projection=B.ACCOUNT_READOUT.read_bytes(),account_source=B.ACCOUNT_SOURCE.read_bytes())
        old=B.build(captured,before,shim,manifest,**kwargs)
        updated=copy.deepcopy(manifest)
        updated['git_inputs']['addon']['pin']=B.pin(ADDON)
        new=B.build(captured,ADDON,shim,updated,**kwargs)
        self.assertEqual(new,old)
        self.assertIn(b'OLD_RENDERER',new['generations/new/reporting_snapshot.py'])
        self.assertNotIn('程序来源 Hub日报程序'.encode(),new['generations/new/reporting_snapshot.py'])
        with self.assertRaisesRegex(ValueError,'ADDON_PIN'):
            B.build(captured,ADDON,shim,manifest,**kwargs)

    def test_service_sender_child_environment_keeps_other_variables_and_parent(self):
        source = b'''def native_sender(root):
    def send(path, timeout):
        env = dict(os.environ, HERMES_HOME=str(root/'09_configs/hermes'))
        code = ('test child',)
        return env
    return send
'''
        generated = B.compose_service_sender_child_environment(source)
        namespace = {'os': os}
        exec(generated, namespace)
        parent = {'PYTHONEXECUTABLE': '/test/launcher', '__PYVENV_LAUNCHER__': '/test/venv',
                  'VIRTUAL_ENV': '/test/current', 'MARKER': 'unchanged', 'HERMES_HOME': '/test/other'}
        with patch.dict(os.environ, parent, clear=True):
            child = namespace['native_sender'](Path('/opt/quant-fabric'))(None, 30)
            self.assertEqual(dict(os.environ), parent)
        self.assertEqual(child, {'HERMES_HOME': '/opt/quant-fabric/09_configs/hermes',
                                 'VIRTUAL_ENV': '/test/current', 'MARKER': 'unchanged'})
        for foreign in (generated, source + source, source.replace(b'def send(', b'def different(')):
            with self.subTest(source=foreign), self.assertRaisesRegex(ValueError, 'EXACT_CHILD_ENVIRONMENT'):
                B.compose_service_sender_child_environment(foreign)

    def test_recipe_matches_current_sources_and_has_no_historical_shim_dependency(self):
        self.assertEqual(B.pin(ADDON),M['git_inputs']['addon']['pin'])
        self.assertEqual(M['external_dependency_state'],'CURRENT_DEPLOYED_SOURCE_READBACK')
        self.assertNotIn('capacity_reader',M['git_inputs'])
        if M.get('source_update') in ('service_sender', 'service_sender_import_v1'):
            self.assertEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotEqual(M['outputs']['operating_report'], M['external_five']['operating_report.py'])
            self.assertEqual(M['git_inputs']['sender'],
                             {'path': 'tools/report_sources/r82_service_sender.Source.py',
                              'pin': B.pin(B.SENDER.read_bytes())})
            if M.get('source_update') == 'service_sender_import_v1':
                self.assertIs(M['sender_sdk_rebind'], True)
        elif M.get('source_update') == 'child_executable_identity_v1':
            self.assertEqual(M['git_inputs']['child_identity'], {
                'path': B.CHILD_IDENTITY.relative_to(ROOT).as_posix(), 'pin': B.pin(B.CHILD_IDENTITY.read_bytes())})
            self.assertEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotEqual(M['outputs']['operating_report'], M['external_five']['operating_report.py'])
        elif M.get('source_update') in ('service_sender_binding_diagnostics_v1', 'service_sender_child_environment_v1'):
            self.assertEqual(set(M['git_inputs']), {'addon'})
            self.assertEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotEqual(M['outputs']['operating_report'], M['external_five']['operating_report.py'])
        elif M.get('source_update') == 'pm_link_identity_v1':
            self.assertEqual(M['external_five']['reporting_snapshot.py']['sha256'],'982c4f9089ba5a4020e5f110a6f2ca03f05ed0a5ab05be177cf449dffcd7636e')
            self.assertEqual(M['outputs']['snapshot'],M['external_five']['reporting_snapshot.py'])
            self.assertNotEqual(M['outputs']['operating_report'],M['external_five']['operating_report.py'])
        elif M.get('source_update')=='current_view':
            self.assertNotEqual(M['outputs']['snapshot'],M['external_five']['reporting_snapshot.py'])
            if 'automatic_correction' in M['git_inputs']:
                self.assertNotEqual(M['outputs']['operating_report'],M['external_five']['operating_report.py'])
                self.assertEqual(M['git_inputs']['automatic_correction']['pin'], B.pin(B.AUTOMATIC_CORRECTION.read_bytes()))
            else:
                self.assertEqual(M['outputs']['operating_report'],M['external_five']['operating_report.py'])
            self.assertTrue(M.get('current_source_scopes'))
        elif M.get('source_update')=='publication_retirement':
            self.assertEqual(M['outputs']['snapshot'],M['external_five']['reporting_snapshot.py'])
            self.assertNotEqual(M['outputs']['operating_report'],M['external_five']['operating_report.py'])
            self.assertNotEqual(M['outputs']['dimensions'],M['external_five']['reporting_dimensions.py'])
        elif M.get('source_update') in ('account_readout_v1', 'account_sample_comparison_v1'):
            self.assertEqual(set(M['git_inputs']), {'addon', 'account_projection', 'account_source'})
            for name, path in (('account_projection', B.ACCOUNT_READOUT), ('account_source', B.ACCOUNT_SOURCE)):
                self.assertEqual(M['git_inputs'][name]['pin'], B.pin(path.read_bytes()))
            self.assertNotEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertEqual(M['outputs']['operating_report'] == M['external_five']['operating_report.py'],
                             M['source_update'] == 'account_sample_comparison_v1')
        elif M.get('source_update') in ('owner_scale_v1', 'owner_money_sql_budget_v1'):
            self.assertEqual(set(M['git_inputs']), {'addon'})
            self.assertNotEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotIn('operating_report', M['outputs'])
        elif M.get('source_update') == 'wallet_pair_v1':
            self.assertEqual(set(M['git_inputs']), {'addon', 'wallet_projection'})
            self.assertEqual(M['git_inputs']['wallet_projection']['pin'], B.pin(B.WALLET_OVERVIEW.read_bytes()))
            self.assertEqual(M['previous_wallet_projection']['sha256'],
                             '0370b3315e988857ebb00a2ef9bcc9f921916b9766dca9a1e119d693a30cf7c8')
            self.assertNotEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotIn('operating_report', M['outputs'])
        elif M.get('source_update') == 'wallet_overview_v1':
            self.assertEqual(set(M['git_inputs']), {'addon', 'wallet_projection', 'wallet_sources'})
            self.assertEqual(M['git_inputs']['wallet_projection']['pin'], B.pin(B.WALLET_OVERVIEW.read_bytes()))
            self.assertEqual(M['git_inputs']['wallet_sources'], {name:B.pin((ROOT/name).read_bytes()) for name in B.WALLET_SOURCES})
            self.assertNotEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotIn('operating_report', M['outputs'])
        elif M.get('source_update') == 'development_registry_paths_v1':
            self.assertEqual(set(M['git_inputs']), {'addon', 'development_registry_reader'})
            reader_path = 'runtime/hub/reporting_snapshot.py'
            self.assertEqual(M['git_inputs']['development_registry_reader'],
                             {'path': reader_path, 'pin': B.pin((ROOT / reader_path).read_bytes())})
            self.assertNotEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotIn('operating_report', M['outputs'])
        elif M.get('source_update') == 'retirement_reader_v2':
            self.assertEqual(set(M['git_inputs']), {'addon', 'retirement_reader'})
            self.assertEqual(M['git_inputs']['retirement_reader']['pin'], B.pin(B.RETIREMENT_READER.read_bytes()))
            self.assertNotEqual(M['outputs']['snapshot'], M['external_five']['reporting_snapshot.py'])
            self.assertNotIn('operating_report', M['outputs'])
        else:
            self.assertEqual(M['external_five']['reporting_snapshot.py']['sha256'],'22cb8ee69f3c59b09069c837992d79ed67c90c3d5643e8fb0fcff1239c01061a')
            self.assertNotEqual(M['outputs']['snapshot'],M['external_five']['reporting_snapshot.py'])

    def test_complete_current_generation_is_rollback_and_only_capacity_changes(self):
        captured,shim,manifest=fixture()
        out=B.build(captured,ADDON,shim,manifest)
        self.assertEqual(out['generations/old/reporting_snapshot.py'],SYNTHETIC)
        self.assertNotIn(b'CURRENT_CAPACITY_SHA',out['generations/new/reporting_snapshot.py'])
        for name,raw in captured.items():
            self.assertEqual(out['generations/old/'+name],raw)
            if name!='reporting_snapshot.py':self.assertEqual(out['generations/new/'+name],raw)
        before=next(n for n in ast.parse(SYNTHETIC).body if isinstance(n,ast.FunctionDef) and n.name=='preserved_history')
        after=next(n for n in ast.parse(out['generations/new/reporting_snapshot.py']).body if isinstance(n,ast.FunctionDef) and n.name=='preserved_history')
        self.assertEqual(ast.dump(before),ast.dump(after))
        self.assertEqual(out,B.build(captured,ADDON,shim,manifest))

    def test_wallet_report_bundle_is_bound_and_failure_is_optional(self):
        base = b'''def _account_window_readout(root, window, observed):
    return account
def _attach_account_readout(view, readout):
    view['current_mini_hub_v1']['owner_account_v1'] = readout
def _owner_scale_markdown(report, current, view, test_draft):
    return 'header\\nUSD-M existing\\n'
'''
        captured, shim, manifest = fixture(snapshot=base, update='wallet_overview_v1')
        sources = {name:(ROOT/name).read_bytes() for name in B.WALLET_SOURCES}
        overlay = B.WALLET_OVERVIEW.read_bytes()
        built = B.build(captured, ADDON, shim, manifest, wallet_projection=overlay, wallet_sources=sources)
        for name, raw in captured.items():
            self.assertEqual(built['generations/old/'+name], raw)
            if name != 'reporting_snapshot.py':
                self.assertEqual(built['generations/new/'+name], raw)
        with self.assertRaisesRegex(ValueError, 'WALLET_OVERVIEW_SOURCE_PIN'):
            B.build(captured, ADDON, shim, manifest, wallet_projection=overlay,
                    wallet_sources={**sources, 'executor/live_venue_v1.py':b'# altered'})

        end = datetime.now(timezone.utc) - timedelta(seconds=10)
        account = dict(status='READ', binding_sha256='binding', selected_package_sha256='selected',
                       run_id='run', cashflow={'usdt_transfer':'2.5'})
        scope = dict(account=account, _ri_time=_ri_time, _ri_json=_ri_json, _ri_dump=_ri_dump,
                     datetime=datetime, timezone=timezone, timedelta=timedelta, Path=Path)
        exec(built['generations/new/reporting_snapshot.py'], scope)
        readout = scope['_account_window_readout']
        render = scope['_owner_scale_markdown']
        attach = scope['_attach_account_readout']
        root, window = Path('/opt/quant-fabric'), {'end':end.isoformat()}
        value = dict(status='READ', schema='qf.report-wallet-observation.v1', coverage='VENUE_RETURNED_WALLETS',
                     requested_quote_asset='USDT', binding_record_sha256='binding', run_id='run',
                     selected_package_sha256='selected', reported_wallet_rows_sum='12.5',
                     source_pin=dict(endpoint='/sapi/v1/asset/wallet/balance', received_at=end.isoformat()))

        def child(argv, *, capture_output, timeout):
            self.assertEqual(argv[1:4], ['-I','-B','-c'])
            self.assertEqual(argv[-1], 'selected')
            self.assertTrue(capture_output)
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 6)
            bundle = Path(argv[-2])
            self.assertEqual({name:(bundle/name).read_bytes() for name in sources}, sources)
            return SimpleNamespace(returncode=0, stdout=json.dumps(value).encode())

        with patch('subprocess.run', side_effect=child):
            result = readout(root, window, end)
            self.assertEqual(result['wallet_overview'], value)
            wrong_run = dict(value, run_id='changed')
            with patch.dict(value, wrong_run):
                self.assertEqual(readout(root, window, end)['wallet_overview']['reason'], 'WALLET_DAILY_SOURCE_BINDING_CHANGED')

        with patch('subprocess.run', side_effect=TimeoutExpired('wallet', 6)) as runner:
            failure = readout(root, window, end)
            self.assertEqual(failure['wallet_overview']['reason'], 'WALLET_DAILY_TIMEOUT')
            self.assertEqual(failure['cashflow'], account['cashflow'])
            old_window = {'end':(end-timedelta(minutes=5)).isoformat()}
            self.assertEqual(readout(root, old_window, end)['wallet_overview']['reason'], 'WALLET_DAILY_WINDOW_MISSED')
            runner.assert_called_once()

        self.assertEqual(render({}, {'owner_account_v1':account}, {}, False), 'header\nUSD-M existing\n')
        self.assertIn('整户净收益缺', render({}, {'owner_account_v1':result}, {}, False))
        large = {'current_mini_hub_v1':{}, 'bounded':'*' * 1_999_750}
        attach(large, result)
        self.assertEqual(large['current_mini_hub_v1']['owner_account_v1'], account)

    def test_wallet_pair_replaces_only_the_pinned_projection(self):
        prefix = b"sentinel = 1\n\n_daily_wallet_sources = {}"
        original = b"_wallet_previous_window_readout = _account_window_readout\n"
        source = prefix + b"\n\n" + original
        replacement = B.WALLET_OVERVIEW.read_bytes()
        self.assertEqual(B.compose_wallet_pair(source, replacement, B.pin(original)),
                         prefix + b"\n\n" + replacement)
        with self.assertRaisesRegex(ValueError, 'WALLET_PAIR_PREVIOUS_PROJECTION_PIN'):
            B.compose_wallet_pair(source + b"unrelated = 2\n", replacement, B.pin(original))

    def test_wallet_pair_checks_seal_binding_returned_scope_and_sample_times(self):
        start = datetime(2026, 11, 29, 22, tzinfo=timezone.utc)
        end = start + timedelta(days=1)
        window = {'start': start.isoformat(), 'end': end.isoformat()}
        binding = 'a' * 64
        account = dict(status='READ', schema='qf.report-account-source.v1',
                       binding_sha256=binding, run_id='one', selected_package_sha256='a' * 64,
                       account_scope_label_sha256='b' * 64, cashflow={'end_exclusive': end.isoformat()})
        def sample(cutoff, amount):
            return dict(status='READ', schema='qf.report-wallet-observation.v1', coverage='VENUE_RETURNED_WALLETS',
                        valuation='VENUE_REPORTED_WALLET_BALANCE', requested_quote_asset='USDT',
                        binding_record_sha256=binding, run_id='one', selected_package_sha256='a' * 64,
                        reader_module_sha256='c' * 64, reported_wallet_rows_sum=amount,
                        wallets={'Spot': {'active': True, 'balance': amount}},
                        source_pin=dict(endpoint='/sapi/v1/asset/wallet/balance',
                                        received_at=(cutoff + timedelta(seconds=18)).isoformat(),
                                        bytes=111, sha256='d' * 64))
        old = dict(account, cashflow={'end_exclusive': start.isoformat()}, wallet_overview=sample(start, '80.004'))
        prior_window = {'start': (start - timedelta(days=1)).isoformat(), 'end': start.isoformat()}
        previous = {'report_id': 'prior', 'revision': 1, 'window': prior_window,
                    'research_operating_v1': {'window': prior_window, 'current_mini_hub_v1': {'owner_account_v1': old}}}
        prior = previous['research_operating_v1']
        projection = hashlib.sha256(_ri_dump(prior)).hexdigest()
        prior['projection_sha256'] = projection
        pin = {'json': {'sha256': 'e' * 64}}
        module = SimpleNamespace(directory=lambda root, cutoff: root, read_ready=lambda root, cutoff: (previous, '', pin))
        ns = dict(_account_window_readout=None, _attach_account_readout=None, _owner_scale_markdown=lambda *a: 'header\n',
                  _ri_time=_ri_time, _ri_dump=_ri_dump, hashlib=hashlib, re=re, timedelta=timedelta)
        exec(B.WALLET_OVERVIEW.read_bytes(), ns)
        compare = ns['_compare_wallet_observations']
        actual = sample(end, '75.001')
        seal = dict(report_id='prior', revision=1, report_sha256=pin['json']['sha256'], projection_sha256=projection)
        proof = dict(status='READ', scope='BETWEEN_ACCOUNT_OBSERVATIONS_WITH_MARK_TO_MARKET', prior_seal=seal)
        with patch.dict(sys.modules, {'operating_report': module}):
            self.assertEqual(compare(Path('/test'), window, account, actual)['reason'],
                             'WALLET_COMPARISON_ACCOUNT_BINDING_UNPROVEN')
            unknown = dict(status='UNKNOWN', reason='ACCOUNT_REPORT_ACCOUNT_BINDING_CHANGED')
            self.assertEqual(compare(Path('/test'), window, dict(account, sample_comparison=unknown), actual)['reason'],
                             'WALLET_COMPARISON_ACCOUNT_BINDING_UNPROVEN')
            account['sample_comparison'] = proof
            answer = compare(Path('/test'), window, account, actual)
            self.assertEqual(answer['reported_balance_change_usdt'], '-5.003')
            self.assertEqual(answer['whole_account_net'], 'UNKNOWN_EXTERNAL_FLOW_COVERAGE')
            self.assertEqual(answer['opening_source_pin'], old['wallet_overview']['source_pin'])
            self.assertEqual(answer['prior_seal'], seal)
            rendered = ns['_owner_scale_markdown']({}, {'owner_account_v1':dict(account,
                wallet_overview=dict(actual, balance_comparison=answer))}, {}, False)
            self.assertIn('两次采样总览差 -5.003 USDT', rendered)
            self.assertIn('含估值变动', rendered)
            self.assertIn('整户净收益缺外部资金流证据', rendered)

            moved = dict(account, run_id='next', binding_sha256='f' * 64, sample_comparison={})
            now = dict(actual, run_id='next', binding_record_sha256='f' * 64)
            self.assertEqual(compare(Path('/test'), window, moved, now)['reason'],
                             'WALLET_COMPARISON_ACCOUNT_BINDING_UNPROVEN')
            self.assertEqual(compare(Path('/test'), window, dict(moved, sample_comparison=proof), now)['status'], 'READ')
            wrong = dict(proof, prior_seal=dict(seal, revision=2))
            self.assertEqual(compare(Path('/test'), window, dict(moved, sample_comparison=wrong), now)['reason'],
                             'WALLET_COMPARISON_ACCOUNT_BINDING_UNPROVEN')

            for patch_value, reason in (
                (dict(wallets={'Spot': {'active': False, 'balance': '75.001'}}),
                 'WALLET_COMPARISON_RETURNED_SCOPE_CHANGED'),
                (dict(reported_wallet_rows_sum='234'), 'WALLET_COMPARISON_TOTAL_MISMATCH'),
                (dict(source_pin=dict(actual['source_pin'], received_at=start.isoformat())),
                 'WALLET_COMPARISON_SOURCE_WINDOW'),
                (dict(requested_quote_asset='BTC'), 'WALLET_COMPARISON_SAMPLE_SCOPE_UNPROVEN'),
            ):
                with self.subTest(reason=reason):
                    self.assertEqual(compare(Path('/test'), window, account, dict(actual, **patch_value))['reason'], reason)
            with patch.dict(prior, projection_sha256='0' * 64):
                self.assertEqual(compare(Path('/test'), window, account, actual)['reason'],
                                 'WALLET_COMPARISON_PRIOR_SEAL_MISMATCH')
            with patch.object(module, 'read_ready', side_effect=RuntimeError('reader did not return')):
                self.assertEqual(compare(Path('/test'), window, account, actual),
                                 {'status': 'UNKNOWN', 'reason': 'WALLET_COMPARISON_SOURCE_UNAVAILABLE'})

    def test_publication_retirement_preserves_external_closure_and_capacity_reader(self):
        migrated=(ROOT/'runtime/hub/reporting_dimensions.py').read_bytes()
        function=next(n for n in ast.parse(migrated).body if isinstance(n,ast.FunctionDef) and n.name=='read_frozen_capacity')
        helpers=[n for n in function.body if isinstance(n,ast.FunctionDef) and n.name=='strict_pairs'
                 or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='MISSION' for t in n.targets)]
        lines=migrated.splitlines(keepends=True)
        retained=b''.join(b''.join(lines[n.lineno-1:n.end_lineno]) for n in helpers)
        prefix=b"# External prefix: KEEP BEFORE\n"
        suffix=b"\ndef external_after(): return 'KEEP AFTER'\n"
        dimensions=prefix+migrated.replace(retained,b'    from mission_live_facts import MISSION, strict_pairs\n',1)+suffix
        operating=prefix+b"def _publication_status_line():\n    return 'retired publication'\n"+suffix
        new_operating,new_dimensions=B.compose_publication_retirement(operating,dimensions)
        self.assertEqual(new_operating,prefix+suffix)
        self.assertEqual(new_dimensions,prefix+migrated+suffix)
        node=next(n for n in ast.parse(new_dimensions).body if isinstance(n,ast.FunctionDef) and n.name=='read_frozen_capacity')
        namespace={'Path':Path,'json':json,'hashlib':hashlib,'re':re,'UNKNOWN':'UNKNOWN','iso':lambda t:t.isoformat()}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<retired-publication-capacity>','exec'),namespace)
        with tempfile.TemporaryDirectory() as temp,patch.dict(sys.modules,{'mission_live_facts':None}):
            root=Path(temp).resolve();mission='CODEX-QUANT-ROOT-ASCENT-20260909'
            base=root/'04_reports'/mission;record=base/'knowledge-closure-fixture/source.json'
            record.parent.mkdir(parents=True);record.write_bytes(b'{}')
            index=base/'knowledge/delivery-checkpoint.json';index.parent.mkdir()
            index.write_bytes(B.encoded({'schema':'mission-knowledge-index/v1','mission':mission,'entries':[
                {'role':'source_record','path':'knowledge-closure-fixture/source.json','sha256':B.pin(b'{}')['sha256']}]}))
            value,source=namespace['read_frozen_capacity'](root,datetime(2026,11,13,tzinfo=timezone.utc))
            self.assertIsNone(value);self.assertEqual(source['status'],'ABSENT')
            index.write_bytes(b'{"entries":[],"entries":[]}')
            value,source=namespace['read_frozen_capacity'](root,datetime(2026,11,13,tzinfo=timezone.utc))
            self.assertIsNone(value);self.assertEqual((source['status'],source['reason']),('UNKNOWN','DUPLICATE_KEY'))
        captured,_,_=fixture();captured.update({'operating_report.py':operating,'reporting_dimensions.py':dimensions})
        pins={n:{'size_bytes':len(raw),'sha256':B.pin(raw)['sha256']} for n,raw in captured.items()}
        spec={'old':copy.deepcopy(pins),'new':copy.deepcopy(pins)}
        sid=B.pin(B.encoded(spec))['sha256'];tail="def keep_entry(): return 'same'\n"
        shim=('_SPEC_ID = '+repr(sid)+'\n_SPEC = '+repr(spec)+'\n'+tail).encode()
        updated=copy.deepcopy(spec)
        for name,raw in (('operating_report.py',new_operating),('reporting_dimensions.py',new_dimensions)):
            updated['new'][name]={'size_bytes':len(raw),'sha256':B.pin(raw)['sha256']}
        specraw=B.encoded(updated);newid=B.pin(specraw)['sha256']
        entry=('_SPEC_ID = '+repr(newid)+'\n_SPEC = '+repr(updated)+'\n'+tail).encode()
        active=B.encoded({'generation':'new','schema':'quant-fabric/report-closure-pointer/1','spec_id':newid})
        manifest={'external_five':{n:B.pin(raw) for n,raw in captured.items()},'external_entry_shim':B.pin(shim),
                  'external_spec_id':sid,'git_inputs':{'addon':{'pin':B.pin(ADDON)}},'source_update':'publication_retirement',
                  'outputs':{k:B.pin(v) for k,v in (('operating_report',new_operating),('dimensions',new_dimensions),
                      ('snapshot',SYNTHETIC),('spec',specraw),('entry',entry),('active',active))}}
        out=B.build(captured,ADDON,shim,manifest)
        self.assertEqual(len(out),13)
        expected=dict(captured,**{'operating_report.py':new_operating,'reporting_dimensions.py':new_dimensions})
        for name,raw in captured.items():
            self.assertEqual(out['generations/old/'+name],raw)
            self.assertEqual(out['generations/new/'+name],expected[name])
        self.assertEqual(json.loads(out['SPEC.json']),updated)
        self.assertEqual((out['entry/operating_report.py'],out['ACTIVE.json']),(entry,active))
        manifest['outputs']['dimensions']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'FIXED_PUBLICATION_OUTPUT_PIN'):
            B.build(captured,ADDON,shim,manifest)

    def test_incomplete_or_changed_current_inputs_refuse(self):
        captured,shim,manifest=fixture()
        for names,source,entry,reason in (({},ADDON,shim,'COMPLETE_EXTERNAL_FIVE'),(dict(captured,**{'operating_report.py':b'changed'}),ADDON,shim,'EXTERNAL_FIVE_PIN'),(captured,ADDON+b'\n',shim,'ADDON_PIN'),(captured,ADDON,shim+b'\n','ENTRY_SHIM_PIN')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                B.build(names,source,entry,manifest)

    def test_capacity_function_must_be_unambiguous(self):
        for source in (SYNTHETIC.replace(b'def _current_capacity(',b'def retired_capacity('), SYNTHETIC+b'\ndef _current_capacity(root): return None\n'):
            with self.assertRaisesRegex(ValueError,'EXACT_CURRENT_CAPACITY_FUNCTION'):
                B.compose_snapshot(source,ADDON)

    def test_changed_config_is_read_without_relaxing_physical_json_protection(self):
        tree=ast.parse(ADDON)
        body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('_current_document','_current_capacity')]
        namespace=dict(Path=Path,os=os,stat=stat,hashlib=hashlib,_ri_json=_ri_json)
        exec(compile(ast.Module(body=body,type_ignores=[]),'<current-reader>','exec'),namespace)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();p=root/'09_configs/research_intake_v1/result_capacity_v1.json';p.parent.mkdir(parents=True)
            p.write_text('{"schema_version":1,"results":8192}');p.chmod(0o600)
            first,old=namespace['_current_capacity'](root)
            replacement=p.with_suffix('.next');replacement.write_text('{"schema_version":1,"results":16384}');replacement.chmod(0o600);replacement.replace(p)
            current,new=namespace['_current_capacity'](root)
            self.assertEqual((first['results'],current['results']),(8192,16384));self.assertEqual(new['status'],'READ');self.assertNotEqual(old['sha256'],new['sha256'])
            for raw,mode in ((b'{"results":1,"results":2}',0o600),(b'{broken',0o600),(b'{"results":16384}',0o666)):
                p.write_bytes(raw);p.chmod(mode);doc,src=namespace['_current_capacity'](root)
                self.assertIsNone(doc);self.assertEqual(src['status'],'UNKNOWN')
            p.chmod(0o600);p.unlink();other=root/'other.json';other.write_text('{"results":16384}');p.symlink_to(other)
            self.assertIsNone(namespace['_current_capacity'](root)[0])

    def test_symlink_input_refuses_and_cli_requires_arguments(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();(root/'physical.py').write_bytes(b'SYNTHETIC');(root/'alias.py').symlink_to(root/'physical.py')
            self.assertEqual(B.physical_read(root/'physical.py'),b'SYNTHETIC')
            with self.assertRaisesRegex(ValueError,'PHYSICAL_INPUT'):B.physical_read(root/'alias.py')
        with self.assertRaises(SystemExit),patch.object(B,'physical_read',side_effect=AssertionError('read before args')):B.main([])


def pm_fixture():
    identity = dict(dev=7,ino=11,mode=0o120777,uid=0,gid=0,size=15,symlink='/physical/state')
    binding = dict(schema='report216_state_link_binding_v1',owner_uid=0,
                   logical_state='/logical/state',physical_state='/physical/state',
                   identities={'/logical/state':identity,'/physical/state':dict(dev=7,ino=10)},
                   facts_sha256='f'*64,identity_receipt_sha256='a'*64)
    update = dict(logical_state='/logical/state',before_identity=copy.deepcopy(identity),
                  after_identity=dict(identity,ino=12),before_identity_receipt_sha256='a'*64,
                  after_identity_receipt_sha256='b'*64)
    source = ('_REPORT_PM_STATE_LINK_BINDING = '+repr(binding)+'\n'
              "def unchanged_guard(): return 'UNCHANGED'\n").encode()
    return binding,update,source


class ReportPMLinkIdentity(unittest.TestCase):
    def test_only_two_literal_leaves_change(self):
        binding,update,source=pm_fixture()
        result=B.compose_pm_link_identity(source,update)
        node=ast.parse(result).body[0];after=ast.literal_eval(node.value)
        expected=copy.deepcopy(binding)
        expected['identities']['/logical/state']['ino']=12
        expected['identity_receipt_sha256']='b'*64
        self.assertEqual(after,expected)
        self.assertEqual(result.splitlines(True)[1:],source.splitlines(True)[1:])

    def test_non_inode_identity_delta_refused(self):
        for key,value in (('dev',8),('mode',0o120755),('uid',1),('gid',1),('size',16),('symlink','/elsewhere')):
            binding,update,source=pm_fixture();update['after_identity'][key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'PM_LINK_NON_INODE_DELTA'):
                B.compose_pm_link_identity(source,update)

    def test_changed_preimage_refused(self):
        binding,update,source=pm_fixture();update['before_identity']['ino']=9
        with self.assertRaisesRegex(ValueError,'PM_LINK_PREIMAGE'):
            B.compose_pm_link_identity(source,update)

    def test_changed_old_receipt_refused(self):
        binding,update,source=pm_fixture();update['before_identity_receipt_sha256']='c'*64
        with self.assertRaisesRegex(ValueError,'PM_LINK_RECEIPT_PREIMAGE'):
            B.compose_pm_link_identity(source,update)

    def test_same_or_invalid_inode_refused(self):
        for value in (11,True,'12',0,-1):
            binding,update,source=pm_fixture();update['after_identity']['ino']=value
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'PM_LINK_NEW_MEASURED_IDENTITY'):
                B.compose_pm_link_identity(source,update)

    def test_invalid_or_old_new_receipt_refused(self):
        for value in ('a'*64,'G'*64,'b'*63,1):
            binding,update,source=pm_fixture();update['after_identity_receipt_sha256']=value
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'PM_LINK_NEW_IDENTITY_RECEIPT'):
                B.compose_pm_link_identity(source,update)

    def test_ambiguous_binding_refused(self):
        binding,update,source=pm_fixture()
        with self.assertRaisesRegex(ValueError,'EXACT_PM_LINK_BINDING'):
            B.compose_pm_link_identity(source+source,update)

    def test_complete_closure_changes_only_operating_module(self):
        binding,update,source=pm_fixture()
        captured,_,_=fixture();captured['operating_report.py']=source
        pins={n:{'size_bytes':len(raw),'sha256':B.pin(raw)['sha256']} for n,raw in captured.items()}
        spec={'old':copy.deepcopy(pins),'new':copy.deepcopy(pins)}
        sid=B.pin(B.encoded(spec))['sha256'];tail="def keep_entry(): return 'same'\n"
        shim=('_SPEC_ID = '+repr(sid)+'\n_SPEC = '+repr(spec)+'\n'+tail).encode()
        expected=copy.deepcopy(binding);expected['identities']['/logical/state']['ino']=12
        expected['identity_receipt_sha256']='b'*64
        operating=('_REPORT_PM_STATE_LINK_BINDING = '+repr(expected)+'\n').encode()+source.splitlines(True)[1]
        updated=copy.deepcopy(spec);updated['old']=copy.deepcopy(spec['new'])
        updated['new']['operating_report.py']={'size_bytes':len(operating),'sha256':B.pin(operating)['sha256']}
        specraw=B.encoded(updated);newid=B.pin(specraw)['sha256']
        entry=('_SPEC_ID = '+repr(newid)+'\n_SPEC = '+repr(updated)+'\n'+tail).encode()
        active=B.encoded({'generation':'new','schema':'quant-fabric/report-closure-pointer/1','spec_id':newid})
        manifest={'external_five':{n:B.pin(raw)for n,raw in captured.items()},'external_entry_shim':B.pin(shim),
                  'external_spec_id':sid,'git_inputs':{'addon':{'pin':B.pin(ADDON)}},
                  'source_update':'pm_link_identity_v1','pm_link_identity_update':update,
                  'outputs':{k:B.pin(v)for k,v in (('operating_report',operating),('snapshot',SYNTHETIC),('spec',specraw),('entry',entry),('active',active))}}
        out=B.build(captured,ADDON,shim,manifest)
        self.assertEqual(len(out),13)
        for name,raw in captured.items():
            self.assertEqual(out['generations/old/'+name],raw)
            self.assertEqual(out['generations/new/'+name],operating if name=='operating_report.py' else raw)
        manifest['outputs']['operating_report']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'FIXED_OPERATING_OUTPUT_PIN'):
            B.build(captured,ADDON,shim,manifest)


class SleepingScheduledConsumer(unittest.TestCase):
    def test_hidden_sdk_derivation_is_a_consumer_without_a_process_or_literal_wrapper_path(self):
        sdk = '/physical/pinned-sdk'
        key = hashlib.sha256(sdk.encode()).hexdigest()[:16]
        native = {'sdk_root': sdk, 'job_id': 'reserved-no-agent'}
        pm = {'logical_state': '/home/installs/'+key, 'physical_state': '/store/installs/'+key}
        # The shell/entry has neither a PID nor the derived PM path as a literal.
        wrapper = b'exec /pinned/python /entry/operating_report.py deliver\n'
        self.assertNotIn(key.encode(), wrapper)
        source = ('_REPORT_NATIVE_BINDING = '+repr(native)+'\n'
                  '_REPORT_PM_STATE_LINK_BINDING = '+repr(pm)+'\n').encode()
        with patch.object(B.os, 'readlink', side_effect=AssertionError('No process inspection required')):
            receipt = B.scheduled_pm_dependency(source)
        self.assertEqual(receipt['status'], 'HOLD_SCHEDULED_CONSUMER')
        self.assertEqual(receipt['derived_install_key'], key)
        self.assertEqual(receipt['logical_state'], pm['logical_state'])
        self.assertFalse(receipt['process_absence_clears'])

    def test_missing_or_inconsistent_binding_never_means_no_consumer(self):
        for source in (b'', b'_REPORT_NATIVE_BINDING = {}\n',
                       b"_REPORT_NATIVE_BINDING = {'sdk_root':'/sdk','job_id':'j'}\n_REPORT_PM_STATE_LINK_BINDING = {'logical_state':'/wrong','physical_state':'/wrong'}\n",
                       b'_REPORT_NATIVE_BINDING = dict()\n',
                       b'_REPORT_NATIVE_BINDING = {}\n_REPORT_NATIVE_BINDING = {}\n'):
            with self.subTest(source=source):
                result = B.scheduled_pm_dependency(source)
                self.assertEqual(result['status'], 'UNKNOWN')
                self.assertFalse(result['process_absence_clears'])


class RetiredReportSources(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('legacy_report_snapshot', ROOT/'runtime/hub/reporting_snapshot.py')
        legacy = importlib.util.module_from_spec(spec); spec.loader.exec_module(legacy)
        self.legacy = legacy
        self.observed = datetime(2026, 11, 8, tzinfo=timezone.utc)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.policy = {'schema':'deterministic_research_allocation_v1', 'policy_id':'different-disabled-policy'}
        self.state = {'schema_version':'research_development_supply_v1', 'economic_acceptance':False,
            'status':'PROPOSAL_REJECTED', 'task_owner':'observer_candidate_bridge',
            'generated_at':'2026-10-01T14:15:44Z', 'policy_id':'old-supply-policy',
            'policy_sha256':'a'*64}
        self.state_path = self.root/'14_ledgers/research_development_supply_state.json'
        self.policy_path = self.root/'11_packages/research_supply/current/policy.json'
        self.registry_path = self.root/'09_configs/research_programs_v1.json'
        self.put(self.state_path, self.state); self.put(self.policy_path, self.policy)
        self.registry = {'development_supply':{'enabled':False,
            'path':str(self.policy_path.relative_to(self.root)),
            'sha256':hashlib.sha256(self.policy_path.read_bytes()).hexdigest()}}
        self.put(self.registry_path, self.registry)

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(B.encoded(value)); path.chmod(0o600)

    def namespace(self):
        namespace = dict(self.legacy.__dict__, _ri_json=_ri_json, stat=stat)
        names = {'_current_document', '_current_research_supply', '_current_source_scopes'}
        nodes = [n for n in ast.parse(ADDON).body if isinstance(n,ast.FunctionDef) and n.name in names]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<actual-current-scope>', 'exec'), namespace)
        return namespace

    def test_disabled_different_contract_is_history_not_rebound_or_current_supply(self):
        before = self.state_path.read_bytes()
        view, source = self.namespace()['_current_research_supply'](self.root, self.observed)
        self.assertEqual(view['status'], 'RETIRED_DISABLED')
        self.assertEqual(view['policy_id'], self.state['policy_id'])
        self.assertEqual(view['registered_policy_id'], self.policy['policy_id'])
        self.assertEqual(view['declared_policy_sha256'], self.state['policy_sha256'])
        self.assertNotIn('policy_sha256', view)
        self.assertEqual(view['declared_status'], 'PROPOSAL_REJECTED')
        self.assertEqual(view['freshness'], 'HISTORICAL_NOT_CURRENT')
        self.assertFalse(view['current_supply_claim']); self.assertFalse(view['consumer_execution_proven'])
        self.assertEqual(source['status'], 'READ')
        self.assertEqual(source['sha256'], hashlib.sha256(before).hexdigest())
        self.assertEqual(self.state_path.read_bytes(), before)

    def test_enabled_source_still_uses_original_contract_reader(self):
        self.registry['development_supply']['enabled'] = True; self.put(self.registry_path, self.registry)
        original = self.legacy.read_research_supply(self.root, self.observed)
        self.assertEqual(original[1]['reason'], 'SUPPLY_POLICY_BINDING')
        self.assertEqual(self.namespace()['_current_research_supply'](self.root, self.observed), original)

    def test_unreadable_or_unbound_retirement_keeps_original_unknown(self):
        for damage in ('bad_policy_hash', 'missing_state', 'future_state'):
            with self.subTest(damage=damage):
                self.put(self.state_path, self.state); self.put(self.registry_path, self.registry)
                if damage == 'bad_policy_hash':
                    bad = copy.deepcopy(self.registry); bad['development_supply']['sha256'] = '0'*64
                    self.put(self.registry_path, bad)
                elif damage == 'missing_state': self.state_path.unlink()
                else: self.put(self.state_path, dict(self.state, generated_at='2026-11-09T00:00:00Z'))
                view, source = self.namespace()['_current_research_supply'](self.root, self.observed)
                self.assertEqual(source['status'], 'UNKNOWN')
                self.assertEqual(view['status'], 'UNKNOWN')
                self.assertNotEqual(view['freshness'], 'HISTORICAL_NOT_CURRENT')

    def test_retired_windows_does_not_clear_real_optional_global_or_supply_gaps(self):
        old = {'source_watermarks':{
                'workers':{'status':'UNKNOWN', 'reason':'RETIRED_WINDOWS_CURRENT_SOURCE_NOT_READ'},
                'research_supply':{'status':'UNKNOWN', 'reason':'SUPPLY_POLICY_BINDING'},
                'frozen_capacity':{'status':'UNKNOWN', 'reason':'CAPACITY_REFERENCE_PATH'},
                'paired_receipts':{'status':'UNKNOWN', 'reason':'PAIRED_CONSUMER_UNAVAILABLE_OR_VERIFICATION_FAILED'}},
            'gaps':[{'source':'workers','reason':'RETIRED_WINDOWS_CURRENT_SOURCE_NOT_READ'},
                    {'source':'research_supply','reason':'SUPPLY_POLICY_BINDING'}],
            'current_state':{}, 'coverage_complete':False,
            'coverage_catalog':{'complete':False, 'missing_source_providers':[
                {'source':'CLOUD_ENGINEERING_FAILURES'}, {'source':'NATIVE_REVIEW_TASK_EVENTS'}]},
            'events':[{'event_time':'2026-11-06T20:00:00Z'}],
            'window':{'end':'2026-11-06T22:00:00Z'}}
        before = copy.deepcopy(old)
        result = self.namespace()['_current_source_scopes'](copy.deepcopy(old))
        self.assertEqual(old, before)
        self.assertEqual(result['source_watermarks']['workers']['status'], 'NOT_APPLICABLE')
        self.assertFalse(result['source_watermarks']['workers']['current_worker_claim'])
        self.assertEqual(result['retired_source_watermarks']['workers'], old['source_watermarks']['workers'])
        self.assertEqual(result['gaps'], old['gaps'][1:])
        for key in ('frozen_capacity','paired_receipts','research_supply'):
            self.assertEqual(result['source_watermarks'][key], old['source_watermarks'][key])
        for key in ('coverage_complete','coverage_catalog','events','window'):
            self.assertEqual(result[key], old[key])
        self.assertFalse(result['current_state']['research_supply_scope']['receipts_prove_active_research_or_online'])

    def test_an_unrelated_worker_read_failure_is_not_reclassified(self):
        old = {'source_watermarks':{'workers':{'status':'UNKNOWN','reason':'SOURCE_READ_FAILED'}},
            'gaps':[{'source':'workers','reason':'SOURCE_READ_FAILED'}], 'current_state':{}}
        result = self.namespace()['_current_source_scopes'](copy.deepcopy(old))
        self.assertEqual(result['source_watermarks'], old['source_watermarks'])
        self.assertEqual(result['gaps'], old['gaps'])
        self.assertNotIn('retired_source_watermarks', result)


class OwnerDailyScale(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        ns={'Path':Path,'sqlite3':sqlite3,'re':re,'os':os,'stat':stat,'json':json,'hashlib':hashlib,'_ri_json':_ri_json,'_ri_readonly':_ri_readonly,'_ri_time':_ri_time}
        names = ('_owner_retired_money_missing', '_owner_test_archive', '_owner_venue_original',
                 '_owner_live_round_cost', '_OwnerMoneyConsumer', '_owner_daily_money', '_owner_scale_markdown')
        nodes = [n for n in ast.parse(ADDON).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<owner-scale>','exec'),ns)
        self.read=ns['_owner_daily_money'];self.render=ns['_owner_scale_markdown']
        self.start,self.end='2026-11-08T00:00:00Z','2026-11-09T00:00:00Z'

    def run_database(self,mode='TEST',digest='a'*64,missing=False,status='STOPPED'):
        root=self.root/'14_ledgers'/('research_consumer_v1'if mode=='TEST'else'research_live_consumer_v1')
        root.mkdir(parents=True,exist_ok=True);c=sqlite3.connect(root/'consumer.sqlite3')
        c.execute('CREATE TABLE IF NOT EXISTS runs(digest TEXT,status TEXT,record BLOB)')
        c.execute('INSERT INTO runs VALUES(?,?,?)',(digest,status,json.dumps(dict(mode='DRYRUN'if mode=='TEST'else'LIVE',package_sha256=digest))))
        c.commit();c.close();p=root/digest/'state'/('trades.dryrun.sqlite'if mode=='TEST'else'trades.live.sqlite')
        if missing:return p
        p.parent.mkdir(parents=True);c=sqlite3.connect(p)
        c.executescript('CREATE TABLE orders(filled REAL,order_filled_date TEXT); CREATE TABLE trades(is_open INTEGER,close_date TEXT,fee_open_cost REAL,fee_open_currency TEXT,fee_close_cost REAL,fee_close_currency TEXT,funding_fees REAL,close_profit_abs REAL);')
        c.executemany('INSERT INTO orders VALUES(?,?)',[(1,self.start),(1,self.end)])
        c.execute('INSERT INTO trades VALUES(0,?,0.01,"USDT",0.02,"USDT",-0.002,-0.04)',('2026-11-08T01:00:00Z',))
        c.commit();c.close();return p

    def test_all_native_runs_window_boundary_and_net_not_double_charged(self):
        self.run_database();self.run_database(digest='b'*64)
        v=self.read(self.root,'TEST',self.start,self.end)
        self.assertEqual((v['status'],v['filled_orders'],v['closed_rounds']),('READ',2,2))
        self.assertAlmostEqual(v['fees'],0.06);self.assertAlmostEqual(v['funding'],-0.004)
        self.assertAlmostEqual(v['net_profit'],-0.08);self.assertEqual(len(v['databases']),2)

    def test_missing_native_history_is_unknown_not_zero_or_partial_total(self):
        self.run_database();self.run_database(digest='b'*64,missing=True)
        v=self.read(self.root,'TEST',self.start,self.end)
        self.assertEqual(v['status'],'UNKNOWN');self.assertIsNone(v['filled_orders'])
        self.run_database('LIVE',missing=True,status='PREPARED')
        self.assertIsNone(self.read(self.root,'LIVE',self.start,self.end)['net_profit'])

    def test_selected_runtime_failure_is_visible_without_promoting_loading_or_money(self):
        scale={m:self.read(self.root,m,self.start,self.end)for m in('LIVE','TEST')}
        engine={'selected_package_sha256':'a'*64,'selected_run_id':'live-'+'b'*32,
                'selected_consumer_status':'UNVERIFIED','read_failure_stage':'loaded_runtime',
                'error_class':'FileNotFoundError','live_process_version':None}
        for stable,label in ((True,'配置已选'),(False,'配置选中未核稳')):
            with self.subTest(stable=stable):
                current={'owner_scale_v1':scale,'engine':{**engine,'selected_stable':stable},'feedback':{}}
                before=copy.deepcopy(current)
                text=self.render({'scheduled_at':self.end,'report_id':'synthetic-selected'},
                    current,{'window':{'start':self.start,'end':self.end}},False)
                for value in(label,'读取失败 loaded_runtime/FileNotFoundError',
                             'Hub实载 UNKNOWN','实盘：成交 UNKNOWN','选中不等于加载'):
                    self.assertIn(value,text)
                self.assertNotIn(engine['selected_run_id'],text)
                self.assertNotIn(engine['selected_package_sha256'],text)
                self.assertEqual(current,before)  # Exact identity remains in the original JSON.

    def test_unmounted_test_archive_includes_fills_in_wal(self):
        from subprocess import CompletedProcess

        database = self.run_database()
        wal = database.with_name(database.name+'-wal')
        with sqlite3.connect(database) as connection:
            self.assertEqual(connection.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            connection.execute('INSERT INTO orders VALUES(1,?)', ('2026-11-08T02:00:00Z',))
            connection.commit()
            originals = {p.name:p.read_bytes() for p in (database, wal)}
        connection.close()
        database.unlink()
        image = database.parent.parent/'state.ext4'
        image.write_bytes(b'synthetic unmounted image')

        def debugfs(args, *, stdout, **kwargs):
            if args[0].endswith('/losetup'):
                return CompletedProcess(args, 0, b'', b'')
            request, filename = args[2].split(' /')
            data = originals[filename]
            if request == 'stat':
                info = f'Inode: 12  Type: regular\nSize: {len(data)}'.encode()
                return CompletedProcess(args, 0, info, b'')
            self.assertEqual(request, 'cat')
            stdout.write(data)
            return CompletedProcess(args, 0, None, b'')

        with patch('subprocess.run', side_effect=debugfs):
            result = self.read(self.root, 'TEST', self.start, self.end)
        self.assertEqual((result['status'], result['filled_orders'], result['closed_rounds']), ('READ', 2, 1))
        self.assertEqual(result['databases'], [str(image)])

    def test_native_live_estimates_and_missing_fee_cannot_be_real_cash_cost(self):
        self.run_database('LIVE');p=self.run_database()
        c=sqlite3.connect(p);c.execute('UPDATE trades SET fee_open_cost=NULL');c.commit();c.close()
        self.assertIsNone(self.read(self.root,'TEST',self.start,self.end)['fees'])
        v=self.read(self.root,'LIVE',self.start,self.end)
        self.assertEqual(v['filled_orders'],1);self.assertIsNone(v['fees']);self.assertIsNone(v['net_profit'])

    def live_receipts(self,digest='a'*64,close=None,zero=False):
        """Real temp SQLite + retained response bytes; no venue/financial import."""
        import base64
        p=self.run_database('LIVE',digest=digest);run='live-'+digest[:16];pair='SOL/USDT:USDT'
        consumer=p.parents[2]/'consumer.sqlite3';seed=int(digest[0],16)*100
        def original(endpoint,body):
            raw=json.dumps(body,sort_keys=True,separators=(',',':')).encode()
            return dict(endpoint=endpoint,body_base64=base64.b64encode(raw).decode(),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),received_at=self.end)
        left=int(_ri_time(self.start).timestamp()*1000);right=left+60000
        receipts=[]
        for i,(side,at,price,pnl,fee)in enumerate([('BUY',left,'100','0','0'if zero else'.01'),('SELL',right,'102','4','0'if zero else'.02')]):
            oid=str(seed+i);fill=dict(id=seed+i,orderId=seed+i,symbol='SOLUSDT',side=side,time=at,qty='2',price=price,commission=fee,commissionAsset='USDT',realizedPnl=pnl)
            order=dict(orderId=seed+i,symbol='SOLUSDT',side=side,status='FILLED',executedQty='2')
            receipts.append(dict(order=order,fills=[fill],complete=True,sources=[original('/fapi/v1/order',order),original('/fapi/v1/userTrades',[fill])]))
        incomes=[]if zero else[dict(symbol='SOLUSDT',incomeType='FUNDING_FEE',asset='USDT',time=left+1000,income='-.002',tranId=123)]
        funding=dict(amount='0'if zero else'-.002',currency='USDT',start_time=left,end_time=right,basis='EXCHANGE_INCOME_HISTORY_AT_COLLECTION',complete=True,native_agrees=True,sources=[original('/fapi/v1/income',incomes)])
        with sqlite3.connect(consumer)as db:
            db.execute('UPDATE runs SET record=? WHERE digest=?',(json.dumps(dict(mode='LIVE',package_sha256=digest,run_id=run)),digest))
            db.executescript('CREATE TABLE IF NOT EXISTS live_venue_orders_v1(pair TEXT,order_id TEXT,body TEXT,PRIMARY KEY(pair,order_id)); CREATE TABLE IF NOT EXISTS live_funding_v1(run_id TEXT,trade_id INTEGER,body TEXT,PRIMARY KEY(run_id,trade_id));')
            for r in receipts:db.execute('INSERT INTO live_venue_orders_v1 VALUES(?,?,?)',(pair,str(r['order']['orderId']),json.dumps(r)))
            db.execute('INSERT INTO live_funding_v1 VALUES(?,?,?)',(run,1,json.dumps(funding)))
        with sqlite3.connect(p)as db:
            db.executescript('ALTER TABLE orders ADD COLUMN ft_trade_id INTEGER; ALTER TABLE orders ADD COLUMN ft_pair TEXT; ALTER TABLE orders ADD COLUMN order_id TEXT; ALTER TABLE trades ADD COLUMN id INTEGER; ALTER TABLE trades ADD COLUMN pair TEXT; DELETE FROM orders;')
            for i,r in enumerate(receipts):db.execute('INSERT INTO orders VALUES(?,?,?,?,?)',(2,self.start if i==0 else'2026-11-08T00:01:00Z',1,pair,str(r['order']['orderId'])))
            db.execute('UPDATE trades SET id=1,pair=?,close_date=?,funding_fees=?,fee_open_cost=99,fee_close_cost=99,close_profit_abs=-999',(pair,close or'2026-11-08T00:01:00Z',0 if zero else-.002))
        return consumer,p,run,pair,receipts,funding,original

    def test_live_paid_sources_window_zero_and_no_native_estimated_cost_substitution(self):
        self.live_receipts();self.live_receipts(digest='b'*64,close=self.end)
        value=self.read(self.root,'LIVE',self.start,self.end)
        self.assertEqual((value['status'],value['filled_orders'],value['closed_rounds']),('READ',4,1))
        self.assertEqual((value['fees'],value['funding'],value['net_profit']),('0.03','-0.002','3.968'))
        self.assertEqual(value['covered_rounds'],dict(fees=1,funding=1,net_profit=1))

    def test_live_missing_old_stopped_database_preserves_known_subtotal_and_renderer(self):
        self.live_receipts();self.run_database('LIVE',digest='b'*64,missing=True,status='STOPPED')
        value=self.read(self.root,'LIVE',self.start,self.end)
        self.assertEqual(value['status'],'UNKNOWN');self.assertIsNone(value['filled_orders']);self.assertIsNone(value['fees'])
        self.assertEqual(value['known_costs'],dict(fees='0.03',funding='-0.002',net_profit='3.968'))
        scale={'LIVE':value,'TEST':self.read(self.root,'TEST',self.start,self.end)}
        text=self.render({'scheduled_at':self.end,'report_id':'synthetic'},dict(owner_scale_v1=scale,engine={},feedback={}),{'window':dict(start=self.start,end=self.end)},False)
        for label in('实盘：成交 UNKNOWN','全日净额 UNKNOWN USDT','已核小计：费用 0.03','净额 3.968（1回合）','小计不代全日或账户权益净变动','缺证不补零'):self.assertIn(label,text)

    def test_live_duplicate_sources_partial_cancelled_fill_and_no_double_charging(self):
        c,p,run,pair,receipts,funding,original=self.live_receipts()
        r=receipts[0];r['order'].update(status='CANCELED',origQty='3')
        a=copy.deepcopy(r['fills'][0]);b=copy.deepcopy(a);a.update(qty='.5',commission='.0025');b.update(id=a['id']+50,qty='1.5',commission='.0075')
        r['fills']=[a,b,a];r['sources']=[original('/fapi/v1/order',r['order']),original('/fapi/v1/userTrades',r['fills'])]*2
        funding['sources']*=2
        with sqlite3.connect(c)as db:
            db.execute('UPDATE live_venue_orders_v1 SET body=? WHERE pair=? AND order_id=?',(json.dumps(r),pair,str(r['order']['orderId'])))
            db.execute('UPDATE live_funding_v1 SET body=? WHERE run_id=?',(json.dumps(funding),run))
        value=self.read(self.root,'LIVE',self.start,self.end)
        self.assertEqual((value['fees'],value['funding'],value['net_profit']),('0.0300','-0.002','3.9680'))
        # An in-flight partial quantity with incomplete original evidence is unknown.
        r['complete']=False
        with sqlite3.connect(c)as db:db.execute('UPDATE live_venue_orders_v1 SET body=? WHERE order_id=?',(json.dumps(r),str(r['order']['orderId'])))
        value=self.read(self.root,'LIVE',self.start,self.end);self.assertIsNone(value['fees']);self.assertIsNone(value['net_profit'])

    def test_live_missing_changed_or_foreign_fill_original_is_unknown(self):
        c,p,run,pair,receipts,funding,original=self.live_receipts();before=copy.deepcopy(receipts[0])
        for mutate in [lambda r:r.update(sources=[]),lambda r:r['sources'][0].update(sha256='0'*64),lambda r:r['fills'][0].update(commissionAsset='BNB'),lambda r:r['order'].update(executedQty='3')]:
            r=copy.deepcopy(before);mutate(r)
            with sqlite3.connect(c)as db:db.execute('UPDATE live_venue_orders_v1 SET body=? WHERE order_id=?',(json.dumps(r),str(r['order']['orderId'])))
            value=self.read(self.root,'LIVE',self.start,self.end)
            self.assertIsNone(value['fees']);self.assertIsNone(value['net_profit']);self.assertEqual(value['closed_rounds'],1)
        r=copy.deepcopy(before);r['order']['executedQty']='3';r['sources'][0]=original('/fapi/v1/order',r['order'])
        with sqlite3.connect(c)as db:db.execute('UPDATE live_venue_orders_v1 SET body=? WHERE order_id=?',(json.dumps(r),str(r['order']['orderId'])))
        value=self.read(self.root,'LIVE',self.start,self.end)
        self.assertEqual(value['cost_gaps'][0]['reason'],'MONEY_VENUE_PARTIAL_FILL')

    def test_live_funding_missing_anonymous_wrong_run_or_scope_keeps_paid_fees_only(self):
        c,p,run,pair,receipts,funding,original=self.live_receipts()
        for mutate in [lambda f:f.update(sources=[]),lambda f:f.update(native_agrees=False),lambda f:f.update(currency='UNKNOWN'),lambda f:f.update(end_time=f['end_time']+1),lambda f:f.update(amount='0'),lambda f:f.update(sources=[original('/fapi/v1/income',[dict(symbol='SOLUSDT',incomeType='FUNDING_FEE',asset='UNKNOWN',time=f['start_time'],income='-.002')])])]:
            f=copy.deepcopy(funding);mutate(f)
            with sqlite3.connect(c)as db:db.execute('UPDATE live_funding_v1 SET body=? WHERE run_id=?',(json.dumps(f),run))
            value=self.read(self.root,'LIVE',self.start,self.end)
            self.assertEqual(value['fees'],'0.03');self.assertIsNone(value['funding']);self.assertIsNone(value['net_profit'])
        with sqlite3.connect(c)as db:db.execute('UPDATE live_funding_v1 SET run_id=?',('foreign-run',))
        self.assertIsNone(self.read(self.root,'LIVE',self.start,self.end)['funding'])

    def test_live_explicit_complete_zero_cost_is_known_but_absence_is_not_zero(self):
        c,p,run,pair,receipts,funding,original=self.live_receipts(zero=True)
        value=self.read(self.root,'LIVE',self.start,self.end)
        self.assertEqual((value['fees'],value['funding'],value['net_profit']),('0','0','4'))
        with sqlite3.connect(c)as db:db.execute('DELETE FROM live_venue_orders_v1')
        value=self.read(self.root,'LIVE',self.start,self.end)
        self.assertIsNone(value['fees']);self.assertIsNone(value['net_profit'])

    def test_undated_fill_is_visible_unknown_and_report_has_three_scales(self):
        p=self.run_database();c=sqlite3.connect(p);c.execute('INSERT INTO orders VALUES(1,"bad")');c.commit();c.close()
        self.assertEqual(self.read(self.root,'TEST',self.start,self.end)['status'],'UNKNOWN')
        scale={m:self.read(self.root,m,self.start,self.end)for m in('LIVE','TEST')}
        text=self.render({'scheduled_at':self.end,'report_id':'same-original'},
            {'owner_scale_v1':scale,'engine':{'source_observed_at':'2026-11-09T00:00:02Z'},
             'feedback':{'cursor':7000,'pending_events':0},
             'results':{'status':'READ','per_identity':{'research-01':{
                 'window_first_received':4000,'window_original_decisions':{'KEEP':3000,'TEST':1000,'REJECT':0}}}}},
            {'window':{'start':self.start,'end':self.end}},True)
        self.assertIn('11/09 09:00 JST',text)
        self.assertIn('进程观察 11/09 09:00 JST',text)
        for word in('G1','G2','O1','实盘：','模拟TEST：','游标 7000／待交 0','ACK只证交接。',
                    '闭环轮数 UNKNOWN（缺同一反馈ID的Mini决定及后继实跑）',
                    'MATCH/MISMATCH UNKNOWN/UNKNOWN（缺Mini同窗回放结果）',
                    '改进数 UNKNOWN（缺已采用版本的可比后效）',
                    '人手动作/转话/最长掉线/首阻停留 UNKNOWN',
                    '缺操作者动作ID、原消息、连续存活及首坏样本；不能报零',
                    '评论最长回报间隔（非掉线）'):
            self.assertIn(word,text)
        output=next(line for line in text.splitlines() if line.startswith('研究与原件｜'))
        for field in('新增有效试验/成熟预测/晋级候选/Mini磁盘净增 UNKNOWN','缺Mini同窗原件',
                     '原日报 same-original','源索引、逐项缺证、历史分类及校验值保留在同一封口JSON'):
            self.assertIn(field,output)
        self.assertNotRegex(output,r'\d')  # Receipts and ACKs cannot supply Mini production counts.
        self.assertLessEqual(len(text.splitlines()),7)  # Includes the required draft warning.

    def test_qq_summary_keeps_unknown_zero_and_full_evidence_in_sealed_view(self):
        self.live_receipts()
        self.run_database('LIVE',digest='b'*64,missing=True,status='STOPPED')
        live=self.read(self.root,'LIVE',self.start,self.end)
        live['cost_gaps']*=100  # Detail volume cannot push the account line out of QQ.
        scale={'LIVE':live,'TEST':{'filled_orders':0,'closed_rounds':0,'fees':'0',
                                 'funding':'0','net_profit':'0'}}
        current={'owner_scale_v1':scale,'engine':{},'feedback':{}}
        before=copy.deepcopy(current)
        text=self.render({'scheduled_at':self.end,'report_id':'retained-evidence'},current,
            {'window':{'start':self.start,'end':self.end}},False)
        self.assertIn('全日净额 UNKNOWN USDT',text)
        self.assertIn('模拟TEST：成交 0 单，平仓 0 回合，费用 0，资金费 0，全日净额 0 USDT',text)
        self.assertIn('净额 3.968（1回合）',text)
        self.assertNotIn('b'*64,text)
        self.assertIn('原日报 retained-evidence',text)
        self.assertEqual(current,before)
        self.assertEqual(len(text.splitlines()),6)
        self.assertLess(len(text),3000)  # Keep room for the existing G1 account wrapper.

    def test_program_header_uses_report_generation_without_relabeling_other_clocks(self):
        scale={m:self.read(self.root,m,self.start,self.end)for m in('LIVE','TEST')}
        current=dict(owner_scale_v1=scale,engine={},feedback={})
        view=dict(window=dict(start=self.start,end=self.end),observed_at='2026-11-09T00:00:15Z')
        report=dict(scheduled_at=self.end,report_id='source-report',generated_at='2026-11-09T00:05:22Z')
        originals=copy.deepcopy((report,current,view))
        rendered=self.render(report,current,view,False)
        title=rendered.splitlines()[0]
        self.assertIn('程序来源 Hub日报程序｜原日报 source-report｜生成 11/09 09:05:22 JST',title)
        self.assertIn('排程 11/09 09:00 JST｜统计 11/08 09:00 JST → 11/09 09:00 JST',title)
        self.assertNotIn('00:15',title)
        self.assertEqual((report,current,view),originals)
        for missing in ({},{'generated_at':None},{'generated_at':''},{'generated_at':'UNKNOWN'},
                        {'generated_at':'2026-11-09T00:05:22'}):
            with self.subTest(missing=missing):
                old=dict(scheduled_at=self.end,**missing)
                text=self.render(old,current,view,True)
                self.assertIn('原日报 UNKNOWN｜生成 UNKNOWN｜排程 11/09 09:00 JST',text.splitlines()[0])
                self.assertEqual(text.splitlines()[1],'测试样稿，未自然封口/投递。')
                self.assertEqual(text.splitlines()[2:-1],rendered.splitlines()[1:-1])
                self.assertEqual(len(text.splitlines()),7)


if __name__=='__main__':unittest.main(verbosity=2)
