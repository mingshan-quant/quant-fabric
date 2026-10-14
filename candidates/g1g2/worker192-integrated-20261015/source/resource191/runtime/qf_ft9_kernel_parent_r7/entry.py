"""Exact new FT9 branch of the original structured-backtest callsite.

FT8 and unsupported old FT9 CLI stay on their original routes. This entry is a
consumer of an original authenticated grant and STARTED numeric D window, never
an issuer/first-adopt/diagnostic path. It returns development computation evidence,
not OOS/capital or economic approval.
"""
import ast
from copy import deepcopy
import hashlib
import importlib
from pathlib import Path
import sys
import types
from . import model,parent
from .kernel_r6 import qf_ft9_finite_plan_r5 as finite

SELECTOR='typed-FT9-finite-backtesting-memory-r5'
COST_SHA='bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603'
LEGACY_SHA='bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b'
CALLSITE_SOURCE_SHA='ac79c4086aadbaa32894dcc5b3ad499c277a789f2836cad0be1ffaa2807b39c3'
PROFILE={'freqtrade_version':'2026.9','source_commit':'1f394eaebc2f46a83d26971388628707802f8602',
 'trade_model_sha256':'0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6',
 'exchange_sha256':'d37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb',
 'backtesting_sha256':'1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1',
 'schema':'qf_native_execution_contract_v3','cashflow_schema':'cashflow_evidence_v2',
 'freqtradebot_sha256':'74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}

def actual_callsite(worker):
    from qf_typed_resource_heartbeat_r1 import custody
    c=custody();c.qualified_client(worker)  # Actual Worker physical SHA and transport ABI.
    module=sys.modules[type(worker).__module__];path=Path(module.__file__)
    raw=path.read_bytes();model.need(len(raw)<=1048576 and hashlib.sha256(raw).hexdigest()==worker._runtime_source_hash,'WORKER_SOURCE')
    tree=ast.parse(raw);klass=next(n for n in tree.body if type(n) is ast.ClassDef and n.name=='LocalWorker')
    declaration=next(n for n in klass.body if type(n) is ast.FunctionDef and n.name=='_run_structured_backtest')
    method_raw=b''.join(raw.splitlines(keepends=True)[declaration.lineno-1:declaration.end_lineno])
    model.need(hashlib.sha256(method_raw).hexdigest()==CALLSITE_SOURCE_SHA,'ACTUAL_KERNEL_CALLSITE')
    compiled=compile(raw,str(path),'exec',dont_inherit=True)
    from qf_typed_engine_r1.source import nested
    bound=worker._run_structured_backtest
    model.need(type(bound) is types.MethodType and bound.__self__ is worker and bound.__func__ is vars(type(worker)).get('_run_structured_backtest') and
      bound.__func__.__globals__ is vars(module) and c.code_shape(bound.__func__.__code__)==c.code_shape(nested(compiled,'LocalWorker','_run_structured_backtest')),'ACTUAL_KERNEL_BOUND_METHOD')
    return True

def validate_request(worker,io,task):
 from qf_typed_engine_r1.source import read_source,checked_function
 from qf_typed_migration_r2 import contract,validation,loaded
 loaded.module(sys.modules[__name__]);actual_callsite(worker)
 p=task.get('params');model.input_bound(p)
 model.need(type(p) is dict and p.get('D_ft_child_export')==SELECTOR and worker._research_d_io is io and io.worker is worker,'SOURCE_SELECTED_IO')
 contract.validate_envelope(task,'freqtrade-2026.9-staged-v1',PROFILE,validation.filename)
 finite.strategy_source(p)
 cost=importlib.import_module('qf_native_cashflow_v2');legacy=importlib.import_module('qf_research_cashflow')
 read_source(cost.__file__,COST_SHA);read_source(legacy.__file__,LEGACY_SHA)
 model.need(cost.legacy is legacy and cost.PROFILE=={k:v for k,v in PROFILE.items() if k not in ('schema','cashflow_schema','freqtradebot_sha256')},'COST_ORIGINAL_PROFILE')
 for name in ('_text','_integer','_num','_number','_validate_tree'):checked_function(legacy,LEGACY_SHA,name)
 checked_function(cost,COST_SHA,'_contract')(p)
 model.need(p['cashflow_evidence_contract']['max_trades']<=1000,'FINITE_TRADES')
 parent.modules()
 return True

def execute(worker,task_id,params):
 from qf_typed_migration_r2 import io as typed,finite_execution,loaded
 actual=getattr(worker,'_research_d_io',None)
 model.need(type(actual) is typed.TypedResearchDIO and actual.worker is worker and actual._task is not None and
  actual._task['task_id']==task_id and actual._task['params']==params and actual.active is not None,'ORIGINAL_ACTIVE_TASK')
 task=deepcopy(actual._task);validate_request(worker,actual,task)
 model.need(type(actual._typed_window) is finite_execution.Window,'ORIGINAL_FINITE_WINDOW')
 loaded.instance(actual._typed_window,finite_execution,'Window');actual._typed_window.budget_check()
 result=parent.run(parent.prepare(worker,task))
 # Preserve the complete capsule and both real owned process receipts. The
 # original outbox/ACK consumer must retain these fields; no permissive legacy
 # finalizer can create confirmation for the new branch.
 response=dict(schema='typed_FT9_source_owned_development_return_r7',task_id=task_id,
  result_status='success',status_ok=True,engine_started=True,research_only=True,
  D_FT9_kernel=result,economic_outcome=False,execution_eligible=False,
  refund=False,automatic_retry=False,old_charge_released=False,
  limitation='COMPUTATION_CAPTURE_AND_ORIGINAL_V3_RECOMPUTATION_ONLY_NOT_OOS_OR_CAPITAL_ACCEPTANCE')

 # Original finite ACK metadata contract is 512KiB per record.
 model.need(len(model.encoded(response))<=256*1024,'ORIGINAL_RESULT_ACK_RECORD_BOUND')
 return response
