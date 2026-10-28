"""Definition tests plus whole-body parent-namespace replay in fixtures. No Root."""
import ast
import contextlib
import datetime as datetime_module
from datetime import datetime,timezone
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import subprocess

BODY=Path(__file__).resolve().parents[1]/'.r41-handoff/ROOT_CLOSURE_READ_ONLY_BODY.v2.namespace-reference.py'


class ReadBody(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name).resolve()
        self.root=self.base/'project';self.event=self.base/'event'
        self.root.mkdir();self.event.mkdir()
        tree=ast.parse(BODY.read_bytes())
        definitions=ast.Module(body=[n for n in tree.body if isinstance(n,
            (ast.Import,ast.ImportFrom,ast.FunctionDef))],type_ignores=[])
        self.ns={};exec(compile(definitions,str(BODY),'exec'),self.ns)
        self.capture=datetime(2026,10,24,18,tzinfo=timezone.utc)

    def tearDown(self):self.temp.cleanup()

    def put(self,path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(json.dumps(value).encode());path.chmod(0o600);return path

    def database(self,rows):
        p=self.root/'14_ledgers/research_consumer_v1/consumer.sqlite3'
        p.parent.mkdir(parents=True);self.db=p
        with sqlite3.connect(p)as c:
            c.execute('CREATE TABLE runs(digest,run_id,status,prepared_at,record)')
            c.execute('CREATE TABLE order_events(run_id,kind)')
            c.executemany('INSERT INTO runs VALUES(?,?,?,?,?)',rows)
            if rows:c.execute('INSERT INTO order_events VALUES(?,?)',(rows[0][1],'synthetic'))
        p.chmod(0o600);return p

    def test_config_hash_only_fields_and_release_boundary(self):
        path=self.root/'09_configs/research_executor_v1/native_runtime.json'
        self.put(path,{'selected_package_sha256':'a'*64,'limits':{
            'release_root':str(self.root/'06_services/research-executor-v1/releases'/('b'*40)),
            'unexpected_secret':'SYNTHETIC_NEVER_OUTPUT'},'preflight':{'run_id':'dry-one'}})
        doc=self.ns['_r41_current_config'](self.root)
        self.assertEqual(doc['status'],'OBSERVED');self.assertEqual(doc['preflight_run_id'],'dry-one')
        self.assertNotIn('SYNTHETIC_NEVER_OUTPUT',json.dumps(doc))
        value=json.loads(path.read_bytes());value['limits']['release_root']='/elsewhere'
        self.put(path,value)
        self.assertEqual(self.ns['_r41_current_config'](self.root)['status'],'UNKNOWN')

    def test_plan_projection_never_dumps_unapproved_fields_and_calculates_age(self):
        p=self.put(self.event/'plan.json',{'created_at':'2026-10-24T17:00:00Z',
            'new_run_id':'dry-test','token':'SYNTHETIC_NEVER_OUTPUT','phase':{'unexpected':'opaque'}})
        doc=self.ns['_r41_json_object'](p,self.capture)
        self.assertEqual(doc['fields']['age_seconds_at_capture'],3600)
        self.assertEqual(doc['fields']['phase']['status'],'UNKNOWN')
        self.assertNotIn('SYNTHETIC_NEVER_OUTPUT',json.dumps(doc))
        missing=self.ns['_r41_json_object'](self.event/'missing',self.capture)
        self.assertEqual(missing['status'],'MISSING')

    def test_invalid_duplicate_json_and_symlink_are_unknown(self):
        p=self.event/'plan.json';p.write_text('{"created_at":1,"created_at":2}');p.chmod(0o600)
        self.assertEqual(self.ns['_r41_json_object'](p,self.capture)['status'],'UNKNOWN')
        link=self.event/'link';link.symlink_to(p)
        self.assertEqual(self.ns['_r41_json_object'](link,self.capture)['status'],'UNKNOWN')

    def test_all_run_statuses_protected_no_record_body_and_sqlite_unchanged(self):
        rows=[(str(n)*64,'dry-'+str(n),state,'2026-10-24T16:00:00Z',
               b'{"synthetic_record":"NEVER_OUTPUT"}')for n,state in enumerate(
                   ['STOPPED','PREPARED','RUNNING','UNKNOWN'],1)]
        p=self.database(rows);before=p.read_bytes()
        doc=self.ns['_r41_runs'](self.root)
        self.assertEqual(doc['status'],'OBSERVED_COMPLETE_DB_SNAPSHOT')
        self.assertEqual(doc['run_count'],4)
        self.assertEqual({r['status']for r in doc['runs']},{r[2]for r in rows})
        self.assertTrue(all(r['protection_rule']=='PROTECT_REGARDLESS_OF_STATUS'for r in doc['runs']))
        self.assertNotIn('NEVER_OUTPUT',json.dumps(doc));self.assertEqual(p.read_bytes(),before)

    def test_missing_or_unknown_run_schema_never_reports_zero(self):
        doc=self.ns['_r41_runs'](self.root)
        self.assertEqual(doc['status'],'UNKNOWN');self.assertNotIn('run_count',doc)
        p=self.database([])
        with sqlite3.connect(p)as c:c.execute('DROP TABLE runs')
        doc=self.ns['_r41_runs'](self.root)
        self.assertEqual(doc['status'],'UNKNOWN');self.assertNotIn('run_count',doc)

    def test_caller_references_and_embedded_body_are_evidence_only_not_executed(self):
        p=self.event/'caller.py'
        p.write_text('body="import adopt_short_native\\nadopt.start()"\n'
                     'raise RuntimeError("MUST_NOT_EXECUTE_SOURCE")\n')
        p.chmod(0o600)
        doc=self.ns['_r41_callers'](self.event)
        self.assertEqual(len(doc['matches']),1)
        self.assertIn('adopt.start',doc['matches'][0]['candidate_calls'])
        self.assertEqual(doc['authorization_closure'],'UNKNOWN_REQUIRES_MAIN_EXISTING_AUTHORITY_REVIEW')
        self.assertNotIn('MUST_NOT_EXECUTE_SOURCE',json.dumps(doc))

    def test_missing_readers_source_is_not_false_loaded_proof(self):
        doc=self.ns['_r41_reader'](self.event/'missing.py','fixture')
        self.assertEqual(doc['status'],'MISSING')
        p=self.event/'reader.py';p.write_text('def prepare():\n    return read_retired_payload()\n');p.chmod(0o600)
        doc=self.ns['_r41_reader'](p,'fixture')
        self.assertEqual(doc['status'],'OBSERVED_SOURCE_ONLY')
        self.assertTrue(doc['references_read_retired_payload'])
        self.assertTrue(doc['loaded_adoption'].startswith('UNKNOWN'))

    def test_collect_uses_exact_two_native_units_and_api_euid_reference_and_keeps_unknowns(self):
        seen=[]
        def unit(name):seen.append(name);return {'unit':name,'status':'UNKNOWN'}
        self.ns['_r41_unit_identity']=unit
        doc=self.ns['_r41_collect'](self.root,self.event,self.capture)
        self.assertEqual(seen,['qf-native-supervisor.service',
            'qf-native-dry-264bf5da5fac5a28d52ca5359cd4b69b.service','cloud-hub-api-tls'])
        self.assertEqual(len(doc['plan_and_stage04_objects']),9)
        self.assertEqual(doc['consumer_protection_set']['status'],'UNKNOWN')
        self.assertEqual(doc['turnover_enablement'],'NOT_PERFORMED')
        self.assertEqual(len(doc['original_007_writer_list']),6)
        self.assertLess(len(json.dumps(doc).encode()),50000)

    def test_invalid_selector_returns_real_type_and_scalar_with_unknown_schema(self):
        path=self.root/'09_configs/research_executor_v1/native_runtime.json'
        self.put(path,{'selected_package_sha256':True,'limits':{},'preflight':{}})
        doc=self.ns['_r41_current_config'](self.root)
        self.assertEqual(doc['status'],'UNKNOWN')
        self.assertEqual(doc['selected_package_sha256_type'],'bool')
        self.assertIs(doc['selected_package_sha256'],True)
        self.assertIn('uid',doc)

    def test_source_busy_timeout_declarations_are_not_live_connection_measurement(self):
        tree=ast.parse('import sqlite3\na=sqlite3.connect("db",timeout=1)\n'
            'b=sqlite3.connect("db")\na.execute("PRAGMA busy_timeout=700")\n'
            'a.execute("UPDATE runs SET status=?",("x",))\n')
        doc=self.ns['_r41_db_metadata'](tree)
        self.assertEqual(doc['sqlite_connect_declarations'][0]['timeout_literal_seconds'],'1')
        self.assertIsNone(doc['sqlite_connect_declarations'][1]['timeout_literal_seconds'])
        self.assertTrue(doc['all_live_connections_busy_timeout'].startswith('UNKNOWN'))
        self.assertEqual(len(doc['consumer_run_write_or_busy_timeout_declarations']),2)

    def test_probe_busy_timeout_is_not_reported_as_other_writers_timeout(self):
        self.database([]);doc=self.ns['_r41_runs'](self.root)
        self.assertEqual(doc['probe_connection_busy_timeout_ms'],2000)
        self.assertTrue(doc['other_live_writer_busy_timeouts'].startswith('UNKNOWN'))

    def parent_namespace(self):
        # Matches the actual transport's module-style datetime and now().
        ns={'datetime':datetime_module,'calls':[],'json':json,
            'Path':object(),'timezone':object(),'ast':object()}
        exec('def now():\n return datetime.datetime.now(datetime.timezone.utc).isoformat()\n'
             'def parent_checked():\n calls.append("parent_checked")\n'
             'def original_identity_and_budget():\n calls.append("identity")\n return now()\n',ns)
        return ns

    def whole_body_code(self,path):
        # Only relocate the two fixed roots; imports, definitions, callbacks,
        # body invocation and output run together in the parent's namespace.
        tree=ast.parse(path.read_bytes())
        class FixtureRoots(ast.NodeTransformer):
            def visit_Constant(inner,node):
                if node.value=='/opt/quant-fabric':return ast.copy_location(ast.Constant(str(self.root)),node)
                if node.value=='/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1':
                    return ast.copy_location(ast.Constant(str(self.event)),node)
                return node
        tree=ast.fix_missing_locations(FixtureRoots().visit(tree))
        return compile(tree,str(path),'exec')

    def test_actual_v1_parent_namespace_failure_reproduced_before_business_reads(self):
        old=BODY.with_name('ROOT_CLOSURE_READ_ONLY_BODY.v1.original.py')
        ns=self.parent_namespace()
        with patch('subprocess.run')as command:
            with self.assertRaisesRegex(AttributeError,'datetime'):
                exec(self.whole_body_code(old),ns)
        command.assert_not_called()
        self.assertEqual(ns['calls'],['parent_checked','identity'])
        self.assertIs(ns['datetime'],datetime_module.datetime)

    def test_full_fixed_body_preserves_parent_globals_and_original_identity_callbacks(self):
        ns=self.parent_namespace();original={key:ns[key]for key in (
            'datetime','Path','timezone','ast','json','now','parent_checked','original_identity_and_budget')}
        output=io.StringIO()
        response=subprocess.CompletedProcess([],1,stdout=b'',stderr=b'')
        with patch('subprocess.run',return_value=response)as command,contextlib.redirect_stdout(output):
            exec(self.whole_body_code(BODY),ns)
        self.assertEqual(command.call_count,3)
        self.assertEqual(ns['calls'],['parent_checked','identity'])
        for key,value in original.items():self.assertIs(ns[key],value,key)
        self.assertTrue(ns['now']())
        report=json.loads(output.getvalue())
        self.assertEqual(report['operation'],'READ_ONLY_NO_ENV_NO_SECRET_NO_OLD_TOOL_EXECUTION')
        self.assertEqual(report['turnover_enablement'],'NOT_PERFORMED')
        self.assertEqual(report['consumer_protection_set']['status'],'UNKNOWN')


if __name__=='__main__':unittest.main(verbosity=2)
