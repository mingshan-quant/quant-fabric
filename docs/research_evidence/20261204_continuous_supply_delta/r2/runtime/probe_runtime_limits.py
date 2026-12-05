"""Offline probes of frozen PR1064 original functions. Never reads keys or orders.

The gate fixture deliberately opens every upstream gate so each final guard can
be tested independently. It is not a signature/admission/production replay.
"""
import argparse
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
PARSER = argparse.ArgumentParser(description=__doc__)
PARSER.add_argument('--source-root', type=Path, default=ROOT/'pr1064',
                    help='Checkout/source tree of frozen PR1064 head; pinned blobs are verified before imports.')
PARSER.add_argument('--output', type=Path, default=ROOT/'probe_runtime_limits.result.json')
ARGS = PARSER.parse_args()
SOURCE = ARGS.source_root.resolve()
SOURCE_BLOBS = {
    'executor/__init__.py':'451bce4ab0ab3254741203e18edb893e055b4fb7',
    'producer/__init__.py':'f8cfd3159166740849e1fb7e7b274aa461dd05c8',
    'executor/account_gate_v1.py':'782c1ad4317e84692ccb8f9b0ddb3b493b7081cf',
    'executor/live_account_v1.py':'65c96ed8374ca44f75d0f7c6626942e80df38184',
    'executor/freqtrade_bootstrap.py':'ed8646b2c0fb2e3d0d1b4d9ae2986e1d8d8ad502',
    'executor/freqtrade_consumer.py':'86a45d627e30ca4b979d3b7271756ae6c6d8ea5b',
    'executor/account_native_client.py':'cafa5506e2d08aef30a912585f8272419534cdd2',
    'executor/live_orders_v1.py':'2ced7ad441f0a8a5c7428b916201d038f5a41c60',
    'executor/position_policy.py':'1e2c5c796e064d3e5f025623caf3e2aaf82a62ac',
    'executor/freqtrade_supervisor.py':'4ec8360178dd8654b818bad2775ffc71250aae5f',
    'executor/live_net_targets.py':'172dcbd2ef2931300bb03e5abb82a3c336e7ea4b',
    'executor/execution_environment.py':'a83c22bf9ce5054b32873614964fc4f1f625057d',
    'executor/daily_probe_ctl.py':'4977d6dda8031e84d4496bd71f07bb7cbeee5ddb',
    'producer/contract_v1.py':'c1009887f741ed4d14d51fffb59137952e2da50b',
}


def verify_sources():
    for relative, expected in SOURCE_BLOBS.items():
        path = SOURCE/relative
        if not path.is_file():
            raise SystemExit('MISSING_FROZEN_SOURCE: '+str(path))
        raw = path.read_bytes()
        actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if actual != expected:
            raise SystemExit('FROZEN_SOURCE_BLOB_MISMATCH: '+relative)
    return len(SOURCE_BLOBS)


VERIFIED_SOURCE_COUNT = verify_sources()
sys.path.insert(0, str(SOURCE))

from executor.account_native_client import WorkerPermit, atomic, h, read_fixed, read_fixed_bytes
from executor.daily_probe_ctl import Blocked, encoded, stamp
from executor.execution_environment import entry_deadline
from executor.freqtrade_bootstrap import EntryGuard
from executor.live_orders_v1 import WireJournal
from executor.position_policy import dynamic_policy
from executor.account_gate_v1 import digest, number
from producer.contract_v1 import ContractError, sha256, utc


def original_functions(path, names, namespace, *, class_name=None):
    """Compile the original AST nodes unchanged; only avoid unrelated imports."""
    tree = ast.parse((SOURCE / path).read_text(), filename=path)
    candidates = tree.body
    if class_name is not None:
        candidates = next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name==class_name).body
    body = [node for node in candidates if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name in names]
    assert {node.name for node in body} == set(names)
    code = compile(ast.Module(body=body, type_ignores=[]), str(SOURCE / path), 'exec')
    exec(code, namespace)
    return namespace


def no_order(*args, **kwargs):
    raise AssertionError('order API must never be called')


def expiry_probe():
    now = datetime.now(timezone.utc)
    later = now + timedelta(hours=1)
    earlier = now - timedelta(seconds=1)
    pair = 'ETH/USDT:USDT'
    run, writer = 'live-' + 'c' * 32, 'c' * 64
    revision, decision = 'd' * 64, 'e' * 64
    client = 'qf-' + 'f' * 28
    scope = dict(environment='LIVE', exchange='binance', account_id='OFFLINE_FIXTURE',
                 run_id=run, package_sha256=writer, adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1',
                 live_enabled=True, entry_mode='STRATEGY', signal_ttl_seconds=60,
                 account_policy=dynamic_policy(), source_commit='a' * 40)
    binding = dict(mode='LIVE', run_id=run, package_sha256=writer, pairs=[pair],
                   account_execution_role='ORIGINAL_STRATEGY', account_gate_scope=scope,
                   expires_at=stamp(later), live_entry_admission={'valid_until': stamp(later)})
    target = dict(run_id=run, writer_package_sha256=writer, revision_sha256=revision,
                  decision_sha256=decision, client_order_id=client, pair=pair,
                  action='OPEN', side='buy', order_type='market', amount='0.01', rate='1000',
                  leverage='1', reduce_only=False, position_quantity='0', target_quantity='0.01',
                  in_flight_quantity='0', limit_price=None, trade_id=None, target_trade=None,
                  signal_at=stamp(now), valid_until=stamp(now + timedelta(seconds=60)))
    body = dict(run_id=run, package_sha256=writer, client_order_id=client, pair=pair,
                signal_at=target['signal_at'], leverage='1',
                order_plan={'ordertype':'market','amount':'0.01','price':'1000'},
                position_plan={'side':'long','live_target_order':target})
    wire_body = dict(run_id=run, symbol=pair, side='buy', amount='0.01', type='market', price=None,
                     params={})
    seed = dict(kind='ENTRY', pair=pair, signal_at=target['signal_at'], live_target_order=target)
    control = dict(schema_version=1, package_sha256=writer, run_id=run,
                   observed_at=stamp(now), valid_until=stamp(now + timedelta(seconds=15)),
                   reconciliation='PASS', new_entries_allowed=True, equity='1000',
                   day_start_equity='1000', peak_equity='1000',
                   live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=revision,
                   live_target_order=target)
    risk_ns = original_functions('executor/freqtrade_consumer.py', ['_json'], {'json':json})
    risk_ns.update(datetime=datetime, timedelta=timedelta, timezone=timezone, Decimal=Decimal,
                   ContractError=ContractError, sha256=sha256, utc=utc)
    original_functions('executor/freqtrade_supervisor.py', ['risk_control','_decimal'], risk_ns)
    results = []
    for case, writer_expiry, admission_expiry in (
        ('writer_and_admission_active', later, later),
        ('writer_package_expired_new_rule_valid', earlier, later),
        ('writer_admission_expired_new_rule_valid', later, earlier),
    ):
        current = deepcopy(binding)
        current['expires_at'] = stamp(writer_expiry)
        current['live_entry_admission']['valid_until'] = stamp(admission_expiry)
        with TemporaryDirectory(prefix='qf-offline-runtime-') as directory:
            base = Path(directory).resolve()
            state, controls = base/'state', base/'control'
            state.mkdir(); controls.mkdir()
            gate = controls/'entry_gate.json'
            atomic(gate, control)
            atomic(controls/'owner_live_switch.json', {'enabled':True,'run_id':run,'source_commit':scope['source_commit']})
            guard = EntryGuard(current, gate, state)
            worker = WorkerPermit(current, guard, control_owner=os.geteuid(), clock=lambda:now)
            with sqlite3.connect(guard.db) as connection:
                connection.execute('CREATE TABLE live_rule_cursor(run_id TEXT PRIMARY KEY, revision INTEGER, revision_sha256 TEXT)')
                connection.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', (run,1,revision))
            wire = WireJournal(guard.db,current,SimpleNamespace(create_order=no_order),control_path=gate)
            allow, reason = guard.allow(now=now)
            try:
                worker._check_live_target_control(body,target,control,now=now)
                permit = 'PASS'
            except Blocked as error:
                permit = str(error)
            final_wire = wire.target_order_allowed(client,seed,wire_body)
            risk = risk_ns['risk_control']({'snapshot_sha256':'1'*64},{},current,now=now)
            close_target = dict(target, action='CLOSE', side='sell', reduce_only=True,
                                position_quantity='0.01', target_quantity='0', trade_id=1,
                                target_trade={'id':1,'pair':pair,'is_short':False})
            close_seed = dict(seed, kind='EXIT', live_target_order=close_target, trade_id=1,
                              target_trade=close_target['target_trade'])
            close_body = dict(wire_body, side='sell', params={'reduceOnly':True})
            atomic(gate, dict(control, live_target_order=close_target, new_entries_allowed=False))
            close_allowed = wire.target_order_allowed(client,close_seed,close_body)
            results.append(dict(case=case, writer_deadline=stamp(entry_deadline(current)),
                                new_rule_offer_valid_until=target['valid_until'],
                                guard_allow=allow,guard_reason=reason,worker_permit=permit,
                                final_wire_allow=final_wire,
                                final_wire_close_allow_with_new_entries_false=close_allowed,
                                root_candidate_eligible=risk['live_candidate_entry_eligible']))
    assert results[0]['guard_allow'] and results[0]['worker_permit']=='PASS' and results[0]['final_wire_allow']
    assert all(not row['guard_allow'] and row['worker_permit']=='account_live_target_offer_expired'
               and not row['final_wire_allow'] and not row['root_candidate_eligible'] for row in results[1:])
    assert all(row['final_wire_close_allow_with_new_entries_false'] for row in results)
    return {'rows':results, 'order_api_calls':0,
            'scope':'Original EntryGuard, WorkerPermit, WireJournal methods; original AST risk_control. Synthetic upstream-approved offer. No signature/admission/engine/venue integration claim.'}


def rule_source(index, pairs, *, minimum=False):
    return dict(package_sha256=f'{index:064x}', prepared_sha256='1'*64,
                admission_sha256=None if minimum else '2'*64,
                strategy_class='S' if minimum else 'SyntheticRule', strategy_sha256='3'*64,
                params_sha256='4'*64, config_fragment_sha256='5'*64,
                params_mode='DEFAULTS',timeframe='1m' if minimum else '1h',pairs=pairs,
                source_at='2026-12-01T00:00:00Z', expires_at='2026-12-05T00:00:00Z')


def revision_for(count, pairs, *, minimum=False):
    return dict(schema_version=1,writer_run_id='live-'+'c'*32,writer_package_sha256='c'*64,
                rules=[rule_source(index,pairs,minimum=minimum) for index in range(count)],
                revision=1,previous_revision_sha256=None,staged_at='2026-12-03T00:00:00Z')


def capacity_probe():
    rows=[]
    with TemporaryDirectory(prefix='qf-offline-capacity-') as directory:
        base=Path(directory).resolve()
        (base/'rule-revisions').mkdir()
        reader=WorkerPermit.__new__(WorkerPermit)
        reader.binding={'run_id':'live-'+'c'*32,'package_sha256':'c'*64}
        reader.owner=os.geteuid()
        for count in (100,1000,5000,10000):
            revision=revision_for(count,['ETH/USDT:USDT'])
            raw=encoded(revision).encode()
            pin=hashlib.sha256(raw).hexdigest()
            path=base/'rule-revisions'/(pin+'.json')
            path.write_bytes(raw);path.chmod(0o600)
            try:
                reader._read_rule_revision(base,pin)
                outcome='PASS'
            except Blocked as error:
                outcome=str(error)
            rows.append({'rules':count,'revision_bytes':len(raw),'limit_bytes':4_000_000,
                         'original_worker_reader':outcome})
    def max_count(pairs,minimum=False):
        low,high=0,10000
        while low<high:
            middle=(low+high+1)//2
            if len(encoded(revision_for(middle,pairs,minimum=minimum)).encode())<=4_000_000:low=middle
            else:high=middle-1
        return low
    return {'rows':rows,'synthetic_one_pair_max_rules':max_count(['ETH/USDT:USDT']),
            'synthetic_fourteen_pairs_max_rules':max_count([f'X{i}/USDT:USDT' for i in range(14)]),
            'short_descriptor_10000_rules_bytes':len(encoded(revision_for(10000,['A/USDT:USDT'],minimum=True)).encode()),
            'short_descriptor_max_rules':max_count(['A/USDT:USDT'],minimum=True),
            'scope':'Canonical rule metadata and original reader byte ceiling only; no signature qualification or throughput proof.'}


def complexity_probe():
    ns={'Decimal':Decimal,'ZERO':Decimal(0),'digest':digest,'number':number,'utc':utc,'ContractError':ContractError}
    original_functions('executor/live_net_targets.py', ['_require','_quantity','_sum_targets','apply_rule_decision'],ns)
    # Offline candidate only: hoist the exact repeated set-union; original source is untouched.
    source_ast=ast.parse((SOURCE/'executor/live_net_targets.py').read_text())
    hoisted=deepcopy(next(node for node in source_ast.body if isinstance(node,ast.FunctionDef)
                         and node.name=='apply_rule_decision'))
    index=next(i for i,node in enumerate(hoisted.body) if isinstance(node,ast.Assign)
               and any(isinstance(target,ast.Name) and target.id=='members' for target in node.targets))
    test=hoisted.body[index].value.generators[0].ifs[0]
    assert ast.unparse(test.comparators[0])=='set(packages) | exit_scope'
    test.comparators[0]=ast.Name(id='active_or_exit_packages',ctx=ast.Load())
    hoisted.body.insert(index,ast.parse('active_or_exit_packages = set(packages) | exit_scope').body[0])
    optimized_ns=dict(ns)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[hoisted],type_ignores=[])),
                 'OFFLINE_HOIST_CANDIDATE','exec'),optimized_ns)
    now=datetime(2026,12,3,0,0,5,tzinfo=timezone.utc)
    rows=[]
    for count in (100,1000,5000):
        revision=revision_for(count,['ETH/USDT:USDT'])
        rules=[dict(package_sha256=r['package_sha256'],source_sha256=r['strategy_sha256'],
                    params_sha256=r['params_sha256'],config_sha256=r['config_fragment_sha256'],
                    closed_flow_sha256=None,
                    signals={'ETH/USDT:USDT':{'entry':None,'exit_long':False,'exit_short':False}})
               for r in revision['rules']]
        decision=dict(schema_version=1,run_id=revision['writer_run_id'],writer_package_sha256=revision['writer_package_sha256'],
                      revision=1,revision_sha256=digest(revision),boundary='2026-12-03T00:00:00Z',
                      valid_until='2026-12-03T00:01:00Z',market_sha256='6'*64,rules=rules)
        decision['decision_sha256']=digest(decision)
        begin=perf_counter()
        result=ns['apply_rule_decision'](revision,decision,{},None,now=now)
        elapsed=perf_counter()-begin
        begin=perf_counter()
        optimized=optimized_ns['apply_rule_decision'](revision,decision,{},None,now=now)
        optimized_elapsed=perf_counter()-begin
        assert optimized==result
        stats={'list_set_calls':0,'list_set_elements':0}
        def counting_set(items=()):
            if type(items) is list:
                stats['list_set_calls']+=1;stats['list_set_elements']+=len(items)
            return set(items)
        ns['set']=counting_set
        instrumented=ns['apply_rule_decision'](revision,decision,{},None,now=now)
        del ns['set']
        assert instrumented==result
        rows.append({'rules':count,'wall_seconds_original_single_run':round(elapsed,6),
                     'wall_seconds_offline_hoist_single_run':round(optimized_elapsed,6),
                     'original_output_sha256':digest(result),'offline_hoist_output_sha256':digest(optimized),
                     'offline_hoist_output_equal':True,**stats})
    return {'rows':rows,'finding':'apply_rule_decision member selection reconstructs set(packages) inside each comprehension iteration; list->set element visits grow quadratically.',
            'scope':'Synthetic no-entry pure planner. Not end-to-end strategy capacity, no Freqtrade SDK in this environment.'}


def exit_only_control_capacity_probe():
    ns = {'digest':digest,'encoded':encoded,'ContractError':ContractError,'json':json,'re':__import__('re'),
          'sha256':sha256,'read_fixed_bytes':read_fixed_bytes,'LIVE_SOURCE_BYTES':4_000_000,'utc':utc}
    original_functions('executor/live_account_v1.py',['published_rule_control'],ns,class_name='LiveAccountRoot')
    ProbeRoot = type('OriginalPublishedRoot',(),{'published_rule_control':ns['published_rule_control']})
    now=datetime(2026,12,4,tzinfo=timezone.utc)
    rows=[]
    with TemporaryDirectory(prefix='qf-offline-exit-control-') as directory:
        base=Path(directory).resolve();control_dir=base/'control';control_dir.mkdir()
        revisions=control_dir/'rule-revisions';revisions.mkdir()
        db=base/'consumer.sqlite3'
        with sqlite3.connect(db) as connection:
            connection.executescript('''
                CREATE TABLE live_rule_revisions(scope TEXT,revision INTEGER,revision_sha256 TEXT,body TEXT);
                CREATE TABLE live_rule_publications(scope TEXT,run_id TEXT,revision INTEGER,revision_sha256 TEXT);
                CREATE TABLE live_rule_net_targets(scope TEXT,run_id TEXT,boundary TEXT,revision INTEGER,targets_sha256 TEXT,body TEXT);
            ''')
        root=ProbeRoot();root.base=base;root.owner=os.geteuid();root.clock=lambda:now
        root.consumer=SimpleNamespace(connect=lambda:sqlite3.connect(db));root.gate=SimpleNamespace(scope='offline')
        root.record={'run_id':'live-'+'c'*32,'package_sha256':'c'*64}
        control=dict(root.record,observed_at=stamp(now),valid_until=stamp(now+timedelta(seconds=15)),
                     new_entries_allowed=True,reconciliation='PASS')
        for count in (100,500,700,750,1000):
            revision=revision_for(count,['ETH/USDT:USDT'])
            for rule in revision['rules']:rule['expires_at']=stamp(now-timedelta(seconds=1))
            raw=encoded(revision).encode();pin=sha256(raw)
            path=revisions/(pin+'.json');path.write_bytes(raw);path.chmod(0o600)
            targets={'revision_sha256':pin,'contributions':{rule['package_sha256']:{'ETH/USDT:USDT':'0.001'}
                                                           for rule in revision['rules']}}
            targets['targets_sha256']=digest(targets)
            with sqlite3.connect(db) as connection:
                for table in ('live_rule_revisions','live_rule_publications','live_rule_net_targets'):
                    connection.execute('DELETE FROM '+table)
                connection.execute('INSERT INTO live_rule_revisions VALUES (?,?,?,?)',('offline',1,pin,encoded(revision)))
                connection.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?)',('offline',root.record['run_id'],1,pin))
                connection.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?,?)',
                                   ('offline',root.record['run_id'],stamp(now),1,targets['targets_sha256'],encoded(targets)))
            projected=root.published_rule_control(control)
            assert len(projected['live_rule_exit_only_packages'])==count
            raw_control=encoded(projected).encode();path=control_dir/'entry_gate.json'
            path.write_bytes(raw_control);path.chmod(0o600)
            try:
                read_fixed(path,os.geteuid(),50_000)
                result='PASS'
            except Blocked as error:result=str(error)
            rows.append({'exit_only_rules':count,'projected_control_bytes':len(raw_control),
                         'read_limit_bytes':50_000,'original_control_reader':result})
    assert rows[-1]['original_control_reader']=='account_protected_file'
    return {'rows':rows,'scope':'Original Root publication method and original protected reader. Synthetic already accepted contributions. No venue/SDK or actual population claim.',
            'priority':'Capacity validation before expanding into hundreds/thousands; not a gate for the current few-rule first installation.'}


if __name__=='__main__':
    output={'frozen_head':'94b25b822461b875253eb9ea39634a8f5d076861',
            'verified_git_source_count':VERIFIED_SOURCE_COUNT,'source_blobs':SOURCE_BLOBS,
            'observed_utc':datetime.now(timezone.utc).isoformat(),
            'expiry':expiry_probe(),'capacity':capacity_probe(),'planner_complexity':complexity_probe(),
            'exit_only_control_capacity':exit_only_control_capacity_probe()}
    destination=ARGS.output
    destination.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(output,ensure_ascii=False,indent=2))
