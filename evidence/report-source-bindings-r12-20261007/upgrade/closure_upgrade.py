"""Finite upgrade of an existing captured report closure; no production call here.

Reuses R9's canonical entry lock, pinned bridge and byte-CAS. Old closure comes
from the actually active generation, never obsolete top-level legacy modules.
"""
import argparse
import ast
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import closure_publish as p


def pin(raw):
    return None if raw is None else {'sha256': p.sha(raw), 'size_bytes': len(raw)}


def current_unlocked(live):
    """Caller holds the existing common lock; parse code, never execute it."""
    entry = p.existing_bytes(live/p.ENTRY)
    if entry is None: raise ValueError('UPGRADE_ENTRY_MISSING')
    tree = ast.parse(entry)
    ids = [node.value.value for node in tree.body if isinstance(node, ast.Assign)
           and any(isinstance(t, ast.Name) and t.id == '_SPEC_ID' for t in node.targets)
           and isinstance(node.value, ast.Constant) and type(node.value.value) is str]
    if len(ids) != 1 or not re.fullmatch('[a-f0-9]{64}', ids[0]):
        raise ValueError('UPGRADE_REQUIRES_INSTALLED_BRIDGE')
    spec_id = ids[0]; control = p.control_path(live, spec_id)
    descriptor_raw = p.existing_bytes(control/'descriptor.json')
    active_raw = p.existing_bytes(control/'active.json')
    descriptor = json.loads(descriptor_raw); active = json.loads(active_raw)
    spec = descriptor['spec']
    if (descriptor.get('schema') != 'quant-fabric/report-closure-descriptor/1'
            or descriptor.get('spec_id') != spec_id or p.validate_spec(spec) != spec_id
            or entry != p.bridge_source(spec, spec_id)
            or descriptor.get('bridge_sha256') != p.sha(entry)
            or active not in [json.loads(p.pointer(spec_id, s)) for s in ('old', 'new')]):
        raise ValueError('UPGRADE_CURRENT_BINDING')
    generation = active['generation']; pins = spec[generation]
    if any(pins[n] is None for n in p.NAMES):
        raise ValueError('UPGRADE_ACTIVE_CLOSURE_INCOMPLETE')
    slot = control/'generations'/generation
    bodies = {n: p.read_pin(slot/n, pins[n]) for n in p.NAMES}
    top = {n: pin(p.existing_bytes(live/n)) for n in p.NAMES if n != p.ENTRY}
    mode = stat.S_IMODE((live/p.ENTRY).stat().st_mode)
    context = {'spec_id': spec_id, 'generation': generation, 'entry': pin(entry),
               'descriptor': pin(descriptor_raw), 'pointer': pin(active_raw),
               'closure': pins, 'top_level_dependencies': top, 'entry_mode': mode,
               'target_lock_identity': descriptor['target_lock_identity']}
    return context, bodies


@contextlib.contextmanager
def existing_reader(live):
    lock = live/'.qf-report-closure/entry.lock'
    fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        s = live.stat(); guard = (stream, lock, (s.st_dev, s.st_ino))
        p.assert_target_lock(guard); p.acquire_lock(stream, fcntl.LOCK_SH, timeout=5)
        p.assert_target_lock(guard)
        yield guard


def capture_current(live):
    """Bound readonly preflight; caller persists it through existing custody."""
    live = p.root_path(live)
    with existing_reader(live) as guard:
        context, _ = current_unlocked(live)
        if context['target_lock_identity'] != p.target_lock_identity(guard):
            raise ValueError('UPGRADE_CURRENT_LOCK_BINDING')
        return context


def validate(spec):
    if (type(spec) is not dict or not {'schema', 'task_id', 'scope', 'current', 'new'} <= set(spec)
            or not set(spec) <= {'schema', 'task_id', 'scope', 'current', 'new', 'inputs'}
            or spec['schema'] != 'quant-fabric/report-closure-upgrade/1'):
        raise ValueError('UPGRADE_SPEC')
    current = spec['current']
    if (type(current) is not dict or set(current) != {'spec_id','generation','entry','descriptor',
            'pointer','closure','top_level_dependencies','entry_mode','target_lock_identity'}
            or set(current['top_level_dependencies']) != set(p.NAMES)-{p.ENTRY}
            or type(current['entry_mode']) is not int):
        raise ValueError('UPGRADE_CURRENT_SPEC')
    bridge_spec = {'schema':'quant-fabric/report-closure-first-migration/1',
                   'task_id':spec['task_id'], 'scope':spec['scope'],
                   'old':current['closure'], 'new':spec['new']}
    spec_id = p.validate_spec(bridge_spec)
    if spec_id == current['spec_id']: raise ValueError('UPGRADE_NOT_NEW_IDENTITY')
    return spec_id, bridge_spec


def input_target(live):
    if live.name != '10_scripts': raise ValueError('INPUT_TARGET_ROOT_BINDING')
    parent=live.parent/'14_ledgers'
    if parent.resolve(strict=True) != parent or not parent.is_dir():
        raise ValueError('INPUT_TARGET_DIRECTORY')
    return parent/'operating_report_inputs.json'


def input_images(live, candidate, spec):
    inputs=spec.get('inputs')
    if inputs is None: return None
    if (type(inputs) is not dict or set(inputs) != {'target','old','new'}
            or inputs['target'] != '14_ledgers/operating_report_inputs.json'):
        raise ValueError('INPUT_SPEC')
    target=input_target(live)
    old=p.read_pin(target,inputs['old'])
    new=p.read_pin(candidate/'operating_report_inputs.json',inputs['new'])
    if new is None or len(new)>4096: raise ValueError('INPUT_POINTER_BOUND')
    def pairs(rows):
        value={}
        for k,v in rows:
            if k in value: raise ValueError('INPUT_DUPLICATE_KEY')
            value[k]=v
        return value
    doc=json.loads(new,object_pairs_hook=pairs)
    if (type(doc) is not dict or set(doc) != {'schema','evidence_index','source_bindings'}
            or doc['schema'] != 'quant-fabric/report-input-refs/1'):
        raise ValueError('INPUT_POINTER_SCHEMA')
    for key in ('evidence_index','source_bindings'):
        ref=doc[key]
        if ref is None: continue
        if (type(ref) is not dict or set(ref) != {'path','sha256'}
                or not re.fullmatch('[a-f0-9]{64}',str(ref['sha256']))
                or type(ref['path']) is not str or len(ref['path'])>250
                or ref['path'].split('/')[0] not in ('04_reports','14_ledgers','15_hub_acceptance')
                or any(s in ('','.','..') for s in ref['path'].split('/'))):
            raise ValueError('INPUT_POINTER_REF')
        raw=p.existing_bytes(live.parent/ref['path'])
        if raw is None or len(raw)>32768 or p.sha(raw)!=ref['sha256']:
            raise ValueError('INPUT_INDEX_PIN_OR_BOUND')
    return target,old,new


def check_current(live, expected, guard):
    current, bodies = current_unlocked(live)
    if current != expected or current['target_lock_identity'] != p.target_lock_identity(guard):
        raise ValueError('UPGRADE_CURRENT_CAS_CONFLICT')
    return bodies


def check_top(live, expected):
    for n, expected_pin in expected['top_level_dependencies'].items():
        p.read_pin(live/n, expected_pin)


def publish(live, candidate, spec, *, checkpoint=None):
    live = p.root_path(live); candidate = p.root_path(candidate)
    spec_id, bridge_spec = validate(spec); current = spec['current']
    targets = {n:p.read_pin(candidate/n, spec['new'][n]) for n in p.NAMES}
    for n,raw in targets.items(): compile(raw,n,'exec')
    inputs=input_images(live,candidate,spec)
    bridge = p.bridge_source(bridge_spec, spec_id); control = p.control_path(live, spec_id)
    if capture_current(live) != current: raise ValueError('UPGRADE_CURRENT_CAS_CONFLICT')
    entry_stat = (live/p.ENTRY).stat()
    if (entry_stat.st_uid != os.geteuid() or entry_stat.st_gid != os.getegid()):
        raise ValueError('ENTRY_OWNER_OR_GROUP_MISMATCH')
    with p.writer(control) as guard:
        originals = check_current(live, current, guard)
        if inputs is not None and p.existing_bytes(inputs[0]) != inputs[1]:
            raise ValueError('INPUT_PREIMAGE_CAS_CONFLICT')
        if (control/'descriptor.json').exists(): raise ValueError('EXISTING_TRANSACTION_RECOVER_OR_INSPECT')
        p.event(control, 'UPGRADE_PREPARING', previous_spec_id=current['spec_id'])
        temp = Path(tempfile.mkdtemp(prefix='.staging-', dir=control))
        for slot, bodies in [('old', originals), ('new', targets)]:
            d = temp/slot; d.mkdir()
            for n, raw in bodies.items(): p.atomic(d/n, raw, mode=0o444)
            d.chmod(0o555); p.fsync_dir(d)
        temp.chmod(0o555); p.fsync_dir(temp)
        if os.path.lexists(control/'generations'): raise ValueError('EXISTING_GENERATIONS_HELD')
        os.rename(temp, control/'generations'); p.fsync_dir(control)
        if inputs is not None:
            if inputs[1] is not None: p.atomic(control/'report-input-before.json',inputs[1],mode=0o444)
            p.atomic(control/'report-input-new.json',inputs[2],mode=0o444)
        descriptor = {'schema':'quant-fabric/report-closure-descriptor/1','spec_id':spec_id,
            'spec':bridge_spec, 'bridge_sha256':p.sha(bridge),
            'original_entry_mode':current['entry_mode'], 'target_lock_identity':p.target_lock_identity(guard),
            'upgrade':spec}
        p.atomic(control/'descriptor.json',p.raw_json(descriptor))
        p.atomic(control/'active.json',p.pointer(spec_id,'old'))
        p.event(control,'UPGRADE_PREPARED_OLD',previous_spec_id=current['spec_id'])
        if checkpoint: checkpoint('after_prepared')
        check_current(live,current,guard)
        if inputs is not None and p.existing_bytes(inputs[0]) != inputs[1]:
            raise ValueError('INPUT_PREIMAGE_CAS_CONFLICT')
        # before is the exact admitted original bridge, not a later reread backup.
        before = p.read_pin(live/p.ENTRY,current['entry'])
        p.atomic(live/p.ENTRY,bridge,expected=before,mode=current['entry_mode'],guard=guard)
        if checkpoint: checkpoint('after_entry_replace')
        check_top(live,current)
        for n in p.NAMES: p.read_pin(control/'generations'/'new'/n,spec['new'][n])
        if p.existing_bytes(live/p.ENTRY) != bridge: raise ValueError('UPGRADE_ENTRY_CAS_CONFLICT')
        # The existing R9 prior generation has no natural input-pointer hook.
        # Enable this exact report-only pointer before exposing the new closure.
        if inputs is not None:
            p.atomic(inputs[0],inputs[2],expected=inputs[1],guard=guard)
            if checkpoint: checkpoint('after_input_replace')
        p.atomic(control/'active.json',p.pointer(spec_id,'new'),expected=p.pointer(spec_id,'old'),guard=guard)
        if checkpoint: checkpoint('after_pointer_replace')
        p.event(control,'UPGRADE_ACTIVE_NEW',previous_spec_id=current['spec_id'])
        return {'status':'ACTIVE_NEW','spec_id':spec_id,'previous_spec_id':current['spec_id'],
                'code_closure':spec['new'],'production_acceptance':'NOT_CREATED_BY_THIS_PROTOCOL'}


def recover(live, spec):
    live=p.root_path(live); spec_id, bridge_spec=validate(spec)
    control=p.control_path(live,spec_id); bridge=p.bridge_source(bridge_spec,spec_id)
    if not control.exists(): raise ValueError('NO_TRANSACTION')
    with p.writer(control) as guard:
        entry=p.existing_bytes(live/p.ENTRY)
        if entry != bridge:
            check_current(live,spec['current'],guard)
            return p.event(control,'RECOVERED_PRIOR_ACTIVE',status='RECOVERED_PRIOR_ACTIVE')
        check_top(live,spec['current'])
        doc=json.loads(p.existing_bytes(control/'descriptor.json'))
        if (doc.get('upgrade') != spec or doc.get('spec') != bridge_spec or
                doc.get('target_lock_identity') != p.target_lock_identity(guard)):
            raise ValueError('UPGRADE_RECOVERY_DESCRIPTOR')
        for n in p.NAMES: p.read_pin(control/'generations'/'old'/n,bridge_spec['old'][n])
        inputs=spec.get('inputs'); input_restore=None
        if inputs is not None:
            target=input_target(live)
            old=p.read_pin(control/'report-input-before.json',inputs['old'])
            new=p.read_pin(control/'report-input-new.json',inputs['new'])
            actual=p.existing_bytes(target)
            if actual not in (old,new): raise ValueError('UNKNOWN_INPUT_POINTER_DO_NOT_REPAIR')
            input_restore=(target,old,new,actual)
        active=p.existing_bytes(control/'active.json')
        if active not in (p.pointer(spec_id,'old'),p.pointer(spec_id,'new')):
            raise ValueError('UNKNOWN_POINTER_DO_NOT_REPAIR')
        if active != p.pointer(spec_id,'old'):
            p.atomic(control/'active.json',p.pointer(spec_id,'old'),expected=active,guard=guard)
        if input_restore is not None:
            target,old,new,actual=input_restore
            if actual != old:
                if old is None:
                    p.assert_target_lock(guard)
                    if p.existing_bytes(target)!=new: raise ValueError('INPUT_RECOVERY_CAS_CONFLICT')
                    target.unlink();p.fsync_dir(target.parent)
                else:p.atomic(target,old,expected=new,guard=guard)
        return p.event(control,'RECOVERED_PRIOR_FULL_CLOSURE',status='RECOVERED_PRIOR_FULL_CLOSURE',
                       inflight_new='RETAINS_CAPTURED_COMPLETE_CLOSURE')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['capture-current','construct-spec','publish','recover'])
    parser.add_argument('--live',required=True); parser.add_argument('--candidate');parser.add_argument('--spec')
    parser.add_argument('--task-id');parser.add_argument('--with-inputs',action='store_true')
    args=parser.parse_args()
    if args.action=='capture-current': result=capture_current(args.live)
    elif args.action=='construct-spec':
        if not args.candidate or not args.task_id: parser.error('--candidate and --task-id required')
        live=p.root_path(args.live);candidate=p.root_path(args.candidate)
        result={'schema':'quant-fabric/report-closure-upgrade/1','task_id':args.task_id,
            'scope':'BOUNDED_DAILY_ENGINEERING_CANDIDATE','current':capture_current(live),
            'new':{n:pin(p.existing_bytes(candidate/n)) for n in p.NAMES}}
        if args.with_inputs:
            result['inputs']={'target':'14_ledgers/operating_report_inputs.json',
                'old':pin(p.existing_bytes(input_target(live))),
                'new':pin(p.existing_bytes(candidate/'operating_report_inputs.json'))}
            input_images(live,candidate,result)
        validate(result)
    else:
        if not args.spec: parser.error('--spec required')
        spec=json.loads(Path(args.spec).read_bytes())
        if args.action=='publish':
            if not args.candidate: parser.error('--candidate required')
            result=publish(args.live,args.candidate,spec)
        else: result=recover(args.live,spec)
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__': main()
