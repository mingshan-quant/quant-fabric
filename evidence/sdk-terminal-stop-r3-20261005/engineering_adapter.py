"""Candidate finite engineering consumption in the EXISTING canonical kernel.

No signer/scheduler/economic allocator. Registry and source-pinned executor are
original authority boundaries. Provider enforcement must be implemented by the
verified runtime executor; plain CLI/config cannot substitute for that interface.
"""
import hashlib
import importlib.util
import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

KERNEL_SHA = '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
CAPTURE_SHA = '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
BUSY = {'CLAIMED', 'DISPATCH_REQUESTED', 'UNKNOWN'}


def need(ok, why):
    if not ok:
        raise ValueError('engineering_adapter:' + why)


def encoded(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def sha(data): return hashlib.sha256(data).hexdigest()


def time(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    need(t.tzinfo is not None, 'timezone'); return t


def amount(value):
    need(type(value) is str, 'money_decimal_string')
    d = Decimal(value); need(d.is_finite() and d >= 0, 'finite_money'); return d


def capture_authorization(record):
    return 'engineering-grant:' + record['grant_ref']['sha256'] + ':' + record['acceptance_ref']['sha256']


def read(root, ref, prefix='04_reports'):
    need(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'ref_shape')
    p = Path(ref['path']); need(not p.is_absolute() and '..' not in p.parts, 'ref_relative')
    p = (root/p).resolve()
    need(p.is_relative_to(root) and p.is_relative_to((root/prefix).resolve()), 'ref_location')
    b = p.read_bytes(); need(len(b) <= 262144 and sha(b) == ref['sha256'], 'ref_pin')
    def unique(items):
        v = {}
        for k, x in items:
            need(k not in v, 'duplicate_key'); v[k] = x
        return v
    v = json.loads(b, object_pairs_hook=unique, parse_constant=lambda _: need(False, 'nonfinite_json'))
    need(type(v) is dict, 'object'); return v


def events(conn):
    rows = conn.execute("SELECT c.payload_json FROM commands c JOIN commits m USING(command_id) WHERE c.command_type='engineering_native_v1' ORDER BY m.commit_seq").fetchall()
    need(len(rows) <= 4096, 'bounded_history')
    return [json.loads(r[0])['metadata'] for r in rows]


def latest(history, work):
    return next((v for v in reversed(history) if v['work'] == work), None)


class Adapter:
    def __init__(self, root, registry, kernel, capture, executor=None):
        self.root = Path(root).resolve()
        # Consume already registered decisions. Registry.refresh writes discovery
        # and state files; existing notifier owns that operation, not this entry.
        if all(hasattr(registry,k) for k in ('read_jsonl','project','LEDGER')):
            self.registry = SimpleNamespace(
                root_sha256=registry.root_sha256,
                acceptance_contract_errors=registry.acceptance_contract_errors,
                refresh=lambda: registry.project(registry.read_jsonl(registry.LEDGER),0))
        else:
            self.registry = registry  # Explicit isolated test authority double.
        self.kernel, self.capture, self.executor = kernel, capture, executor

    def history(self):
        db = self.root/'14_ledgers'/self.kernel.DB_NAME
        if not db.exists(): return []
        with sqlite3.connect('file:' + str(db) + '?mode=ro', uri=True) as c: return events(c)

    def publish(self, ident, record, guard=None):
        # Original journal/outbox/projection transaction; no second tables/queues.
        return self.kernel.submit_command(ident, 'engineering_native_v1',
            [(self.root/'14_ledgers/tasks.jsonl', {'task_id': record['task_id'],
              'task_type': 'hub_native_engineering_v1', 'target_node': 'cloud-hub-01',
              'status': record['phase'], 'engineering_native': record})],
            root=self.root, metadata=record, precommit_check=guard)

    def resource(self, request_ref, grant_ref, acceptance_ref, now, fresh):
        # Generic kernel metadata is not an adopted financial authority.
        # No caller-supplied flag, record, signature or balance opens this gate.
        need(not fresh, 'FINANCIAL_ADMISSION_HELD_NO_ADOPTED_AUTHORITY_BACKEND')
        request = read(self.root, request_ref); grant = read(self.root, grant_ref)
        sig = read(self.root, acceptance_ref, '15_hub_acceptance')
        need(not self.registry.acceptance_contract_errors(sig), 'real_signature_contract')
        manifest = (self.root/grant_ref['path']).resolve()
        root_sha = self.registry.root_sha256()
        need(sig['manifest_sha256'] == grant_ref['sha256'] and Path(sig['manifest_path']) == manifest
             and sig['active_root_sha256'] == root_sha, 'current_signed_grant')
        need(any(r.get('canonical_accepted') is True and r.get('source') == 'signed_hub_acceptance_v3'
             and r.get('acceptance_evidence_sha256') == acceptance_ref['sha256']
             and Path(r.get('acceptance_evidence_path', '')) == (self.root/acceptance_ref['path']).resolve()
             and r.get('manifest_sha256') == grant_ref['sha256'] and Path(r.get('manifest_path', '')) == manifest
             and r.get('active_root_sha256') == root_sha for r in self.registry.refresh().get('canonical_accepted', [])), 'real_registry_grant')
        need(grant['schema'] in ('quant-fabric/engineering-native-resource/1','quant-fabric/engineering-native-resource/2')
             and grant['issuer'] == 'cloud-hub-01 / Hermes' and grant['purpose'] == 'ENGINEERING_NATIVE_ONLY'
             and grant['request'] == request_ref and grant['economic_execution'] is False
             and grant['automatic_retry'] is False, 'engineering_scope')
        need(request['schema'] == 'quant-fabric/engineering-native-request/1'
             and request['economic_execution'] is False, 'request_scope')
        need(grant_ref != request['target_manifest'] and grant_ref['sha256'] != request['target_manifest']['sha256'],
             'resource_distinct_from_review_target')
        need(time(grant['not_before']) < time(grant['expires_at']), 'resource_window')
        if fresh: need(time(grant['not_before']) <= now < time(grant['expires_at']), 'expired_resource')
        cap = grant['limits']
        need(type(cap['maximum_calls']) is int and cap['maximum_calls'] == 1
             and type(cap['parallel']) is int and cap['parallel'] == 1
             and type(cap['maximum_tool_calls']) is int and cap['maximum_tool_calls'] == 0
             and type(cap['seconds']) is int and 0 < cap['seconds'] <= 150
             and type(cap['output_tokens']) is int and 0 < cap['output_tokens'] <= 8192
             and all(type(cap[k]) is str and cap[k] for k in ('provider','model','currency')), 'finite_limits')
        amount(cap['maximum_cost'])
        if grant['schema'] == 'quant-fabric/engineering-native-resource/2':
            funding_path=Path(__file__).with_name('funding_contract.py')
            need(sha(funding_path.read_bytes())=='3e0350d02fa0693a535e99f0011a0da84e283534e5cce9850f8abb23fab79bb8','funding_source_pin')
            spec=importlib.util.spec_from_file_location('_pinned_funding_contract',funding_path)
            funding_contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(funding_contract)
            allocation = funding_contract.validate(self,request_ref,grant,now,fresh)
            initial = allocation['purpose'] == 'INITIAL_GOVERNANCE_ONLY'
            need(initial == (request.get('purpose') == 'INITIAL_GOVERNANCE_ONLY'),'initial_scope_binding')
        else:
            # Historical v1 remains readable/recoverable, but cannot start new
            # spending without the explicit upstream financial contract.
            need(not fresh,'legacy_v1_no_new_spending')
            initial = False
        if not initial:
            decision = read(self.root, grant['governance_decision'])
            gov = read(self.root, grant['governance_capture'])
            need(decision['schema'] == 'quant-fabric/hermes-engineering-decision/1'
                 and decision['verdict'] == 'AUTHORIZE_ENGINEERING_NATIVE'
                 and decision['request'] == request_ref and decision['limits'] == cap
                 and decision['active_root_sha256'] == root_sha
                 and decision['native_run_id'] == gov['binding']['run_id']
                 and decision['native_result_sha256'] == gov['result_slice']['sha256'], 'actual_decision_binding')
            self.normal(gov)
            self.terminal(grant['governance_capture'],gov)
        # Real canonical acceptance authenticates the grant and pinned original
        # decision/capture references; output alone never activates this resource.
        need(sha(Path(self.kernel.__file__).read_bytes()) == KERNEL_SHA
             and sha(Path(self.capture.__file__).read_bytes()) == CAPTURE_SHA, 'original_backend_pins')
        need(request['target_manifest']['path'].startswith('04_reports/'), 'target_location')
        read(self.root, request['target_manifest'])
        data = (self.root/request['prompt']['path']).resolve().read_bytes()
        need((self.root/request['prompt']['path']).resolve().is_relative_to(self.root/'04_reports')
             and sha(data) == request['prompt']['sha256'] and len(data) <= 27000, 'prompt_pin_limit')
        data.decode('utf-8')
        argv = request['native_argv']
        need(type(argv) is list and 2 <= len(argv) <= 128 and all(type(x) is str for x in argv)
             and len(encoded(argv)) <= 27000
             and sum(len(x.encode('utf-16-le'))//2+1 for x in argv) <= 30000, 'argv_limit')
        work = sha(encoded({'target_sha256': request['target_manifest']['sha256']}))
        # Canonical decision identity, not Builder's resource/task ID or copy path.
        pool = (sha(encoded({'upper_resource_id':allocation['upper_resource_id']})) if grant['schema'].endswith('/2')
                else sha(encoded({k: gov['binding'][k] for k in ('task_id','source_id','run_id')})))
        return request, grant, data, work, pool

    @staticmethod
    def normal(receipt):
        need(receipt.get('schema') == 'native-run/v1'
             and receipt.get('authority') == 'capture_only_not_acceptance','original_capture_contract')
        e = receipt['execution']
        need(e.get('origin') == 'observed_process' and e.get('reason') == 'exited'
             and type(e.get('native_exit_code')) is int and e['native_exit_code'] == 0
             and e.get('raw_complete') is True and receipt.get('result_available') is True, 'normal_native_capture')

    def terminal(self, receipt_ref, receipt):
        """Verify actual hashed final native event, not wrapper exit or flags.

        The reviewed executor preserves SDK completed/failed/turn reason and
        the observed provider finish_reason in this final captured event. Missing
        facts fail closed; status=success and failed=false alone are insufficient.
        """
        part=receipt['result_slice']
        need(type(part) is dict and type(part.get('file')) is str
             and Path(part['file']).name == part['file'], 'native_terminal_slice')
        parent=(self.root/receipt_ref['path']).resolve().parent
        path=(parent/part['file']).resolve()
        need(path.parent == parent and path.is_relative_to(self.root/'04_reports'), 'native_terminal_location')
        data=path.read_bytes()
        need(len(data)<=262144 and len(data)==part['bytes'] and sha(data)==part['sha256'], 'native_terminal_pin')
        value=json.loads(data)
        need(type(value) is dict and value.get('completed') is True
             and value.get('failed') is False and value.get('finish_reason') == 'stop'
             and value.get('turn_exit_reason') in ('completed','end_turn','stop','text_response(finish_reason=stop)'), 'sdk_terminal_incomplete_or_unknown')
        return value

    def admit(self, request_ref, grant_ref, acceptance_ref, now=None):
        now = now or datetime.now(timezone.utc)
        need(sha(Path(self.kernel.__file__).read_bytes()) == KERNEL_SHA,'original_backend_pins')
        try:
            request, grant, data, work, pool = self.resource(request_ref, grant_ref, acceptance_ref, now, True)
            self.executor_preflight(request,grant)
        except (ValueError, KeyError, OSError, TypeError, ArithmeticError) as exc:
            reason = str(exc) if str(exc).startswith('engineering_adapter:') else type(exc).__name__
            refusal = {'schema':'quant-fabric/engineering-admission-refusal/1',
                       'request':request_ref,'grant':grant_ref,'reason':reason,
                       'claimed':False,'native_started':False,'resource_consumed':False}
            self.kernel.submit_command('engineering-refusal:'+sha(encoded(refusal)),
                'engineering_native_refusal_v1',[(self.root/'14_ledgers/results.jsonl',refusal)],root=self.root,metadata=refusal)
            raise
        prior = latest(self.history(), work)
        if prior:
            need(prior['request_ref'] == request_ref and prior['pool'] == pool, 'duplicate_conflict')
            return prior
        record = {'work':work,'pool':pool,'phase':'CLAIMED','task_id':request['task_id'],
                  'source_id':request['source_id'],'request_ref':request_ref,'grant_ref':grant_ref,
                  'acceptance_ref':acceptance_ref,'claimed_at':now.isoformat(),
                  'native_review_id':'engineering-' + work[:40], 'provider_calls':0,'reserved_cost':'0',
                  'actual_cost':None,'actual_cost_status':'UNKNOWN'}
        def guard(c):
            h = events(c)
            need(not any(v['pool'] == pool for v in h), 'resource_spent_no_refill')
            need(latest(h, work) is None, 'global_duplicate')
            states = {v['work']:v['phase'] for v in h}
            need(not any(x in BUSY for x in states.values()), 'global_parallel_or_unknown_fence')
            self.resource(request_ref, grant_ref, acceptance_ref, datetime.now(timezone.utc), True)
        self.publish('engineering-claim:' + work, record, guard)
        return record

    def executor_preflight(self, request, grant):
        executor=self.executor
        need(executor is not None,'verified_provider_executor_missing')
        ref=grant['executor_source'];path=(self.root/ref['path']).resolve()
        need(path.is_relative_to(self.root) and path==Path(executor.__file__).resolve()
             and sha(path.read_bytes())==ref['sha256'],'executor_source_pin')
        need(all(callable(getattr(executor,k,None)) for k in ('preflight','run_captured','capture_path')),'provider_executor_interface')
        observed=executor.preflight(request,grant)
        need(observed=={'version':'0.21.5','method':'PROVIDER_BOUNDARY_INTERCEPTION','limits':grant['limits']},'provider_enforcement_not_observed')
        return executor

    def outbound(self, work, provider, model, currency, maximum_charge):
        record = latest(self.history(), work); need(record and record['phase'] == 'DISPATCH_REQUESTED', 'provider_phase')
        need(record['provider_calls'] == 0, 'provider_call_already_spent')
        _, grant, _, _, _ = self.resource(record['request_ref'], record['grant_ref'], record['acceptance_ref'], datetime.now(timezone.utc), True)
        cap = grant['limits']
        need((provider,model,currency) == tuple(cap[k] for k in ('provider','model','currency'))
             and amount(maximum_charge) <= amount(cap['maximum_cost']), 'provider_cost_bound')
        new = dict(record, provider_calls=1, reserved_cost=maximum_charge)
        def guard(c):
            prior = latest(events(c), work)
            need(prior == record and prior['provider_calls'] == 0, 'provider_call_already_spent_or_cas')
            self.resource(record['request_ref'], record['grant_ref'], record['acceptance_ref'], datetime.now(timezone.utc), True)
        committed = self.publish('engineering-outbound:' + work, new, guard)
        need(committed['idempotent'] is False, 'provider_duplicate_transaction')
        return new

    def start(self, work):
        record = latest(self.history(), work); need(record is not None, 'claim_missing')
        if record['phase'] != 'CLAIMED': return record  # Never re-execute uncertain submission.
        request, grant, data, _, _ = self.resource(record['request_ref'],record['grant_ref'],record['acceptance_ref'],datetime.now(timezone.utc),True)
        # This source-reviewed interface must enforce on EVERY provider outbound,
        # never merely acknowledge Builder flags. Absent interface refuses start.
        executor=self.executor_preflight(request,grant)
        expected_path = Path(executor.capture_path(request,record)).resolve()
        need(expected_path.is_relative_to(self.root/'04_reports'), 'capture_location')
        new = dict(record,phase='DISPATCH_REQUESTED',expected_capture_path=str(expected_path.relative_to(self.root)))
        def guard(c):
            need(latest(events(c),work) == record, 'start_cas')
            self.resource(record['request_ref'],record['grant_ref'],record['acceptance_ref'],datetime.now(timezone.utc),True)
        transaction = self.publish('engineering-start:'+work,new,guard)
        if transaction['idempotent']: return latest(self.history(),work)
        try:
            receipt_ref = executor.run_captured(self.capture, request, grant, new, data,
                lambda p,m,c,cost: self.outbound(work,p,m,c,cost))
            need(receipt_ref['path'] == new['expected_capture_path'], 'capture_path_binding')
            receipt = read(self.root,receipt_ref)
            need(receipt['binding']['task_id'] == new['task_id'] and receipt['binding']['source_id'] == new['source_id']
                 and receipt['binding']['run_id'] == new['native_review_id']
                 and receipt['binding'].get('authorization_ref') == capture_authorization(new), 'capture_binding')
            current = latest(self.history(),work)
            if current['phase'] not in ('DISPATCH_REQUESTED','UNKNOWN'): return current
            done = self.classify(current,receipt_ref,receipt)
        except Exception as exc:
            current = latest(self.history(),work)
            if current['phase'] not in ('DISPATCH_REQUESTED','UNKNOWN'): return current
            done = dict(current,phase='UNKNOWN',reason='COLLECT_ONLY_AFTER_DISPATCH',error=type(exc).__name__)
            if str(exc).startswith('engineering_adapter:'): done['error_reason'] = str(exc)
        def completion_guard(c):
            prior = latest(events(c),work)
            need(prior == current and prior['phase'] in ('DISPATCH_REQUESTED','UNKNOWN'),'completion_cas')
        try:
            self.publish('engineering-completion:'+work,done,completion_guard)
        except ValueError as exc:
            prior = latest(self.history(),work)
            if str(exc) == 'engineering_adapter:completion_cas' and prior['phase'] not in ('DISPATCH_REQUESTED','UNKNOWN'): return prior
            raise
        return done

    def classify(self, record, receipt_ref, receipt):
        if receipt['execution'].get('native_exit_code') is None:
            return dict(record,phase='UNKNOWN',reason='NATIVE_NOT_TERMINAL_COLLECT_ONLY')
        phase = 'CAPTURE_FAILED'
        process_path = (self.root/receipt_ref['path']).parent/'process.json'
        process = json.loads(process_path.read_text()) if process_path.exists() else {}
        observed = type(process.get('pid')) is int and process['pid'] > 0
        try:
            self.normal(receipt)
            self.terminal(receipt_ref,receipt)
            need(record['provider_calls'] == 1 and observed, 'unmetered_or_unobserved_native')
            phase = 'CAPTURED_AWAITING_ACCEPTANCE'
            failure=None
        except (ValueError, KeyError, OSError) as exc:
            failure=str(exc) if str(exc).startswith('engineering_adapter:') else type(exc).__name__
        return dict(record,phase=phase,capture_receipt=receipt_ref,native_start_observed=observed,claim_id=record['work'],native_failure_reason=failure)

    def recover(self, work, receipt_ref):
        """Read already collected original capture; no executor or provider call.

        The integrator uses the original capture collect mode to obtain this
        exact pre-dispatch path. Missing bytes remain UNKNOWN, never restart.
        Expired resources allow only reading history, not a new admission/start.
        """
        record = latest(self.history(),work); need(record is not None,'claim_missing')
        if record['phase'] not in ('UNKNOWN','DISPATCH_REQUESTED'): return record
        self.resource(record['request_ref'],record['grant_ref'],record['acceptance_ref'],datetime.now(timezone.utc),False)
        need(receipt_ref['path'] == record['expected_capture_path'], 'capture_path_binding')
        receipt = read(self.root,receipt_ref)
        need(receipt['binding']['task_id'] == record['task_id'] and receipt['binding']['source_id'] == record['source_id']
             and receipt['binding']['run_id'] == record['native_review_id']
             and receipt['binding'].get('authorization_ref') == capture_authorization(record), 'capture_binding')
        done = self.classify(record,receipt_ref,receipt)
        if done['phase'] == 'UNKNOWN': return record
        self.publish('engineering-recovery:'+work,done,lambda c: need(latest(events(c),work) == record,'recovery_cas'))
        return done

    def expire_unstarted(self, work):
        """Bounded terminalization, no refund/new ticket/native collect/start."""
        record=latest(self.history(),work);need(record is not None,'claim_missing')
        if record['phase'] != 'CLAIMED': return record
        request,grant,_,_,_=self.resource(record['request_ref'],record['grant_ref'],record['acceptance_ref'],datetime.now(timezone.utc),False)
        need(datetime.now(timezone.utc)>=time(grant['expires_at']),'claim_not_expired')
        need(record['provider_calls']==0 and record['reserved_cost']=='0','unstarted_not_zero')
        state=(self.root/grant['sdk_executor']['state_dir']).resolve()
        need(state.is_relative_to(self.root/'04_reports'),'capture_location')
        from types import SimpleNamespace
        _,key=self.capture.identity(SimpleNamespace(task_id=request['task_id'],source_id=request['source_id'],run_id=record['native_review_id']))
        def no_dispatch(history):
            need(not any(v['work']==work and v['phase'] in ('DISPATCH_REQUESTED','UNKNOWN','CAPTURED_AWAITING_ACCEPTANCE','CAPTURE_FAILED','ACCEPTED') for v in history),'unstarted_dispatch_history')
            # Any native run directory, including a lock or partial reservation,
            # is evidence requiring recovery. Absence is checked inside CAS too.
            need(not (state/key).exists(),'unstarted_capture_evidence')
        no_dispatch(self.history())
        done=dict(record,phase='EXPIRED_UNSTARTED',reason='EXPIRED_WITH_NO_DISPATCH_OR_CAPTURE_EVIDENCE',resource_refunded=False)
        def guard(c):
            need(latest(events(c),work)==record and record['phase']=='CLAIMED','expiry_cas')
            no_dispatch(events(c))
        self.publish('engineering-expire:'+work,done,guard)
        return done

    def consume_result(self, work, binding_module):
        record = latest(self.history(),work); need(record is not None,'claim_missing')
        if record['phase'] != 'CAPTURED_AWAITING_ACCEPTANCE': return record
        request = read(self.root,record['request_ref'])
        evidence = binding_module.associate(self.root,self.registry,request,record)
        if evidence is None: return record
        done = dict(record,phase='ACCEPTED',result_association=evidence)
        self.publish('engineering-result:'+work,done,lambda c: need(latest(events(c),work) == record,'result_cas'))
        return done
