"""Synthetic parent/child fault doubles only; never runs a native engine."""
import builtins
import copy
import importlib.util
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[2]/'runtime/worker/qf_freqtrade_backtesting_compare.py'
def load(path):
    s=importlib.util.spec_from_file_location('core_finalization_test',path)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
core=load(MODULE)
COMPLETE='COMPLETE_SYNTHETIC_CORE_ENGINEERING'

def exercise(module,fault=None):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);writes=[];events=[];children=[];raised=None
        write_bytes=Path.write_bytes;rglob=Path.rglob
        def write(p,b):
            if p.name=='receipt.json':
                v=json.loads(b);writes.append(copy.deepcopy(v));events.append('save:'+v['status'])
                if v['status']==COMPLETE and fault in ('partial','parseable_partial','final_cancel'):
                    write_bytes(p,b if fault=='parseable_partial' else b[:20])
                    if fault=='final_cancel':raise KeyboardInterrupt('SYNTHETIC_FINAL_CANCEL')
                    raise OSError('SYNTHETIC_PARTIAL_FINAL_WRITE')
            return write_bytes(p,b)
        class Entry:
            def is_symlink(self):events.append('symlink');return fault=='symlink'
            def is_file(self):events.append('is_file');return True
            def stat(self):
                events.append('stat')
                if fault=='stat':raise OSError('SYNTHETIC_FINAL_STAT')
                return SimpleNamespace(st_size=16*1024*1024 if fault=='bytes' else 0)
        def scan(p,pattern):
            events.append('scan')
            if fault=='scan':raise OSError('SYNTHETIC_FINAL_SCAN')
            if fault=='scan_cancel':raise KeyboardInterrupt('SYNTHETIC_SCAN_CANCEL')
            entries=list(rglob(p,pattern))
            if fault in ('stat','symlink','bytes','count'):entries.extend(Entry() for _ in range(65 if fault=='count' else 1))
            return entries
        class Exited:
            pid=123;returncode=0
            def poll(self):return None if fault=='cancel_unknown' else 0
            def terminate(self):raise PermissionError('SYNTHETIC_SIGNAL_DENIED')
            def kill(self):raise PermissionError('SYNTHETIC_SIGNAL_DENIED')
            def wait(self,timeout):raise TimeoutError('SYNTHETIC_EXIT_UNCONFIRMED')
        def spawn(*a,**kw):
            slot=Path(kw['cwd']);slot.joinpath('result.json').write_text(json.dumps(dict(peak_memory={},child_core_wall_seconds=0,child_core_cpu_seconds=0)))
            child=Exited();children.append(child);return child
        def reports(report,record,slot):
            if fault=='cancel':raise KeyboardInterrupt('SYNTHETIC_PARENT_CANCEL')
            if fault=='collect_error':raise RuntimeError('SYNTHETIC_COLLECT_ERROR')
            runs=[]
            for n in module.TIERS:
                for repeat in range(module.REPEATS):
                    runs.append(dict(rows=n,repeat=repeat,input_sha256='SYNTHETIC_FIXED',native_trade_list=[],native_result_dataframe=[],native_counters={},
                                     native_final_balance=1 if fault=='mismatch' and record['version']=='2026.9' else 0,diagnostics=[],funding_calls=[],engine_seconds=1))
            return runs
        records=[dict(version=v,python='/bound/venv/python') for v in ('2026.8','2026.9')]
        request=dict(schema='qf_freqtrade_offline_core_request_v1',input_id='synthetic-core-futures-hourly-v1',run_name='qf-ft-core-finalize',timeout_seconds=30)
        def sleep(seconds):raise KeyboardInterrupt('SYNTHETIC_RUNNING_PARENT_CANCEL')
        with patch.object(module,'validate_runtime',side_effect=lambda r:r),patch.object(module,'validate_report',side_effect=reports),patch.object(module.subprocess,'Popen',side_effect=spawn),patch.object(module.time,'sleep',side_effect=sleep),patch.object(Path,'write_bytes',write),patch.object(Path,'rglob',scan):
            try:result=module.run_comparison_request(request,records,root)
            except KeyboardInterrupt as exc:raised=type(exc).__name__;result=None
        raw=(root/request['run_name']/'receipt.json').read_bytes()
        try:disk=json.loads(raw)
        except json.JSONDecodeError:disk=None
        return dict(result=result,disk=disk,writes=writes,events=events,spawn_count=len(children),raised=raised,raw_utf8=raw.decode(),real_child_started=False)

def child_fault(module,partial_save=False):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);cap=root/'capsule.json';stderr=io.StringIO();writes=[]
        cap.write_text(json.dumps({'runtime':dict(sys_prefix=sys.prefix,python=sys.executable,source_root=sys.prefix),'module_sha256':module.sha_file(module.__file__)}))
        denials=[];observations=[{'event':'SYNTHETIC_IMPORT_OBSERVATION','path':'/synthetic/nonsecret'}]
        original_import=builtins.__import__;original_write=Path.write_bytes;old_path=list(sys.path);ipv6=socket.has_ipv6
        def refused_import(name,*a,**kw):
            if name=='freqtrade':
                denials.append({'event':'SYNTHETIC_IMPORT_AUDIT_DENIAL','reason':'read_outside_bound_roots'})
                raise PermissionError('SYNTHETIC_REFUSED_IMPORT')
            return original_import(name,*a,**kw)
        def write(p,b):
            if p.name=='result.json':
                writes.append(json.loads(b)['status'])
                if partial_save and len(writes)==2:
                    original_write(p,b[:20]);raise OSError('SYNTHETIC_PARTIAL_CHILD_RESULT')
            return original_write(p,b)
        try:
            with patch.object(module,'validate_runtime',side_effect=lambda r:r),patch.object(module,'observe_boundary',return_value=observations),patch.object(module,'install_core_boundary',return_value=(denials,[])),patch.object(builtins,'__import__',side_effect=refused_import),patch.object(Path,'write_bytes',write),patch.object(sys,'stderr',stderr):
                try:module.child(cap)
                except PermissionError as exc:raised=type(exc).__name__
                else:raise AssertionError('failure was swallowed')
        finally:sys.path[:]=old_path
        raw=(root/'result.json').read_bytes()
        try:disk=json.loads(raw)
        except json.JSONDecodeError:disk=None
        return dict(raised=raised,disk=disk,writes=writes,stderr=stderr.getvalue(),ipv6_restored=socket.has_ipv6==ipv6,raw_utf8=raw.decode(),real_import=False)

class FinalizationTests(unittest.TestCase):
    def test_scan_rejection_is_persisted(self):
        x=exercise(core,'scan');self.assertEqual(x['result']['status'],'HELD');self.assertEqual(x['disk'],x['result'])
    def test_storage_stat_rejection_is_persisted(self):
        x=exercise(core,'stat');self.assertEqual(x['result']['status'],'HELD');self.assertEqual(x['disk'],x['result'])
    def test_symlink_rejection_is_persisted(self):
        x=exercise(core,'symlink');self.assertEqual(x['result']['status'],'HELD');self.assertEqual(x['disk'],x['result'])
    def test_file_count_rejection_is_persisted(self):
        x=exercise(core,'count');self.assertEqual(x['result']['status'],'HELD');self.assertEqual(x['disk'],x['result'])
    def test_byte_bound_rejection_is_persisted(self):
        x=exercise(core,'bytes');self.assertEqual(x['result']['status'],'HELD');self.assertEqual(x['disk'],x['result'])
    def test_normal_final_save_follows_all_postconditions(self):
        x=exercise(core);self.assertEqual(x['result']['status'],COMPLETE);self.assertEqual(x['disk'],x['result'])
        self.assertEqual([v['status'] for v in x['writes']].count(COMPLETE),1);self.assertEqual(x['events'][-1],'save:'+COMPLETE)
    def test_partial_final_save_unknown_without_retry(self):
        x=exercise(core,'partial');self.assertEqual(x['result']['status'],'UNKNOWN');self.assertIsNone(x['disk'])
        self.assertEqual(x['result']['persistence'],'FAILED_OR_PARTIAL_NO_RETRY');self.assertEqual([v['status'] for v in x['writes']].count(COMPLETE),1)
    def test_parseable_file_cannot_override_returned_unknown(self):
        x=exercise(core,'parseable_partial');self.assertEqual(x['result']['status'],'UNKNOWN');self.assertEqual(x['disk']['status'],COMPLETE)
        self.assertEqual([v['status'] for v in x['writes']].count(COMPLETE),1)
    def test_complete_execution_retains_false_equality(self):
        x=exercise(core,'mismatch');self.assertEqual(x['result']['status'],COMPLETE);self.assertEqual(x['disk'],x['result'])
        self.assertEqual(len(x['result']['comparisons']),6);self.assertTrue(all(c['exact_native_equal']['native_final_balance'] is False for c in x['result']['comparisons']))
    def test_parent_cancel_persists_cleanup_then_reraises(self):
        x=exercise(core,'cancel');self.assertEqual(x['raised'],'KeyboardInterrupt');self.assertEqual(x['spawn_count'],1)
        self.assertEqual(x['disk']['status'],'HELD');self.assertEqual(x['disk']['failure_type'],'KeyboardInterrupt');self.assertIs(x['disk']['slots'][0]['exit_confirmed'],True)
    def test_scan_cancel_persists_then_reraises(self):
        x=exercise(core,'scan_cancel');self.assertEqual(x['raised'],'KeyboardInterrupt');self.assertEqual(x['disk']['status'],'HELD')
        self.assertTrue(all(s['exit_confirmed'] is True for s in x['disk']['slots']))
    def test_parent_collect_error_keeps_cleanup_confirmation(self):
        x=exercise(core,'collect_error');self.assertEqual(x['result']['status'],'HELD');self.assertEqual(x['disk'],x['result'])
        self.assertEqual(x['spawn_count'],1);self.assertIs(x['disk']['slots'][0]['exit_confirmed'],True)
    def test_unconfirmed_cleanup_cancel_is_unknown_and_blocks_second_child(self):
        x=exercise(core,'cancel_unknown');self.assertEqual(x['raised'],'KeyboardInterrupt');self.assertEqual(x['spawn_count'],1)
        self.assertEqual(x['disk']['status'],'UNKNOWN');self.assertIs(x['disk']['slots'][0]['exit_confirmed'],False)
    def test_final_write_cancel_is_not_retried_or_swallowed(self):
        x=exercise(core,'final_cancel');self.assertEqual(x['raised'],'KeyboardInterrupt');self.assertIsNone(x['disk'])
        self.assertEqual([v['status'] for v in x['writes']].count(COMPLETE),1)
    def test_child_first_import_denial_keeps_diagnostics(self):
        x=child_fault(core);self.assertEqual(x['raised'],'PermissionError');self.assertEqual(x['disk']['status'],'HELD_CHILD_FAILURE')
        self.assertIs(x['disk']['complete'],False);self.assertEqual(len(x['disk']['audit_events']),1);self.assertEqual(len(x['disk']['boundary_observations']),1)
        self.assertTrue(x['ipv6_restored']);self.assertEqual(x['writes'],['PREPARED','HELD_CHILD_FAILURE'])
    def test_child_partial_diagnostic_write_unknown_no_retry(self):
        x=child_fault(core,True);self.assertEqual(x['raised'],'PermissionError');self.assertIsNone(x['disk'])
        self.assertIn('child_failure_preservation_UNKNOWN:OSError',x['stderr']);self.assertEqual(len(x['writes']),2);self.assertTrue(x['ipv6_restored'])

if __name__=='__main__':unittest.main(verbosity=2)
