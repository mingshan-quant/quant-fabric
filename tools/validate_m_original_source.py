"""Frozen historical m/cron Source closure; never imports a production entry."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath

FORWARD = 'evidence/m-original-source-forward.json'
FORWARD_SHA = '92984f36ec6798c27bd844fb6954982f3c9af402dd47b1fe5f0d65892e151780'


def need(ok, reason):
    if not ok:
        raise ValueError('m_Source:' + reason)


def checked(root, name, pin=None):
    rel = PurePosixPath(name)
    need(not rel.is_absolute() and '..' not in rel.parts and '\\' not in name, 'RELATIVE_SOURCE')
    p = root/name
    need(p.is_file() and p.resolve().is_relative_to(root) and
         not any(q.is_symlink() for q in (p, *p.parents)) and p.stat().st_size <= 262144, 'REGULAR_BOUNDED_SOURCE')
    raw = p.read_bytes()
    if pin:
        need(dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()) == pin, 'SOURCE_WHOLE:'+name)
    return raw


def validate(root):
    root = Path(root).resolve(strict=True)
    raw = checked(root, FORWARD)
    need(hashlib.sha256(raw).hexdigest() == FORWARD_SHA, 'FORWARD_WHOLE')
    value = json.loads(raw)
    need(value['schema'] == 'R19_m_original_runtime_Source_archive_v1' and
         value['Source_only'] is True and value['runtime_GO'] is False and
         value['expired_m_authority_is_default'] is False and
         value['runtime_default_changed'] is False and
         value['Root_journals_private_config_or_ledger_copied'] is False, 'SOURCE_NOT_AUTHORITY')
    bodies = {n:checked(root,n,pin) for n,pin in value['refs'].items()}
    transforms = json.loads(bodies['tests/source_fixtures/owned_v2/gen13_m/CI_ADAPTER_TRANSFORMS.json'])
    need(transforms['Root_actual_journal_or_private_configuration_copied'] is False and
         transforms['fixtures_are_synthetic_not_authority'] is True and
         transforms['source_bytes_modified'] is False, 'EXPLICIT_SYNTHETIC_ADAPTERS')
    for adapter in transforms['adapters']:
        text = bodies[adapter['original_path']].decode()
        for op in adapter['replacements']:
            need(text.count(op['before']) == op['count'], 'EXACT_TRANSFORM_PREIMAGE')
            text = text.replace(op['before'],op['after'])
        need((adapter['prefix']+text).encode() == bodies[adapter['adapter_path']], 'NO_UNDECLARED_TEST_CHANGES')
    spec = importlib.util.spec_from_file_location('historical_m_build_only',root/'tools/source_build/owned_v2/rebuild_historical_m_daemon.py')
    rebuild = importlib.util.module_from_spec(spec);spec.loader.exec_module(rebuild)
    daemon = rebuild.source(root)
    need(hashlib.sha256(daemon).hexdigest() == value['daemon']['sha256'] and
         len(daemon) == value['daemon']['bytes'] == 196774, 'REBUILT_9386')
    old = ast.parse(bodies['runtime/hub/self_operating_daemon.py'])
    new = ast.parse(daemon)
    defs = lambda tree:{n.name:ast.dump(n,include_attributes=False)for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    previous,current = defs(old),defs(new)
    need({k for k in previous if previous[k]!=current[k]} ==
         {'_r9_target_cut','_r9_status_snapshot','run_fixed_r9_advance_tick'} and
         set(current)-set(previous) == {'_r13_exact_budget'}, 'ORIGINAL_FUNCTIONS_CUSTODY_SCHEDULER_PRESERVED')
    need(value['original_apply_HOLD']['code'] == 'FIXED_PYTHON_EXECUTABLE' and
         value['original_apply_HOLD']['failure_time_exe'] == 'UNKNOWN' and
         value['original_apply_HOLD']['replay_authorized'] is False, 'HOLD_NOT_REWRITTEN')
    for name,body in bodies.items():
        if name.endswith('.py'):
            compile(body,'<Source archive syntax only>','exec',dont_inherit=True)
    return dict(Source_only=True,runtime_GO=False,refs=len(bodies),daemon_sha256=value['daemon']['sha256'],
                frozen_author_source_changed=False,Root_calls=0,default_changed=False)


if __name__ == '__main__':
    print(json.dumps(validate(Path(__file__).resolve().parents[1]),sort_keys=True))
