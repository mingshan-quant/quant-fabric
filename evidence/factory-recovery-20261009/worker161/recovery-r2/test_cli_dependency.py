"""Actual-source AST extraction; inert sinks prove the dedup/lock boundary."""
import ast
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]/'r72-research-continuation-20261002/main-docs'

def functions(path,names,scope):
    raw=path.read_bytes()
    tree=ast.parse(raw)
    selected=[node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in names]
    assert {node.name for node in selected}==set(names)
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(path),'exec'),scope)
    return hashlib.sha256(raw).hexdigest()

class CLIDependencyTests(unittest.TestCase):
    def test_maintenance_guard_does_not_acquire_research_lock(self):
        calls=[]
        scope={'contextmanager':contextmanager,'ROOT':HERE,'SCHEMA':'test',
               'fcntl':SimpleNamespace(LOCK_EX=2,flock=lambda *a:calls.append(a))}
        functions(REPO/'runtime/hub/research_program_controller.py',['admission_guard'],scope)
        with scope['admission_guard']([{'task_type':'worker_system_observability','params':{}}],HERE):
            self.assertEqual(calls,[])
        self.assertEqual(calls,[])

    def test_stale_projection_other_writer_is_not_atomic_task_id_dedup(self):
        writes=[];sequence=[]
        def normalized(raw,*args):
            sequence.append(1)
            return dict(raw,status='pending',created_at='fixture-'+str(len(sequence)))
        def submit(*args,**kwargs):
            writes.append((args,kwargs))
            return {'commit_seq':len(writes),'command_type':'task_ingestion'}
        scope={'ROOT':HERE,'TASKS':HERE/'fixture-tasks.jsonl',
               'latest_status_by_id':lambda:{},'normalize_task':normalized,
               'sha_obj':lambda d:hashlib.sha256(json.dumps(d,sort_keys=True).encode()).hexdigest(),
               'json':json,'v8_submit_command':submit,'now':lambda:'fixture-time',
               'post_write_confirm':lambda ids:[{'task_id':t,'ok':False} for t in ids],
               'append_jsonl':lambda *a:None,'MANIFEST':HERE/'unused'}
        digest=functions(REPO/'runtime/hub/safe_task_ingestion.py',['_ingest_tasks_locked'],scope)
        self.assertEqual(digest,'da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65')
        capacity=SimpleNamespace(current_policy=lambda *a,**kw:{'admission_allowed':True})
        task={'task_id':'fixture-fixed008','task_type':'worker_system_observability','params':{}}
        with patch.dict(sys.modules,{'capacity_guard':capacity}):
            first=scope['_ingest_tasks_locked']([task],dry_run=False,write_evidence=False)
            second=scope['_ingest_tasks_locked']([task],dry_run=False,write_evidence=False)
        self.assertEqual(len(writes),2)
        self.assertNotEqual(writes[0][0][0],writes[1][0][0])
        self.assertTrue(first['manifest']['post_write_confirmation_errors'])
        self.assertTrue(second['manifest']['post_write_confirmation_errors'])
        # No actual ledger or API is involved. This specifically disproves
        # universal task-id atomicity, not Main's shared-lock one-shot protocol.

if __name__=='__main__':
    unittest.main()
