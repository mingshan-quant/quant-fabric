"""Main-only r3: unchanged scoped inputs/query, bounded memory diagnostics.

python3 -B report/live_smoke_r3.py --self-test
python3 -B report/live_smoke_r3.py --execute-after-cas

768 MiB is a virtual address-space ceiling, not an RSS allowance. Observed RSS
and peak RSS above 128 MiB fail. Phase samples are not a hard physical-RAM quota.
The prior MemoryError alone does not prove mmap or a production memory defect.
"""
import ast
import hashlib
from pathlib import Path
import runpy
import sys

B = Path(__file__).resolve().parent
R2_SHA = '161137ca0bec7299bb7c8b511fdbd9a93e4a115f853a4e80b876b9ca322dc6ed'

TELEMETRY = r'''
memory_trace = []
memory_failures = []
RSS_CAP = 128*1024*1024
result['schema'] = 'report_readonly_post_cas_smoke_v3'
result['budget'].update(address_space_bytes=768*1024*1024,
    observed_peak_rss_cap_bytes=RSS_CAP, rss_limit_is_kernel_enforced=False)
result['input_and_query_policy'] = 'UNCHANGED_DEPLOYED_READER_NO_SQL_OR_SCOPE_OVERRIDE'
def parse_memory(text):
    value = {}
    for line in text.splitlines():
        key, sep, tail = line.partition(':')
        if sep and key in {'VmSize','VmRSS','VmPeak','VmHWM'}:
            fields = tail.split()
            if len(fields) == 2 and fields[1] == 'kB':
                value[key+'_bytes'] = int(fields[0])*1024
    return value
def sample_memory(phase, location=None):
    with open('/proc/self/status', 'r') as handle:
        raw = handle.read(16384)
    value = parse_memory(raw)
    if not all(k in value for k in ('VmSize_bytes','VmRSS_bytes','VmPeak_bytes','VmHWM_bytes')):
        raise RuntimeError('PROCESS_MEMORY_METADATA_UNAVAILABLE')
    value['ru_peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    value.update(phase=phase, elapsed_seconds=round(time.monotonic()-started,6))
    if location:
        value['location'] = location
    if len(memory_trace) < 96:
        memory_trace.append(value)
    else:
        memory_trace[-1] = value
    if max(value['VmRSS_bytes'],value['VmHWM_bytes'],value['ru_peak_rss_bytes']) > RSS_CAP:
        raise RuntimeError('SMOKE_OBSERVED_RSS_LIMIT')
    return value
last_phase = {}
traced_names = {'read_canonical','collect_snapshot','project_events','_projection_row',
                'collect_auxiliary','project_report','build_dimensions'}
def phase_trace(frame, event, arg):
    if frame.f_code.co_filename not in EXPECTED or frame.f_code.co_name not in traced_names:
        return None
    location = {'path': frame.f_code.co_filename, 'function': frame.f_code.co_name,
                'line': frame.f_lineno}
    key = id(frame)
    if event == 'call':
        sample_memory('ENTER_'+frame.f_code.co_name, location)
    elif event == 'line' and frame.f_code.co_name == 'read_canonical':
        phase = frame.f_locals.get('stage')
        if isinstance(phase,str) and phase != last_phase.get(key):
            last_phase[key] = phase
            sample_memory(phase, location)
    elif event == 'exception' and issubclass(arg[0], MemoryError):
        memory_failures.append(dict(location, error_class=arg[0].__name__))
        sample_memory('MEMORY_ERROR', location)
    elif event == 'return':
        sample_memory('RETURN_'+frame.f_code.co_name, location)
        last_phase.pop(key,None)
    return phase_trace
sample_memory('BEFORE_DEPLOYED_IMPORTS')
'''

FINAL = r'''
sys.settrace(None)
try:
    final_memory = sample_memory('FINAL')
    maps = Path('/proc/self/maps')
    with maps.open('r') as handle:
        text_maps = handle.read(512*1024+1)
    mapped = 0
    if len(text_maps) <= 512*1024:
        for line in text_maps.splitlines():
            parts = line.split(None,5)
            if len(parts) == 6 and parts[5] in {
                    str(R/'14_ledgers/v8_canonical_core.sqlite3'),
                    str(R/'14_ledgers/v8_canonical_core.sqlite3-wal'),
                    str(R/'14_ledgers/v8_canonical_core.sqlite3-shm')}:
                lo,hi = parts[0].split('-'); mapped += int(hi,16)-int(lo,16)
        result['canonical_mapped_bytes_at_final'] = mapped
    else:
        result['canonical_mapped_bytes_at_final'] = None
    result['resource_comparison'] = {
        'prior_as_cap_bytes': 256*1024*1024,
        'prior_peak_rss_bytes': 37257216,
        'prior_failure_phase': 'ACTUAL_COLLECT_AND_BUILD',
        'prior_exact_allocation_or_mmap_cause': 'UNKNOWN_NOT_RECORDED',
        'vm_peak_exceeds_prior_as_cap': final_memory['VmPeak_bytes'] > 256*1024*1024,
        'observed_peak_rss_within_128_mib': max(final_memory['VmHWM_bytes'],final_memory['ru_peak_rss_bytes']) <= RSS_CAP,
        'causal_claim': 'CURRENT_VM_PRESSURE_EVIDENCE_ONLY_NOT_PROOF_OF_PRIOR_EXACT_FAILURE'}
    if result.get('checks') is not None:
        result['checks']['observed_peak_rss_within_128_mib'] = True
except Exception as memory_error:
    result.update(status='FAIL', memory_diagnostic_error_class=type(memory_error).__name__)
result['memory_trace'] = memory_trace
result['memory_error_locations'] = memory_failures[:16]
'''


def successor():
    path = B/'live_smoke_r2.py'
    assert hashlib.sha256(path.read_bytes()).hexdigest() == R2_SHA, 'R2_IDENTITY_DRIFT'
    r2 = runpy.run_path(str(path), run_name='immutable_r2_definition_only')
    module = r2['successor']()
    tree = ast.parse(module['REMOTE_CODE'])
    replaced = 0
    for node in tree.body:
        if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call):
            call = node.value
            if (isinstance(call.func,ast.Attribute) and call.func.attr == 'setrlimit'
                    and isinstance(call.args[0],ast.Attribute) and call.args[0].attr == 'RLIMIT_AS'):
                call.args[1] = ast.parse('(768*1024*1024,768*1024*1024)',mode='eval').body
                replaced += 1
        if isinstance(node,ast.Try):
            # Install after the existing readiness and CAS checks, immediately before imports.
            for index, item in enumerate(node.body):
                if isinstance(item,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='modules' for t in item.targets):
                    node.body[index:index] = ast.parse(TELEMETRY).body
                    break
            for index, item in enumerate(node.body):
                if isinstance(item,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='observed' for t in item.targets):
                    node.body[index:index] = ast.parse("sample_memory('BEFORE_COLLECT'); sys.settrace(phase_trace)").body
                    break
            # Early readiness/CAS failure never defined telemetry; preserve its original FAIL.
            node.finalbody.insert(0,ast.parse("if 'memory_trace' in globals():\n"+
                '\n'.join('    '+line for line in FINAL.splitlines())).body[0])
    assert replaced == 1
    code = ast.unparse(ast.fix_missing_locations(tree))
    compile(code,'guarded_stdin_smoke_r3','exec')
    module['REMOTE_CODE'] = code
    module['main'].__globals__.update(REMOTE_CODE=code,__file__=str(Path(__file__).resolve()))
    return module,r2


def self_test():
    module,r2 = successor()
    assert r2['self_test']() == 0
    tree=ast.parse(TELEMETRY)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='parse_memory')
    env={};exec(compile(ast.Module(body=[fn],type_ignores=[]),'memory_parser_fixture','exec'),env)
    parsed=env['parse_memory']('Name: safe\nVmSize: 300000 kB\nVmRSS: 37000 kB\nVmPeak: 310000 kB\nVmHWM: 38000 kB\n')
    assert parsed['VmSize_bytes'] > 256*1024*1024
    assert parsed['VmRSS_bytes'] < 128*1024*1024
    assert max(parsed['VmRSS_bytes'],parsed['VmHWM_bytes']) < 128*1024*1024
    assert env['parse_memory']('VmRSS: 131073 kB')['VmRSS_bytes'] > 128*1024*1024
    assert env['parse_memory']('VmRSS: UNKNOWN') == {}
    # All deployed source bytes, SQL, authorization and input selection remain untouched.
    assert len(module['expected_hashes']()) == 3
    assert "resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024)" in module['REMOTE_CODE']
    print('PASS r3: memory parser, VM/RSS distinction, RSS refusal boundary, embedded syntax, same three source hashes')
    print('r3_sha256='+hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    print('No Hub execution. Prior failure cause remains unproven; Main runs once for phase/VM evidence.')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        raise SystemExit(self_test())
    raise SystemExit(successor()[0]['main']())
