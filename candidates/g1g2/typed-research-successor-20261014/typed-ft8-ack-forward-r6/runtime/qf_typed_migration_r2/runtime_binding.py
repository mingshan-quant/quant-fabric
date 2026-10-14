"""Actual read-only original READY/candidate routing; no caller READY assertion."""
from pathlib import Path
import importlib
from qf_typed_engine_r1.source import need, read_source, checked_function
from .contract import within

PINS = {
 'qf_freqtrade_runtime_binding': 'c643b4d49e9e6813fc710b97bb1ac0169d6bbb33c643f84722f40e20a08fae19',
 'qf_freqtrade_candidate_observation': '41d1f36736a854ad7bedeb3537a04395035409cf7cda635d07e02639910c8f90',
 'qf_freqtrade_staged_upgrade': 'a03a98aedae0eba3aad627a8ebaa5364839fcc084a4615133310b0142de745fc'}

def modules():
    out = {name: importlib.import_module(name) for name in PINS}
    for name, module in out.items(): read_source(module.__file__, PINS[name])
    for name in ('task_profile','resolve_runtime_binding','read_runtime_binding'):
        checked_function(out['qf_freqtrade_runtime_binding'], PINS['qf_freqtrade_runtime_binding'], name)
    for name in ('_package_inputs','_candidate_observation'):
        checked_function(out['qf_freqtrade_candidate_observation'], PINS['qf_freqtrade_candidate_observation'], name)
    return out

def resolve(worker, io, task):
    """All records come from the actual accepted package, not task fields.

    Original volume() reads the already admitted fixed D root through Win32
    handles; no shell, task, Provider, directory or file is created here.
    """
    m = modules(); binding = m['qf_freqtrade_runtime_binding']
    observation = m['qf_freqtrade_candidate_observation']
    staged = m['qf_freqtrade_staged_upgrade']
    need(binding.task_profile(task['params']) == binding.PROFILE, 'typed_runtime_profile')
    reads = observation._Reads()
    policy, request, receipt, contract, candidate, files = observation._package_inputs(worker, reads)
    observed = observation._candidate_observation(policy, request, receipt, contract, candidate, files, reads)
    # Existing source-owned sampler backend supplies actual native volume facts.
    sampler = importlib.import_module('qf_d_storage.sampler')
    read_source(sampler.__file__, SAMPLER_SHA)
    handles = sampler.WindowsHandles(); handle = None; error = None
    try:
        handle = handles.open('D:\\')
        volume = handles.volume(handle)
        need(volume['drive_type'] == 3 and volume['filesystem'].upper() == 'NTFS', 'typed_fixed_D_volume')
        route = binding.read_runtime_binding(binding.PROFILE, policy=policy, request=request,
            receipt=receipt, ready_sha256=observed['ready_sha256'], task_id=task['task_id'],
            observed_volume_id=volume['volume_id'])
    except BaseException as exc: error = exc
    finally:
        if handle is not None and not handles.k.CloseHandle(handle) and error is None:
            error = ValueError('typed_migration_r2:native_volume_close_unknown')
    if error is not None: raise error
    need(route['version'] == '2026.9' and route['source_readonly_required'] is True,
         'typed_route_version_and_readonly')
    need(len(io.scope['persistent_roots']) == 11, 'typed_full_original_scope')
    for path in (route['candidate_path'], route['workspace'], *route['layout'].values()):
        within(path, io.scope['persistent_roots'])
    # The original verifier already binds all actual installed source/READY
    # records. Requalify helper source before returning the selected route.
    modules()
    return route

SAMPLER_SHA = '4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865'
