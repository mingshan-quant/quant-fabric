"""Synthetic local fixtures only. Never Root facts, grants or runtime adoption."""
import ast
from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace, ModuleType
import unittest
from unittest.mock import patch

D=Path(__file__).resolve().parent
R=D.parents[1];W=R/'git-sop-entry-worktree'
sys.path.insert(0,str(W/'runtime/hub'))
G=D/'research_deterministic_grant.k_published.Source.py'
B=D/'build_original_threeleaf_subject_R3.k_published.Source.py'


def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m


g=module(G,'synthetic_k_issuer_fixture')
b=module(B,'synthetic_k_builder_fixture')


def function_nodes(path):
    return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_bytes()).body
            if isinstance(n,ast.FunctionDef)}


def node():
    return dict(canonical_authoritative=True,credential_scope='node_bound',runtime_pid=15648,
        timestamp=datetime.now(timezone.utc).isoformat(),
        runtime_instance_id='77710446d5e44de69aab8a02d17e999c',worker_version='1.1.23.213',
        current_task='',current_claim_id='',package_hash='426293c741dab66a5615186ad222075edc4fae9882553a1a9939ccf2519263b8',
        source_hash='1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae',
        runtime_source_hash='1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae',
        manifest_identity_hash='8f76ab6eb4250c420ba95d9677004177db115ef90c6fefee87f18e2d61ba6ce5')


def registry():
    return dict(programs=[dict(enabled=True,**g.PUBLISHED_OLD_ACTIVE),
        dict(enabled=False,path='synthetic-history.json',sha256='0'*64)],
        development_supply=dict(enabled=False,path=g.PUBLISHED_OLD_POLICY['path'],
            sha256=g.PUBLISHED_OLD_POLICY['sha256'],epoch=1,revocation_generation=12),
        unrelated='SYNTHETIC_PRESERVED')


class Contracts(unittest.TestCase):
    def test_01_complete_module_imports_actual_stdlib(self):
        self.assertIs(g.re, __import__('re'))
        self.assertIs(g.hashlib,hashlib)
        self.assertEqual(hashlib.sha256(G.read_bytes()).hexdigest(),g._IMPORTED_SELF_SHA)

    def test_02_old_functions_unchanged_except_narrow_dispatch(self):
        old=function_nodes(W/'runtime/hub/research_deterministic_grant.py');new=function_nodes(G)
        expected={'recovery_authority','recovery_proof','activate_next','main'}
        self.assertEqual({k for k in old if old[k]!=new[k]},expected)
        old=function_nodes(W/'tools/source_build/owned_v2/build_original_threeleaf_subject_R2.h_recovery.Source.py')
        new=function_nodes(B)
        self.assertEqual({k for k in old if old[k]!=new[k]},{'scope_phase'})

    def test_03_resource_helper_only_PIN(self):
        old=(W/'runtime/hub/qf_current_eligible_issuer_r8.py').read_text()
        new=(D/'qf_current_eligible_issuer_r8.k_published.Source.py').read_text()
        self.assertEqual(new,old.replace('354a2ee3b6cf65e59351a5052fa9564d57d1cec7d5f4599120eb9c9818a531ec',g._IMPORTED_SELF_SHA))

    def test_04_exact_old3_new3_cumulative6(self):
        v=dict(g.PUBLISHED_RECOVERY_LIMITS,epoch_window_seconds=1800)
        self.assertEqual(g.published_k_limits(v),v)
        for key,value in [('old_reserved_executions',2),('cumulative_reserved_executions',5),
            ('old_reserved_worker_seconds',600),('old_actual_worker_seconds',0),
            ('new_cpu_seconds',541),('new_persistent_bytes',805306369),('paid_API_calls',1),
            ('parallel',2),('epoch_window_seconds',899),('new_executions',True)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                g.published_k_limits(dict(v,**{key:value}))

    def test_05_exact_program_CAS_formula(self):
        before=registry();after=g.published_k_retired_registry(before,g.PUBLISHED_OLD_ACTIVE)
        self.assertTrue(before['programs'][0]['enabled'])
        self.assertFalse(after['programs'][0]['enabled'])
        self.assertEqual(after['programs'][1:],before['programs'][1:])
        self.assertEqual(after['development_supply'],before['development_supply'])
        for mutate in ('other_enabled','no_match','already_disabled'):
            v=registry()
            if mutate=='other_enabled':v['programs'][1]['enabled']=True
            elif mutate=='no_match':v['programs'][0]['sha256']='f'*64
            else:v['programs'][0]['enabled']=False
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):
                g.published_k_retired_registry(v,g.PUBLISHED_OLD_ACTIVE)

    def test_06_qualified_same_generation_logical_proof(self):
        result=g.published_k_no_legal_execution(node())
        self.assertFalse(result['local_Windows_outbox_file_read'])
        self.assertFalse(result['global_outbox_or_financial_history_cleared'])
        for key,value in [('runtime_instance_id','other'),('runtime_pid',1),('worker_version','1.1.23.212'),
            ('current_task',g.RECOVERY_TASK_IDS[0]),('current_claim_id','synthetic-claim'),
            ('package_hash','f'*64),('credential_scope','shared')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                g.published_k_no_legal_execution(dict(node(),**{key:value}))

    def test_07_Main_DRAFT_and_missing_measurement_rejected(self):
        draft=json.loads((R/'Main-k-published-unmaterialized-recovery-decision-local-20261021-r1/Main-k-published-unmaterialized-recovery-decision.DRAFT.json').read_text())
        ref={'path':g.PUBLISHED_RECOVERY_DECISION,'sha256':'d'*64}
        scope=dict(schema_version=g.RUN_ISSUER_SCHEMA,max_epochs=3,max_total_executions=6,revocation_generation=13)
        plan={'epochs':[{'not_before':'2026-10-22T00:00:00Z','catalog':[{'dependencies':[ref]}]}]}
        with patch.object(g,'epoch_plan',return_value=plan),patch.object(g,'obj',return_value=draft):
            with self.assertRaisesRegex(ValueError,'not_DRAFT'):
                g.published_k_decision(Path('/SYNTHETIC_NOT_OPENED'),{},scope)

    def test_08_builder_all_new_fixed_refs_remain_literals(self):
        for key in ('PUBLISHED_OLD_GRANT','PUBLISHED_OLD_POLICY','PUBLISHED_OLD_INTENT',
            'PUBLISHED_OLD_ACTIVE','PUBLISHED_RECOVERY_LIMITS','PUBLISHED_DISPOSITION'):
            self.assertEqual(b.literal(G.read_bytes(),key),getattr(g,key))

    def test_21_formal_Main_and_measured_Source_contract(self):
        draft=json.loads((R/'Main-k-published-unmaterialized-recovery-decision-local-20261021-r1/Main-k-published-unmaterialized-recovery-decision.DRAFT.json').read_text())
        ref={'path':g.PUBLISHED_RECOVERY_DECISION,'sha256':'d'*64}
        profile={'path':'SYNTHETIC-run/profile.json','sha256':'3'*64}
        observer={'path':'SYNTHETIC-observer.py','sha256':'4'*64}
        issuer={'path':'SYNTHETIC-run/research_deterministic_grant.py','sha256':g._IMPORTED_SELF_SHA}
        main={'path':'06_services/cloud-hub-api/main.py','sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'}
        budget_ref={'path':'SYNTHETIC-budget.json','sha256':'5'*64}
        draft.update(status='FINITE_REVIEWED_NOT_RUNTIME_ACCEPTANCE',decided_at='2026-01-01T00:00:01Z',
            new_profile=profile,new_observer_owner=observer)
        draft['fresh_upper_bounds']['measurement_ref']=budget_ref
        scope=dict(schema_version=g.RUN_ISSUER_SCHEMA,max_epochs=3,max_total_executions=6,revocation_generation=13,
            owner_source=draft['owner_source'],consumer_load_profile=profile,issuer_entry=issuer,
            consumer_owners={'main':main,'observer_candidate_bridge':observer})
        plan={'epochs':[{'not_before':'2026-01-01T01:00:00Z','catalog':[{'dependencies':[ref]}]}]}
        budget=dict(schema='Main_k_published_recovery_finite_measurement_budget_v1',
            status='MEASURED_FINITE_BOUNDS_NOT_RUNTIME_ACCEPTANCE',no_refund=True,old_unknown_not_refunded=True,
            observed_at='2026-01-01T00:00:00Z',limits=dict(g.PUBLISHED_RECOVERY_LIMITS),
            source_refs=dict(issuer_entry=issuer,run_profile=profile,observer_candidate_bridge=observer,
                main_API=main,Native_Source={'path':'SYNTHETIC-Native-manifest.json','sha256':'6'*64}))
        def obj(root,r,*args):return budget if r==budget_ref else draft
        with patch.object(g,'epoch_plan',return_value=plan),patch.object(g,'obj',side_effect=obj),patch.object(g,'ref',return_value=b'SYNTHETIC'):
            out=g.published_k_decision(Path('/SYNTHETIC_NOT_OPENED'),{},scope)
            self.assertEqual(out[1],draft)
            for field,value in [('no_refund',False),('status','DRAFT_NOT_AUTHORITY')]:
                old=budget[field];budget[field]=value
                with self.subTest(field=field),self.assertRaises(ValueError):g.published_k_decision(Path('/SYNTHETIC_NOT_OPENED'),{},scope)
                budget[field]=old
            budget['source_refs']['observer_candidate_bridge']={'path':'SYNTHETIC-wrong.py','sha256':'7'*64}
            with self.assertRaisesRegex(ValueError,'Source_refs'):g.published_k_decision(Path('/SYNTHETIC_NOT_OPENED'),{},scope)

    def test_29_actual_original_128KiB_Source_gate_and_full_AST_equivalence(self):
        source=module(W/'runtime/hub/qf_typed_engine_r1/source.py','SYNTHETIC_original_Source_cap')
        self.assertEqual(source.MAX_SOURCE,131072)
        self.assertEqual(source.read_source(G,g._IMPORTED_SELF_SHA),G.read_bytes())
        old=D.parent/'k-published-recovery-Source-candidate-r2/research_deterministic_grant.k_published.Source.py'
        self.assertEqual(old.stat().st_size,145248)
        with self.assertRaisesRegex(ValueError,'source_shape'):
            source.read_source(old,hashlib.sha256(old.read_bytes()).hexdigest())
        self.assertEqual(ast.dump(ast.parse(old.read_bytes()),include_attributes=False),
            ast.dump(ast.parse(G.read_bytes()),include_attributes=False))


class CompleteCanonicalCut(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='qf-k-SYNTHETIC-only-')
        self.root=Path(self.temp.name).resolve();self.directory=self.root/'14_ledgers';self.directory.mkdir()
        (self.directory/'v8_canonical_core.project.lock').write_bytes(b'')
        (self.directory/'tasks.jsonl').write_bytes(b'')
        self.db=self.directory/'v8_canonical_core.sqlite3'
        with sqlite3.connect(self.db) as c:
            c.executescript('CREATE TABLE kernel_meta(key TEXT PRIMARY KEY,value TEXT);'
                "INSERT INTO kernel_meta VALUES('writer_epoch','00000000000000000000000000000000'),('schema_version','v8.0.1');"
                'CREATE TABLE commands(command_id TEXT PRIMARY KEY);'
                'CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,commit_sha256 TEXT);'
                'CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY,commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_json TEXT,projected_at TEXT,UNIQUE(commit_seq,ordinal));'
                'CREATE INDEX outbox_pending_idx ON outbox(projected_at,ledger_path);')
        query=module(W/'runtime/hub/deterministic_snapshot_query.py','SYNTHETIC_original_query')
        self.reader=module(W/'runtime/hub/qf_current_reader_r8_r2.py','SYNTHETIC_original_ReaderR2')
        self.query_calls=[];self.after_fold=None
        def pending(root,*,include_legacy=False,task_frontier=None):
            self.query_calls.append(copy.deepcopy(task_frontier))
            return query.query(root,[root/'14_ledgers/tasks.jsonl'],task_frontier=task_frontier)
        self.reader.pending_query=pending
        inventory=self.reader.inventory_current_dispatch_snapshot_evidence
        def checked_inventory(*args,**kwargs):
            result=inventory(*args,**kwargs)
            if self.after_fold:self.after_fold()
            return result
        self.reader.inventory_current_dispatch_snapshot_evidence=checked_inventory
        migration=ModuleType('qf_typed_migration_r2');migration.loaded=SimpleNamespace(module=lambda m:None)
        binding=ModuleType('qf_current_reader_binding_r8_r2');binding.load=lambda:self.reader;binding.qualification=lambda r:None
        binding.NAME='qf_current_reader_r8_r2';binding.PINS={binding.NAME+'.py':'b4c4336a0f35be460a45eb11217d7cd1b5761ab77f5246bbde4f975a0e69ee96'}
        dispatch=ModuleType('qf_current_eligible_p_r8');dispatch.API_SOURCE_PATH='SYNTHETIC-API'
        selector=ModuleType('qf_current_dispatch_selector_r8_r2');selector.loaded_api=lambda path:SimpleNamespace(PROJECT_ROOT=self.root,READ_LEGACY_TASKS=False)
        self.patches=[patch.dict(sys.modules,{'qf_typed_migration_r2':migration,'qf_current_reader_binding_r8_r2':binding,
            'qf_current_eligible_p_r8':dispatch,'qf_current_dispatch_selector_r8_r2':selector}),
            patch.object(g,'runtime_resources',return_value=node())]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def call(self):
        return g.published_k_unmaterialized_cut(self.root,{'task_id':g.RECOVERY_TASK_IDS[0]}, {})

    def test_09_real_readonly_SQLite_empty_fixture(self):
        v=self.call();self.assertTrue(v['accepted_projection_complete_eof'])
        self.assertFalse(v['local_Windows_outbox_file_read'])
        self.assertFalse(v['full_outbox_history_scan']);self.assertFalse(v['whole_database_read'])
        self.assertEqual(v['original_task_frontier']['head_seq'],0)
        self.assertGreaterEqual(len(self.query_calls),5)
        self.assertEqual(self.reader.MAX_LEDGER_SCAN_SECONDS,2.0)

    def test_10_fixed_Task_in_complete_ledger_rejected(self):
        (self.directory/'tasks.jsonl').write_text(json.dumps({'task_id':g.RECOVERY_TASK_IDS[0],'status':'pending','params':{}})+'\n')
        with self.assertRaisesRegex(ValueError,'Task_EOF_absence'):self.call()

    def test_11_pending_or_projected_fixed_canonical_rows_rejected(self):
        for projected in (None,'SYNTHETIC'):
            with self.subTest(projected=projected):
                with sqlite3.connect(self.db) as c:
                    c.execute('DELETE FROM outbox');c.execute('DELETE FROM commits')
                    c.execute('INSERT INTO commits VALUES(?,?)',(1,'a'*64))
                    c.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?)',('SYNTHETIC',1,0,str(self.directory/'tasks.jsonl'),json.dumps({'task_id':g.RECOVERY_TASK_IDS[1]}),projected))
                if projected is None:
                    with self.assertRaisesRegex(ValueError,'projection_pending'):self.call()
                else:
                    (self.directory/'tasks.jsonl').write_text(json.dumps({'task_id':g.RECOVERY_TASK_IDS[1],'status':'running','params':{}})+'\n')
                    with self.assertRaisesRegex(ValueError,'Task_EOF_absence'):self.call()

    def test_12_projected_Task_delta_rejected_even_without_append(self):
        def changed():
            with sqlite3.connect(self.db) as c:
                c.execute('INSERT INTO commits VALUES(?,?)',(1,'a'*64))
                c.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?)',('SYNTHETIC',1,0,str(self.directory/'tasks.jsonl'),json.dumps({'task_id':g.RECOVERY_TASK_IDS[2]}),'SYNTHETIC'))
        self.after_fold=changed
        with self.assertRaisesRegex(ValueError,'frontier_pending_changed'):self.call()

    def test_13_SQL_fault_is_NOT_absence(self):
        with sqlite3.connect(self.db) as c:c.execute('DROP TABLE outbox')
        with self.assertRaises(sqlite3.OperationalError):self.call()
        self.assertEqual(self.reader.MAX_LEDGER_SCAN_SECONDS,2.0)

    def test_14_changed_current_node_rejected(self):
        first=node();second=dict(first,current_claim_id='SYNTHETIC-newer-claim')
        with patch.object(g,'runtime_resources',side_effect=[first,second]),self.assertRaisesRegex(ValueError,'same_current_node_changed'):
            self.call()

    def test_22_old_completed_then_retirement_marker_still_rejected(self):
        rows=[{'task_id':g.RECOVERY_TASK_IDS[0],'status':'completed','params':{}},
            {'task_id':g.RECOVERY_TASK_IDS[0],'event':'task_retired'}]
        (self.directory/'tasks.jsonl').write_text(''.join(json.dumps(v)+'\n' for v in rows))
        with self.assertRaisesRegex(ValueError,'Task_EOF_absence'):self.call()

    def test_23_retirement_marker_only_remains_UNKNOWN_and_rejected(self):
        (self.directory/'tasks.jsonl').write_text(json.dumps({'task_id':g.RECOVERY_TASK_IDS[2],'event':'task_retired'})+'\n')
        with self.assertRaisesRegex(ValueError,'Task_EOF_absence'):self.call()

    def test_24_unrelated_canonical_nonTask_delta_allowed(self):
        def unrelated():
            with sqlite3.connect(self.db) as c:
                c.execute('INSERT INTO commits VALUES(?,?)',(1,'a'*64))
                c.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?)',('SYNTHETIC',1,0,str(self.directory/'unrelated.jsonl'),'{}','SYNTHETIC'))
        self.after_fold=unrelated
        result=self.call();self.assertFalse(result['original_PK_delta_reply']['task_delta_present'])


class RetirementTransaction(unittest.TestCase):
    """Real local create-only/HMAC/CAS, synthetic authority boundary fixtures."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='qf-k-CAS-SYNTHETIC-only-')
        self.root=Path(self.temp.name).resolve();(self.root/'14_ledgers').mkdir();(self.root/'09_configs').mkdir()
        self.before=registry();self.after=g.published_k_retired_registry(self.before,g.PUBLISHED_OLD_ACTIVE)
        self.registry=self.root/g.REGISTRY;self.registry.write_bytes(g.encoded(self.before))
        self.scope_ref={'path':'SYNTHETIC-new-scope.json','sha256':'e'*64}
        self.scope={'revocation_generation':13}
        self.first=dict(epoch=1,policy_id='economic-loop-c01-finite-det-SYNTHETIC-knew-e1')
        self.plan={'epochs':[self.first]}
        self.decision={'decided_at':'2026-01-01T00:00:00Z','old_revocation':{'path':g.PUBLISHED_OLD_BASE+'/revocation.json','sha256':'a'*64}}
        self.history=dict(old_plan={},old_scope={},old_revoke={'at_utc':'2026-01-01T00:00:00Z'},
            old_program={'SYNTHETIC':True},revoked_registry=self.before)
        self.recovery=dict(self.history,decision_ref={'path':'SYNTHETIC-Main.json','sha256':'b'*64},
            decision=self.decision,task_id=g.RECOVERY_TASK_IDS[0],new_scope=self.scope_ref,
            old_grant_ref=g.PUBLISHED_OLD_GRANT,old_policy_ref=g.PUBLISHED_OLD_POLICY,
            disposition=g.PUBLISHED_DISPOSITION,published_k_v1=True,retired_registry=self.after,plan=self.plan)
        self.first.update(not_before='2099-01-01T00:00:00Z')
        (self.root/g.policy_dir(self.first)).mkdir(parents=True)
        self.cas_count=0;self.cut_count=0;self.fail_before=False;self.fail_after=False
        def frozen(path,raw):
            path=Path(path)
            if path.exists():
                if path.read_bytes()!=raw:raise ValueError('SYNTHETIC-frozen-drift')
            else:
                with path.open('xb') as f:f.write(raw)
        def cas(path,before,after):
            self.cas_count+=1
            if self.fail_before:
                self.fail_before=False;raise RuntimeError('SYNTHETIC-crash-before-CAS')
            self.assertEqual(path.read_bytes(),before);path.write_bytes(after)
            if self.fail_after:
                self.fail_after=False;raise RuntimeError('SYNTHETIC-crash-after-CAS')
        @contextmanager
        def lock(path):yield
        supply=ModuleType('research_development_supply');supply.lock=lock;supply.frozen=frozen;supply.replace_checked=cas
        def cut(*a,**kw):
            self.cut_count+=1
            return dict(task_id=g.RECOVERY_TASK_IDS[0],fixed_task_ids=list(g.RECOVERY_TASK_IDS),
                at_utc='2026-01-01T00:00:01Z',actual_worker_seconds=None,no_refund=True,
                local_Windows_outbox_file_read=False,legal_execution_proof=g.published_k_no_legal_execution(node()),
                accepted_result_scope='SOURCE_INFERRED_f065_atomic_Task_lifecycle_and_valid_claim',
                full_outbox_history_scan=False,whole_database_read=False)
        self.patches=[patch.dict(sys.modules,{'research_development_supply':supply}),
            patch.object(g,'delegation',return_value=(self.scope_ref,self.scope)),
            patch.object(g,'issuer_process',return_value=None),
            patch.object(g,'published_k_decision',return_value=(self.recovery['decision_ref'],self.decision,self.plan)),
            patch.object(g,'published_k_original_history',return_value=self.history),
            patch.object(g,'published_k_authority',return_value=self.recovery),
            patch.object(g,'obj',return_value={'SYNTHETIC_POLICY':True}),
            patch.object(g,'key',return_value=b'SYNTHETIC-NOT-A-PRODUCTION-KEY-32'),
            patch.object(g,'validate_catalog',return_value=None),patch.object(g,'spent_paths',return_value=[]),
            patch.object(g,'published_k_unmaterialized_cut',side_effect=cut)]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def test_15_prepare_and_repeat_no_second_CAS_or_reservation(self):
        first=g.prepare_k_published_recovery(self.root);second=g.prepare_k_published_recovery(self.root)
        self.assertEqual(self.cas_count,1);self.assertFalse(first['replay']);self.assertTrue(second['replay'])
        self.assertFalse(first['new_grant']);self.assertEqual(first['new_reserved_executions'],0)
        self.assertFalse(first['task_write']);self.assertFalse(first['outbox_write'])
        self.assertEqual(json.loads(self.registry.read_bytes()),self.after)

    def test_16_interrupt_before_CAS_preserves_record_and_reconciles(self):
        self.fail_before=True
        with self.assertRaisesRegex(RuntimeError,'before-CAS'):g.prepare_k_published_recovery(self.root)
        self.assertEqual(json.loads(self.registry.read_bytes()),self.before)
        result=g.prepare_k_published_recovery(self.root)
        self.assertFalse(result['replay']);self.assertEqual(self.cas_count,2)
        self.assertEqual(json.loads(self.registry.read_bytes()),self.after)

    def test_17_interrupt_after_CAS_does_not_repeat_CAS(self):
        self.fail_after=True
        with self.assertRaisesRegex(RuntimeError,'after-CAS'):g.prepare_k_published_recovery(self.root)
        result=g.prepare_k_published_recovery(self.root)
        self.assertTrue(result['replay']);self.assertEqual(self.cas_count,1)

    def test_18_foreign_registry_never_overwritten(self):
        foreign=dict(self.before,unrelated='SYNTHETIC-newer-writer')
        self.registry.write_bytes(g.encoded(foreign))
        with self.assertRaisesRegex(ValueError,'foreign_registry'):g.prepare_k_published_recovery(self.root)
        self.assertEqual(self.cas_count,0);self.assertEqual(json.loads(self.registry.read_bytes()),foreign)

    def test_19_wrong_HMAC_blocks_replay(self):
        g.prepare_k_published_recovery(self.root)
        path=self.root/g.policy_dir(self.first)/'published-k-retirement.json'
        v=json.loads(path.read_bytes());v['signature']='0'*64;path.write_bytes(g.encoded(v))
        with self.assertRaisesRegex(ValueError,'HMAC'):g.prepare_k_published_recovery(self.root)
        self.assertEqual(self.cas_count,1)

    def test_20_new_grant_or_spend_blocks_prepare(self):
        path=self.root/g.policy_dir(self.first)/'issued-grant.json';path.write_text('SYNTHETIC-existing')
        with self.assertRaisesRegex(ValueError,'before_new_issue_or_spend'):g.prepare_k_published_recovery(self.root)
        self.assertEqual(self.cas_count,0)


class TypedExpiredObserve(unittest.TestCase):
    """Exercise the complete original activate_next with only authority mocks."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='qf-k-observe-SYNTHETIC-only-')
        self.root=Path(self.temp.name).resolve();(self.root/'09_configs').mkdir()
        self.before=registry();self.before=g.published_k_retired_registry(self.before,g.PUBLISHED_OLD_ACTIVE)
        self.policy=dict(epoch=1,policy_id='economic-loop-c01-finite-det-SYNTHETIC-observe-e1',
            predecessor=g.PUBLISHED_OLD_POLICY,delegation={'path':'SYNTHETIC-scope','sha256':'a'*64},
            catalog=[{'program':{'path':'SYNTHETIC-template','sha256':'b'*64}}])
        self.current=copy.deepcopy(self.before);self.current['development_supply']['path']='SYNTHETIC-new-policy'
        (self.root/g.REGISTRY).write_bytes(g.encoded(self.current))
        (self.root/g.policy_dir(self.policy)/'requests/001').mkdir(parents=True)
        self.oldprogram={'program_id':'SYNTHETIC-OLD-EXPIRED'}
        self.template={'program_id':'SYNTHETIC-NEW','enabled':False,'registered':False}
        self.plan=dict(registry_before=g.encoded(self.before).decode(),grant={'path':'SYNTHETIC-grant','sha256':'c'*64},
            receipt={'policy':{'path':'SYNTHETIC-policy','sha256':'d'*64}})
        self.recovery=dict(published_k_v1=True,old_program=self.oldprogram,
            decision_ref={'path':'SYNTHETIC-Main','sha256':'e'*64})
        self.controller=ModuleType('research_program_controller')
        from unittest.mock import Mock
        self.controller.program_runtime=Mock(side_effect=ValueError('program_expired'))
        self.controller.validate_program=Mock(return_value=True)
        def frozen(path,raw):
            with path.open('xb') as f:f.write(raw)
        def replace(path,before,after):
            self.assertEqual(path.read_bytes(),before);path.write_bytes(after)
        supply=ModuleType('research_development_supply');supply.frozen=frozen;supply.replace_checked=replace
        def obj(root,ref,*args):
            if ref==g.PUBLISHED_OLD_ACTIVE:return copy.deepcopy(self.oldprogram)
            if ref==g.PUBLISHED_OLD_POLICY:return {'SYNTHETIC_OLD_POLICY':True}
            return copy.deepcopy(self.template)
        self.patches=[patch.dict(sys.modules,{'research_program_controller':self.controller,'research_development_supply':supply}),
            patch.object(g,'recover_visible',return_value=False),patch.object(g,'verify_policy',return_value=self.plan),
            patch.object(g,'delegation',return_value=({}, {'max_total_executions':6})),patch.object(g,'obj',side_effect=obj),
            patch.object(g,'published_k_authority',return_value=self.recovery),
            patch.object(g,'published_k_recovery_proof',return_value={'SYNTHETIC_cut':True}),
            patch.object(g,'published_k_retirement_record',return_value={'SYNTHETIC_retirement':True}),
            patch.object(g,'validate_catalog',return_value=None),patch.object(g,'runtime_resources',return_value=node()),
            patch.object(g,'publication_preview',return_value={'SYNTHETIC_PREVIEW_ONLY':True}),patch.object(g,'validate_policy',return_value=None)]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def test_25_retired_k_complete_observe_typed_forward_not_Controller_success(self):
        g.activate_next(self.root,self.policy,self.current)
        self.controller.program_runtime.assert_not_called()
        tx=json.loads((self.root/g.policy_dir(self.policy)/'requests/001/publication.json').read_bytes())
        self.assertEqual(tx['prior_result_state']['status'],'EXPIRED_PUBLISHED_UNMATERIALIZED_NO_REFUND')
        self.assertIs(tx['prior_result_state']['economic_acceptance'],False)
        self.assertIsNone(tx['prior_result_state']['actual_worker_seconds'])
        self.assertEqual(tx['consumed_evidence'],{});self.assertFalse(tx['economic_acceptance'])
        self.assertFalse(tx['task_write'])
        actual=json.loads((self.root/g.REGISTRY).read_bytes())
        self.assertEqual(sum(bool(r.get('enabled')) for r in actual['programs']),1)

    def test_26_other_empty_program_scope_is_not_authority(self):
        with patch.object(g,'delegation',return_value=({}, {'max_total_executions':5})):
            with self.assertRaisesRegex(ValueError,'one_program_owner'):g.activate_next(self.root,self.policy,self.current)
        self.assertFalse((self.root/g.policy_dir(self.policy)/'requests/001/publication.json').exists())

    def test_27_normal_program_still_uses_unchanged_Controller(self):
        current=copy.deepcopy(self.current)
        current['programs'][0]['enabled']=True
        with self.assertRaisesRegex(ValueError,'program_expired'):g.activate_next(self.root,self.policy,current)
        self.controller.program_runtime.assert_called_once()

    def test_28_missing_or_wrong_typed_retirement_proof_never_publishes(self):
        with patch.object(g,'published_k_retirement_record',side_effect=ValueError('SYNTHETIC-missing-retirement')):
            with self.assertRaisesRegex(ValueError,'missing-retirement'):g.activate_next(self.root,self.policy,self.current)
        self.assertFalse((self.root/g.policy_dir(self.policy)/'requests/001/publication.json').exists())
        wrong=dict(self.recovery,old_program={'SYNTHETIC_WRONG_PROGRAM':True})
        with patch.object(g,'published_k_authority',return_value=wrong):
            with self.assertRaisesRegex(ValueError,'exact_retired_program'):g.activate_next(self.root,self.policy,self.current)
        self.assertFalse((self.root/g.policy_dir(self.policy)/'requests/001/publication.json').exists())


if __name__=='__main__':
    unittest.main(verbosity=2)
