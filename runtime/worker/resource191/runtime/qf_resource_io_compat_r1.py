"""Read-only applicability of exact original Live/First/Forward/Typed IO.

No constructor, attachment, CP write, grant, type coercion or schema conversion.
The existing CP/read/owner implementations are qualified before every use.
"""
import ast
import builtins
from copy import deepcopy
import contextlib
import dis
import hashlib
import importlib
import json
from pathlib import Path
import sys
import types

from qf_typed_engine_r1.source import need, read_source, nested

ORIGINAL_INDEX_SHA='c1f31771bf3043ef4db5753fd14400bb242130653855820f3dd78ed51e85c1f5'
INDEX_PATH = Path(__file__).absolute().parents[1]/'RESOURCE_COMPAT_ORIGINAL_PINS.json'

def _index():
    return json.loads(read_source(INDEX_PATH, ORIGINAL_INDEX_SHA))['members']

def _default(actual, node, module, code):
    if isinstance(node, ast.Lambda):
        pending = [code]
        found = []
        while pending:
            current = pending.pop()
            for child in current.co_consts:
                if type(child) is types.CodeType:
                    pending.append(child)
                    if child.co_name == '<lambda>' and child.co_firstlineno == node.lineno:
                        found.append(child)
        return len(found) == 1 and type(actual) is types.FunctionType and actual.__code__ == found[0] and actual.__globals__ is vars(module) and not actual.__closure__
    try:
        expected = ast.literal_eval(node)
    except (ValueError, TypeError):
        if isinstance(node, ast.Name):
            expected = vars(module).get(node.id)
            if type(expected) not in (int, str, bool, tuple, frozenset, type(None)):
                return False
        else:
            return False
    return type(actual) is type(expected) and actual == expected

def _function(fn, declared, node, module, compiled, klass=None):
    decorators = node.decorator_list
    if decorators:
        need(len(decorators) == 1 and ast.unparse(decorators[0]) in ('contextmanager', 'contextlib.contextmanager'), 'compat_decorator_changed')
        from qf_typed_migration_r2 import loaded
        helper = loaded.contextmanager_source()
        name = ast.unparse(decorators[0])
        need((module.contextmanager is contextlib.contextmanager if name == 'contextmanager' else module.contextlib is contextlib), 'compat_context_binding_changed')
        wrapped = getattr(fn, '__wrapped__', None)
        need(type(fn) is types.FunctionType and type(wrapped) is types.FunctionType and
            fn.__globals__ is vars(contextlib) and fn.__code__ == helper and
            fn.__defaults__ is None and fn.__kwdefaults__ is None and fn.__closure__ and len(fn.__closure__) == 1 and
            fn.__closure__[0].cell_contents is wrapped and vars(fn) == {'__wrapped__':wrapped} and
            all(getattr(fn, key) == getattr(wrapped, key) for key in ('__module__', '__name__', '__qualname__', '__doc__', '__annotations__')),
            'compat_context_wrapper_changed')
        fn = wrapped
    else:
        need(not hasattr(fn, '__wrapped__'), 'compat_undeclared_wrapper')
    need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and fn.__builtins__ is vars(builtins) and
        fn.__code__ == declared and (not fn.__closure__ or klass is not None and fn.__code__.co_freevars == ('__class__',) and
        len(fn.__closure__) == 1 and fn.__closure__[0].cell_contents is klass), 'compat_loaded_code_or_globals_changed')
    actual = fn.__defaults__ or ()
    need(len(actual) == len(node.args.defaults) and all(_default(a, d, module, compiled) for a,d in zip(actual, node.args.defaults)), 'compat_defaults_changed')
    expected = {arg.arg:value for arg,value in zip(node.args.kwonlyargs, node.args.kw_defaults) if value is not None}
    actual = fn.__kwdefaults__ or {}
    need(set(actual) == set(expected) and all(_default(actual[k], expected[k], module, compiled) for k in actual), 'compat_kwdefaults_changed')
    return fn

def source_module(name):
    row = _index().get(name)
    need(type(row) is dict, 'compat_source_not_selected')
    root = INDEX_PATH.parent.parent
    path = root/row['path']
    module = importlib.import_module(name)
    need(type(module) is types.ModuleType and module.__name__ == name and module.__file__ == str(path) and
        module.__spec__ is not None and module.__spec__.origin == str(path), 'compat_source_namespace_changed')
    raw = read_source(path, row['sha256'])
    code = compile(raw, str(path), 'exec', dont_inherit=True)
    tree = ast.parse(raw)
    from qf_typed_migration_r2.native_source import constants
    constants(module, tree)
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Import):
                bindings = [(a.asname or a.name.split('.')[0], importlib.import_module(a.name if a.asname else a.name.split('.')[0])) for a in node.names]
            else:
                package = name if path.name == '__init__.py' else name.rpartition('.')[0]
                target = importlib.import_module('.'*node.level+(node.module or ''), package) if node.level else importlib.import_module(node.module)
                bindings = [(a.asname or a.name, getattr(target, a.name)) for a in node.names]
            need(all(vars(module).get(alias) is value for alias,value in bindings), 'compat_import_binding_changed')
        elif isinstance(node, ast.FunctionDef):
            _function(vars(module).get(node.name), nested(code, node.name), node, module, code)
    return module, code, tree

def qualify_class(module, code, tree, name, bases):
    klass = vars(module).get(name)
    need(type(klass) is type and klass.__bases__ == bases, 'compat_class_or_bases_changed')
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    need(klass.__module__ == module.__name__ and klass.__doc__ == ast.get_docstring(node, clean=False), 'compat_class_provenance_changed')
    methods = [n for n in node.body if isinstance(n, ast.FunctionDef)]
    expected = {n.name for n in methods}|{'__module__', '__doc__'}
    if bases == (object,):
        expected |= {'__dict__', '__weakref__'}
    classcode = nested(code, name)
    instructions = list(dis.get_instructions(classcode))
    for field in ('__firstlineno__', '__static_attributes__'):
        if field in vars(klass):
            expected.add(field)
            if field == '__firstlineno__':
                need(vars(klass)[field] == node.lineno, 'compat_compiler_metadata_changed')
            else:
                values = [instructions[i-1].argval for i,ins in enumerate(instructions) if ins.opname == 'STORE_NAME' and ins.argval == field]
                need(len(values) == 1 and type(values[0]) is tuple and vars(klass)[field] == values[0], 'compat_compiler_metadata_changed')
    need(set(vars(klass)) == expected, 'compat_class_members_changed')
    for method in methods:
        _function(vars(klass)[method.name], nested(code, name, method.name), method, module, code, klass)
    return klass

def bound_instance(value, klass):
    need(type(value) is klass, 'compat_unselected_type')
    names = set()
    for base in klass.__mro__[:-1]:
        for name, fn in vars(base).items():
            if name in names:
                continue
            names.add(name)
            if type(fn) is types.FunctionType:
                bound = getattr(value, name, None)
                need(type(bound) is types.MethodType and bound.__self__ is value and bound.__func__ is fn, 'compat_instance_dispatch_shadowed')
    return value

def _classes():
    selected = ('qf_d_storage.consumer', 'qf_d_readonly_bootstrap', 'qf_research_d_io', 'qf_research_d_owner', 'qf_research_d_live',
        'qf_d_storage.checkpoint', 'qf_d_terminal_metadata', 'qf_research_d_forward',
        'qf_d_forward_maintenance', 'qf_d_first_adopt', 'qf_typed_migration_r2.io',
        'qf_typed_migration_r2.contract', 'qf_typed_migration_r2.runtime_binding', 'qf_typed_migration_r2.validation')
    modules = {name:source_module(name) for name in selected}
    classes = {}
    def cls(module, name, bases):
        actual, code, tree = modules[module]
        classes[name] = qualify_class(actual, code, tree, name, bases)
        return classes[name]
    base = cls('qf_research_d_io', 'ResearchDIO', (object,))
    cls('qf_research_d_io', 'WindowsFilesystem', (object,))
    owner = cls('qf_research_d_owner', 'LocalStorageOwner', (object,))
    ondemand = cls('qf_research_d_live', 'OnDemandStorageOwner', (owner,))
    live = cls('qf_research_d_live', 'LiveResearchDIO', (base,))
    cp = cls('qf_d_storage.checkpoint', 'Checkpoint', (object,))
    metadata = cls('qf_d_terminal_metadata', 'MetadataCheckpoint', (cp,))
    cls('qf_research_d_forward', 'RoutingCheckpoint', (metadata,))
    forward = cls('qf_research_d_forward', 'ForwardResearchDIO', (live,))
    cls('qf_d_forward_maintenance', 'ForwardStorageOwner', (ondemand,))
    cls('qf_d_first_adopt', 'FirstResearchDIO', (forward,))
    cls('qf_typed_migration_r2.io', 'TypedResearchDIO', (live,))
    return classes, {k:v[0] for k,v in modules.items()}

def qualify_io(worker, io):
    need(io is not None, 'compat_existing_IO_required_no_constructor')
    classes, modules = _classes()
    kinds = {classes[k]:k for k in ('LiveResearchDIO', 'FirstResearchDIO', 'ForwardResearchDIO', 'TypedResearchDIO')}
    need(type(io) in kinds, 'compat_unselected_type')
    kind = kinds[type(io)]
    first_prior = kind == 'TypedResearchDIO' and type(getattr(io,'_original_io',None)) is classes['FirstResearchDIO']
    if first_prior:
        need(io.binding['runtime']['version']=='2026.9','compat_typed_First_FT9_profile_required')
    bound_instance(io, type(io))
    need(worker._research_d_io is io and io.worker is worker and type(io.binding) is dict and type(io.scope) is dict,
        'compat_worker_IO_binding_changed')
    c = modules['qf_research_d_io'].c
    need(io.scope == io.binding['scope'] and io.scope_hash == io.binding['scope_sha256'] == c.scope_identity(io.scope) and
        len(io.scope['persistent_roots']) == 11, 'compat_original_all11_scope_changed')
    ref = deepcopy(worker.config.get('research_d_io_binding_ref'))
    need(type(ref) is dict, 'compat_existing_approved_binding_reference_required')
    original_binding = modules['qf_research_d_owner'].read_reference(ref)
    if kind == 'ForwardResearchDIO':
        forward = modules['qf_d_forward_maintenance']
        plan, _ = forward.package(worker, optional_intent=True)
        derived = modules['qf_research_d_forward'].derive_binding(original_binding, plan, ref['sha256'])
        need(derived == io.binding, 'compat_forward_source_derivation_changed')
    else:
        need(original_binding == io.binding, 'compat_original_binding_reference_changed')
    expected_owner = classes['ForwardStorageOwner'] if kind in ('FirstResearchDIO', 'ForwardResearchDIO') or first_prior else classes['OnDemandStorageOwner']
    bound_instance(io.owner, expected_owner)
    need(io.owner.io is io and io.owner.worker is worker and io.owner.binding == io.binding and io.owner.scope == io.scope and
        io.owner.scope_hash == io.scope_hash and io.owner.policy_sha256 == io.binding['policy_sha256'] and
        io.owner.fs is io.fs and type(io.fs) is classes['WindowsFilesystem'], 'compat_original_owner_binding_changed')
    bound_instance(io.fs, classes['WindowsFilesystem'])
    expected_cp = classes['RoutingCheckpoint'] if kind in ('FirstResearchDIO', 'ForwardResearchDIO') or first_prior else classes['MetadataCheckpoint']
    cp = io.checkpoint
    bound_instance(cp, expected_cp)
    need(cp.scope == io.scope and cp.scope_hash == io.scope_hash and
        cp.path == io.fs.path(modules['qf_research_d_io'].within(io.binding['checkpoint_root'], io.scope['persistent_roots'])).absolute(),
        'compat_checkpoint_binding_changed')
    guard = cp.guard
    need(type(guard) is types.MethodType and guard.__self__ is io and guard.__func__ is classes['ResearchDIO']._guard,
        'compat_checkpoint_owner_guard_changed')
    need(cp.fault is classes['Checkpoint'].__init__.__defaults__[0], 'compat_checkpoint_fault_callback_changed')
    for name in ('read', 'load', 'recovery'):
        bound = getattr(cp, name)
        need(bound.__func__ is vars(classes['Checkpoint'])[name], 'compat_checkpoint_read_override')
    if kind in ('FirstResearchDIO', 'ForwardResearchDIO') or first_prior:
        routing = cp.routing
        receiver=io._original_io if first_prior else io
        need(type(routing) is types.MethodType and routing.__self__ is receiver and routing.__func__ is classes['ForwardResearchDIO']._routing,
            'compat_checkpoint_routing_binding_changed')
    if kind == 'TypedResearchDIO':
        prior = io._original_io
        if first_prior:
            bound_instance(prior,classes['FirstResearchDIO'])
            bound_instance(prior.checkpoint,classes['RoutingCheckpoint'])
            need(prior.active is None and prior._task is None and cp.routing is prior.checkpoint.routing,
                 'compat_typed_First_original_routing_changed')
            first=modules['qf_d_first_adopt']
            state,head=prior.checkpoint.load()
            need(head is not None,'compat_typed_First_head_required')
            first.lineage(state,io.binding)
            charge=state[first.CONTROL_FIELD]
            need(charge['used_bytes']>=256*1024*1024 and charge['charged_bytes']>=256*1024*1024
                 and charge['refund'] is False,'compat_typed_First_nonzero_charge_retained')
        else:
            bound_instance(prior, classes['LiveResearchDIO'])
            bound_instance(prior.checkpoint, classes['MetadataCheckpoint'])
        need(prior.worker is worker and prior.owner is io.owner and prior.binding == io.binding and prior.scope == io.scope and
            prior.scope_hash == io.scope_hash and prior.checkpoint.path == cp.path and prior.fs is io.fs,
            'compat_typed_original_binding_changed')
        prior_guard = prior.checkpoint.guard
        need(type(prior_guard) is types.MethodType and prior_guard.__self__ is prior and prior_guard.__func__ is classes['ResearchDIO']._guard and
            prior.checkpoint.scope == io.scope and prior.checkpoint.scope_hash == io.scope_hash and
            prior.checkpoint.fault is classes['Checkpoint'].__init__.__defaults__[0], 'compat_typed_original_CP_guard_changed')
    return kind

def qualify_checkpoint(worker, io):
    return qualify_io(worker, io)

def lineage(worker, io, state, head):
    kind = qualify_io(worker, io)
    need(head is not None and state['scope_sha256'] == io.scope_hash, 'compat_real_checkpoint_head_required')
    if kind == 'FirstResearchDIO':
        first = source_module('qf_d_first_adopt')[0]
        first.lineage(state, io.binding)
        need(io.forward_intent == {'maintenance_control_allocation_bytes':io.binding[first.FIELD]['control_allocation']['bytes']},
            'compat_first_control_binding_changed')
    elif kind == 'ForwardResearchDIO':
        forward = source_module('qf_research_d_forward')[0]
        mark = io.binding.get('forward_scope') or {}
        transitions = state.get('scope_transitions') or []
        need(mark.get('schema') == 'original_D_forward_binding_r2' and mark['scope_sha256'] == io.scope_hash and
            mark['original_adopted_at'] == io.binding['adopted_at'] and mark['runtime_profile'] == forward.PROFILE and
            mark['candidate_request_identity'] == forward.INSTALL_ID and transitions and
            transitions[-1]['extension_sha256'] == mark['extension_sha256'] and
            transitions[-1]['old_binding_sha256'] == mark['old_binding_raw_sha256'] and
            transitions[-1]['original_adopted_at'] == io.binding['adopted_at'], 'compat_original_forward_transition_changed')
    elif kind == 'TypedResearchDIO':
        need(io._original_io.checkpoint.load() == (state, head), 'compat_typed_original_head_changed')
        if type(io._original_io) is source_module('qf_d_first_adopt')[0].FirstResearchDIO:
            first=source_module('qf_d_first_adopt')[0]
            first.lineage(state,io.binding)
            need(io.forward_intent==io._original_io.forward_intent=={
                'maintenance_control_allocation_bytes':io.binding[first.FIELD]['control_allocation']['bytes']},
                'compat_typed_First_control_binding_changed')
    cp = source_module('qf_d_storage.checkpoint')[0]
    cp.plain(io.checkpoint.path/'pending.json')
    need(not (io.checkpoint.path/'pending.json').exists(), 'compat_original_pending_retained_unknown')
    return kind

def probe_existing_head(worker):
    """Explicit Main-only read probe; never called by heartbeat or constructors.

    Reads only the existing in-memory config reference and its original files.
    Returns no config, paths, secrets, task body or fabricated checkpoint object.
    """
    lock = worker._research_d_state_lock
    need(lock.acquire(blocking=False), 'compat_recovery_state_busy')
    try:
        need(getattr(worker, '_research_d_io', None) is None and not worker.config.get('current_task'), 'compat_recovery_not_missing_idle')
        handle = getattr(worker, '_instance_lock_handle', None)
        need(handle is not None and not handle.closed, 'compat_recovery_instance_not_owned')
        ref = deepcopy(worker.config.get('research_d_io_binding_ref'))
        if ref is None:
            return {'status':'MISSING_EXISTING_BINDING_REFERENCE', 'needed_config_key':'research_d_io_binding_ref', 'native_qualified':False, 'state_created':False}
        owner = source_module('qf_research_d_owner')[0]
        original = source_module('qf_research_d_io')[0]
        cp = source_module('qf_d_storage.checkpoint')[0]
        binding = owner.read_reference(ref)
        scope = binding['scope']
        need(len(scope['persistent_roots']) == 11 and original.c.scope_identity(scope) == binding['scope_sha256'], 'compat_recovery_scope_not_original_all11')
        directory = Path(str(original.within(binding['checkpoint_root'], scope['persistent_roots']))).absolute()
        cp.plain(directory)
        need(directory.is_dir(), 'compat_recovery_existing_directory_required')
        path = directory/'checkpoint.json'
        cp.plain(path)
        need(path.is_file(), 'compat_recovery_real_head_missing_no_initialization')
        head_raw = owner.read_plain(path, cp.MAX_RECORD)
        reference = cp.decode(head_raw)
        need(Path(reference['path']).name == reference['path'], 'compat_recovery_checkpoint_leaf_required')
        state_raw = owner.read_plain(directory/reference['path'], cp.MAX_RECORD)
        state = cp.decode(state_raw)
        need(original.c.digest(state) == reference['sha256'] and original.c.encoded(state) == state_raw and
            state['scope_sha256'] == binding['scope_sha256'], 'compat_recovery_original_head_hash_changed')
        need(owner.read_plain(path, cp.MAX_RECORD) == head_raw and owner.read_plain(directory/reference['path'], cp.MAX_RECORD) == state_raw and
            owner.read_reference(ref) == binding and worker.config.get('research_d_io_binding_ref') == ref,
            'compat_recovery_terminal_source_or_state_changed')
        cp.plain(directory/'pending.json')
        pending = (directory/'pending.json').exists()
        return {'status':'EXISTING_HEAD_READ_ONLY_RESTORATION_CAPABILITY_REQUIRED' if not pending else 'EXISTING_PENDING_REQUIRES_ORIGINAL_RECONCILIATION',
            'binding_sha256':original.c.digest(binding), 'scope_sha256':binding['scope_sha256'],
            'head_sha256':original.c.digest(reference), 'pending':pending, 'state_created':False,
            'IO_attached':False, 'native_qualified':False, 'new_grant':False, 'charge_released':False}
    finally:
        lock.release()
