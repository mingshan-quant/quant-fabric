"""Read-only probes on exact functions from frozen quant-fabric Git sources.

No signing, network, venue calls, production files, or live-runtime claims.
AST extraction avoids importing unrelated operational entry points.
"""
import argparse
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--repo-root', type=Path, default=BASE/'source', help='Checkout of frozen bf49c2d; seven source byte hashes are verified')
parser.add_argument('--output', type=Path, default=BASE/'expiry_probe_results.json', help='JSON results path, outside any production runtime')
args = parser.parse_args()
SOURCE = args.repo_root.resolve()
OUTPUT = args.output.resolve()
EXPECTED = {
    'executor/freqtrade_bootstrap.py': '4050217ce0619f245479492acef5ee3ea6b130e9d8f26369ee8ffa8ff8384874',
    'executor/native_test_rotation.py': 'a2f3819233fafedd5f69ce80531ac1cf12ce649a5448829f19a1c0313498997d',
    'executor/live_first_entry_v1.py': '20ebe12be1bf40fa49ed1998251c9f661b0ccfa3cab29345c114e9a016548946',
    'producer/freqai_frozen_strategy.py': '56002ccfcb57fd076c5b775841bc8237bd45c8da8a6aa761ae36afdd4ecbabf8',
    'producer/contract_v1.py': '63e0be3772de8a48604b0af0cdbca19735079abf09dd1604f39a1b90260f5d60',
    'executor/execution_environment.py': '02175e9d3a86f21757e4e8bdc0bd63339dd8e52edf0aa4243a264324afd7d904',
    'executor/position_policy.py': 'dc4426b72ea3c954c6e878b68e3f40ed0629d4c5e7b536f08b2a530dc3f9a98f',
}
for path, expected in EXPECTED.items():
    actual = hashlib.sha256((SOURCE/path).read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit('source_pin_mismatch: '+path+' expected='+expected+' actual='+actual)
sys.path.insert(0, str(SOURCE))
from producer.contract_v1 import ContractError, validate_manifest
from executor.execution_environment import entry_deadline

pins = {}
def extract(path, names, scope):
    raw = (SOURCE / path).read_bytes()
    pins[path] = hashlib.sha256(raw).hexdigest()
    tree = ast.parse(raw)
    selected = []
    for name in names:
        if '.' in name:
            owner, member = name.split('.')
            cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == owner)
            selected.append(next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == member))
        else:
            selected.append(next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name))
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(SOURCE / path), 'exec'), scope)
    return scope

results = []
def note(name, actual, expected):
    assert actual == expected, (name, actual, expected)
    results.append(dict(name=name, actual=actual, expected=expected, passed=True))

now = datetime(2026, 12, 3, 14, 30, tzinfo=timezone.utc)
stamp = lambda at: at.isoformat().replace('+00:00', 'Z')
manifest = dict(schema_version=1, producer_id='synthetic', package_version='synthetic', test=True,
    strategy_class='Synthetic', generated_at=stamp(now), expires_at=stamp(now+timedelta(days=3650)),
    files={name:dict(bytes=1, sha256='0'*64) for name in ('strategy.py','params.json','config_fragment.json','evidence.json')},
    signature='UNVERIFIED_SYNTHETIC_NOT_SIGNED')
note('manifest_parser_has_no_global_maximum_lifetime', validate_manifest(manifest, now=now) is manifest, True)
for label, at in [('one_second_before_expiry', now+timedelta(days=3650,seconds=-1)),
                  ('at_expiry', now+timedelta(days=3650))]:
    try:
        validate_manifest(manifest, now=at)
        outcome='ACCEPT'
    except ContractError as error:
        outcome=str(error)
    note('manifest_'+label, outcome, 'ACCEPT' if label.startswith('one') else 'manifest_expired_or_future')

gate_scope = extract('executor/freqtrade_bootstrap.py', ['parsed', 'read_json', 'EntryGuard.allow'],
    dict(datetime=datetime,timezone=timezone,Decimal=Decimal,InvalidOperation=InvalidOperation,Path=Path,json=json))
binding = dict(mode='LIVE',run_id='synthetic',package_sha256='a'*64,
    expires_at=stamp(now+timedelta(hours=1)),live_entry_admission=dict(valid_until=stamp(now)),account_gate_scope={})
with tempfile.TemporaryDirectory(dir=BASE) as directory:
    control = Path(directory)/'control.json'
    control.write_text(json.dumps(dict(run_id='synthetic',package_sha256='a'*64,
        observed_at=stamp(now-timedelta(seconds=2)),valid_until=stamp(now+timedelta(seconds=10)),
        reconciliation='PASS',new_entries_allowed=True,equity='500',day_start_equity='500',peak_equity='500')))
    self = SimpleNamespace(maintenance=None,paper_process=None,binding=binding,control=control)
    note('fresh_control_one_second_before_admission_expiry',gate_scope['allow'](self,now=now-timedelta(seconds=1)),(True,'PASS'))
    note('fresh_control_cannot_extend_admission_expiry',gate_scope['allow'](self,now=now),(False,'entry_control_closed'))

rotation = extract('executor/native_test_rotation.py', ['need','timestamp','due'],
    dict(datetime=datetime,timezone=timezone,timedelta=timedelta,Decimal=Decimal,ContractError=ContractError))
flat=dict(trades=[],orders=[],completed_rounds=0)
note('flat_rotation_only_receives_package_expiry_at_current_callsite',
    rotation['due'](flat,stamp(now-timedelta(hours=1)),now,binding['expires_at']),None)
note('flat_rotation_at_effective_entry_deadline_would_be_immediate',
    rotation['due'](flat,stamp(now-timedelta(hours=1)),now,entry_deadline(binding)),'EXPIRED_PACKAGE_FLAT')
held=dict(flat,trades=[dict(is_open=True)])
note('effective_expiry_preserves_open_position',
    rotation['due'](held,stamp(now-timedelta(hours=1)),now,entry_deadline(binding)),None)
pending=dict(flat,orders=[dict(ft_is_open=True)])
note('effective_expiry_preserves_open_order',
    rotation['due'](pending,stamp(now-timedelta(hours=1)),now,entry_deadline(binding)),None)

loaded = datetime(2026,12,3,13,37,tzinfo=timezone.utc)
later_expiry=stamp(loaded+timedelta(days=7))
for label,offset,expected in [('before_72h',timedelta(hours=72,seconds=-1),None),
                             ('exactly_72h',timedelta(hours=72),'NO_FILL_72_HOURS')]:
    note('flat_no_fill_'+label,rotation['due'](flat,stamp(loaded),loaded+offset,later_expiry),expected)
note('no_fill_72h_does_not_force_held_position',
    rotation['due'](held,stamp(loaded),loaded+timedelta(hours=72),later_expiry),None)
note('no_fill_72h_does_not_discard_open_order',
    rotation['due'](pending,stamp(loaded),loaded+timedelta(hours=72),later_expiry),None)

renewal=extract('executor/live_first_entry_v1.py',['is_forward_checkpoint'],{})['is_forward_checkpoint']
old=dict(sha256='recipe',checkpoints={'P':dict(trained_at=100,valid_until=160,sha256='old',fit_sha256='fit-old')})
for label, checkpoint, expected in [
    ('genuine_forward_fit_same_lifetime',dict(trained_at=110,valid_until=170,sha256='new',fit_sha256='fit-new'),True),
    ('extend_same_fit_deadline',dict(trained_at=100,valid_until=170,sha256='new',fit_sha256='fit-old'),False),
    ('rename_same_numeric_fit',dict(trained_at=110,valid_until=170,sha256='new',fit_sha256='fit-old'),False),
    ('new_fit_longer_lifetime',dict(trained_at=110,valid_until=180,sha256='new',fit_sha256='fit-new'),False),
    ('expired_forward_fit',dict(trained_at=50,valid_until=110,sha256='new',fit_sha256='fit-new'),False)]:
    note('renewal_'+label,renewal(dict(sha256='recipe',checkpoints={'P':checkpoint}),old,observed_at=120),expected)

import pandas as pd
model_path='producer/freqai_frozen_strategy.py'
raw=(SOURCE/model_path).read_bytes();pins[model_path]=hashlib.sha256(raw).hexdigest()
node=next(n for n in ast.parse(raw).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name)and t.id=='_STRATEGY'for t in n.targets))
strategy_source=ast.literal_eval(node.value)
pair='ETH/USDT:USDT'
scope=dict(IStrategy=object,FROZEN_EXPORTS={pair:{}},COMMISSION_OBSERVATIONS={},MODEL_VALID_UNTIL={pair:stamp(now)},
    datetime=datetime,timezone=timezone,timedelta=timedelta,pd=pd)
exec(compile(strategy_source,'<exact_frozen_strategy_body>','exec'),scope)
strategy=scope['__STRATEGY_CLASS__']()
for label,candle,wall in [('model_clock_expired',now-timedelta(minutes=2),now),
                        ('signal_candle_reaches_expiry',now-timedelta(minutes=1),now-timedelta(seconds=1))]:
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None): return wall
    scope['datetime']=Clock
    def costs_must_not_run(*args): raise AssertionError('expired entry read costs')
    strategy._signal_costs=costs_must_not_run
    frame=pd.DataFrame({'date':[pd.Timestamp(candle)]})
    output=strategy.populate_entry_trend(frame,{'pair':pair})
    note(label,int(output[['enter_long','enter_short']].to_numpy().sum()),0)
note('expired_model_keeps_original_horizon_exit',strategy.custom_exit(pair,
    SimpleNamespace(enter_tag='freqai_frozen_60m',open_date_utc=now-timedelta(minutes=60)),now,100,0),'freqai_horizon_due')

for path in ['producer/contract_v1.py','executor/execution_environment.py','executor/position_policy.py']:
    pins[path]=hashlib.sha256((SOURCE/path).read_bytes()).hexdigest()
output=dict(commit='bf49c2d0289faf9b133043571f0c9f0e344c8a52',environment='cloud GPT scratch, synthetic fixtures, exact extracted functions, no SDK integration',
    source_sha256=pins, checks=len(results), passed=sum(r['passed']for r in results), results=results)
OUTPUT.parent.mkdir(parents=True,exist_ok=True)
OUTPUT.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(output,ensure_ascii=False,indent=2))
