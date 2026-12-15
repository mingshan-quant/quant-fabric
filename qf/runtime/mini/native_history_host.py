"""Finite, no-key historical child within the existing Mini Host monitor.

The original journal owns work; this is custody of one existing RUNNING
request, not a queue or a claim mechanism. Unknown create/start outcomes are
inspected under their original name/CID, never restarted from a timeout.
"""
from copy import deepcopy
from contextlib import contextmanager
import os
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import time


ROOT = '/qf/runtime'
SCHEMA = 'QF_NATIVE_HISTORY_HOST_V1'
FREQAI_DEPS_TARGET = '/deps'
FREQAI_DEPS_VOLUME = 'qf-r159-freqai-deps-py314-arm64'
PYTHON_BOOTSTRAP = ("import sys,json;from pathlib import Path;"
    "sys.path[:0]=['/qf/runtime','/qf/runtime/producer','/qf/runtime/runner',"
    "'/freqtrade','/home/ftuser/.local/lib/python3.14/site-packages','/deps'];")
CHILD_CODE = (PYTHON_BOOTSTRAP+
    "from producer import freqai_historical_run as N;"
    "raise SystemExit(N.run_request(Path('/qf/runtime'),sys.argv[1],sys.argv[2]))")
READ_CODE = (PYTHON_BOOTSTRAP+
    "from producer import freqai_historical_run as N;"
    "read=getattr(N,'host_read_view_with_terminal',N.host_read_view);"
    "print(json.dumps(read(Path('/qf/runtime')),sort_keys=True))")
READ_SLOT_CODE = (PYTHON_BOOTSTRAP+
    "from producer import freqai_historical_run as N;"
    "read=getattr(N,'host_read_view_with_terminal',N.host_read_view);"
    "print(json.dumps(read(Path('/qf/runtime'),int(sys.argv[1])),sort_keys=True))")
READ_PLAN_MEMORY_CODE = PYTHON_BOOTSTRAP + """
from producer import freqai_historical_run as N

root = Path('/qf/runtime')
name, request_pin = sys.argv[1:]
request = N.read_host_request(root, name=name, sha=request_pin)
if request is None:
    raise ValueError('history_plan_memory_request_missing')
original = N._request(root, request)
_, running = N._running(root, name, original['spec'], running_id=request['running_record_id'],
                       terminal=request['phase'] == 'EXITED')
admission = running['result']['resource_admission']
budget = admission['history_cohort_budget']
body = {key: value for key, value in budget.items() if key != 'sha256'}
core = N.F._core_supply(root)
if (core.digest(core.canonical(body)) != budget['sha256']
        or budget['source_manifest_sha256'] != request['source_manifest_sha256']):
    raise ValueError('history_plan_memory_budget_changed')
print(json.dumps({'request_sha256': request_pin, 'running_record_id': running['record_id'],
    'plan_sha256': original['plan']['sha256'], 'memory_bytes': budget['identity']['child_memory'],
    'nano_cpus': budget['identity']['child_cpu'], 'budget_slots': budget['slots'],
    'capacity': admission['safe_concurrency'], 'active': admission['history_active_children'],
    'additional': admission['history_additional_children'], 'ok': admission['ok']}, sort_keys=True))
"""
COMPLETE_CODE = (PYTHON_BOOTSTRAP+
    "from producer import freqai_historical_run as N;"
    "print(json.dumps(N.host_complete(Path('/qf/runtime'),sys.argv[1],"
    "json.loads(sys.argv[2])),sort_keys=True))")
COARSE_PANEL_CODE = (PYTHON_BOOTSTRAP+
    "from producer import generated_history_supply as S;"
    "print(json.dumps(S.receive_coarse_panel(Path('/qf/runtime'),sys.stdin.buffer,"
    "sys.argv[1],sys.argv[2]),sort_keys=True))")
DEVELOPMENT_COARSE_PANEL_CODE = (PYTHON_BOOTSTRAP+
    "from inspect import signature;"
    "from producer import generated_history_supply as S;"
    "scope='DEVELOPMENT_FINE_ONLY';"
    "f=S.receive_coarse_panel;"
    "reply=f(Path('/qf/runtime'),sys.stdin.buffer,sys.argv[1],sys.argv[2],selection_scope=scope)"
    " if 'selection_scope' in signature(f).parameters else "
    "dict(state='WAIT_FINE_DEVELOPMENT_RESIDENT',packet_sha256=sys.argv[1]);"
    "print(json.dumps(reply,sort_keys=True))")


def need(value, reason):
    if not value:
        raise ValueError(reason)


def unique_fields(rows, reason):
    result = dict(rows)
    need(len(result) == len(rows), reason)
    return result


def environment(rows):
    return unique_fields([row.split('=',1) for row in rows], 'history_duplicate_environment')


def pointer(value, manifest):
    fields = {'schema', 'experiment_id', 'registration_record_id', 'running_record_id',
        'recipe_key', 'source_manifest_sha256', 'request', 'phase', 'host_exit'}
    need(type(value) is dict and set(value) == fields and value['schema'] == SCHEMA,
         'history_pointer_shape')
    need(value['phase'] in ('REQUESTED', 'EXITED')
         and value['source_manifest_sha256'] == manifest, 'history_pointer_source')
    for key in ('registration_record_id', 'running_record_id', 'recipe_key'):
        need(re.fullmatch('[a-f0-9]{64}', str(value[key])), 'history_pointer_identity')
    name = value['experiment_id']
    need(re.fullmatch('[A-Za-z0-9_-]{1,160}', str(name)), 'history_experiment_identity')
    pin = value['request']
    need(type(pin) is dict and set(pin) == {'path', 'bytes', 'sha256'}
         and pin['path'] == ROOT+'/records/'+name+'/native_history/REQUEST.json'
         and type(pin['bytes']) is int and 0 < pin['bytes'] <= 65536
         and re.fullmatch('[a-f0-9]{64}', str(pin['sha256'])), 'history_request_pin')
    return value


def child_name(request):
    return 'qf-native-history-'+request['running_record_id'][:24]


def child_mounts(parent, request, cache=None):
    """Same named source/DATA and original lock inodes, no signer/transport."""
    table = {row['Target']: row for row in parent['HostConfig']['Mounts']}
    targets = (ROOT, ROOT+'/config', ROOT+'/freeze', ROOT+'/state', ROOT+'/records')
    need(all(key in table for key in targets), 'history_parent_mounts_missing')
    result = []
    for target in targets:
        row = deepcopy(table[target])
        need(row['Type'] == 'volume' and not row.get('BindOptions')
             and set(row) <= {'Type', 'Source', 'Target', 'ReadOnly', 'VolumeOptions'},
             'history_parent_mount_kind')
        row['ReadOnly'] = True
        result.append(row)
    if FREQAI_DEPS_TARGET in table:
        deps = table[FREQAI_DEPS_TARGET]
        need(deps['Type'] == 'volume' and deps['Source'] == FREQAI_DEPS_VOLUME
             and deps.get('ReadOnly') is True and not deps.get('BindOptions')
             and set(deps) <= {'Type','Source','Target','ReadOnly','VolumeOptions'}
             and not deps.get('VolumeOptions', {}).get('Subpath'),
             'history_parent_freqai_dependencies')
        result.append(deepcopy(deps))
    records = table[ROOT+'/records']
    subpath = records.get('VolumeOptions', {}).get('Subpath')
    need(type(subpath) is str and subpath == 'runtime/records', 'history_records_subpath')
    output = deepcopy(records)
    output.update(Target=ROOT+'/records/'+request['experiment_id']+'/native_history')
    # Docker's Mount JSON omits false ReadOnly; retain an exact full-tree
    # comparison rather than normalize unknown fields after inspection.
    output.pop('ReadOnly', None)
    output['VolumeOptions'] = dict(records['VolumeOptions'],
        Subpath=subpath+'/'+request['experiment_id']+'/native_history')
    result.append(output)
    if cache is not None:
        need(type(cache) is dict and set(cache) == {
            'parent_experiment_id','model_identifier','request_sha256'}
            and cache['request_sha256'] == request['request']['sha256']
            and re.fullmatch('[A-Za-z0-9_-]{1,160}',str(cache['parent_experiment_id']))
            and cache['parent_experiment_id'] != request['experiment_id']
            and re.fullmatch('[A-Za-z0-9_-]{1,160}',str(cache['model_identifier'])),
            'history_prediction_cache_mount_binding')
        suffix = '/native_history/user_data/models/'+cache['model_identifier']+'/backtesting_predictions'
        predictions = deepcopy(records)
        predictions.update(Target=ROOT+'/records/'+request['experiment_id']+suffix,ReadOnly=True)
        predictions['VolumeOptions'] = dict(records['VolumeOptions'],
            Subpath=subpath+'/'+cache['parent_experiment_id']+suffix)
        result.append(predictions)
    return result


def child_environment(parent):
    public = {'QF_NODE_SOURCE_MANIFEST_SHA256', 'QF_NATIVE_SOURCE_COMMIT',
        'QF_NATIVE_SOURCE_TAG', 'QF_NATIVE_TEST_POLICY_SHA256', 'QF_NATIVE_ENGINE_IMAGE',
        'QF_PUBLIC_CACHE_DIR', 'QF_PUBLIC_FREEZE', 'QF_THIN_DATA_DIR', 'QF_THIN_ROOT'}
    current = environment(parent['Config']['Env'])
    result = {key: current[key] for key in public if key in current}
    need('QF_NODE_SOURCE_MANIFEST_SHA256' in result, 'history_parent_source_missing')
    result.update(QF_NATIVE_TEST_RESIDENT='1', QF_NATIVE_TEST_OFFLINE_ONCE='1',
        QF_LOCAL_RESEARCH_ONLY='1', QF_RESEARCH_CONCURRENCY='1', QF_NATIVE_HISTORY_HOST='0')
    return result


def child_labels(request):
    return {'com.quant-fabric.native-history': SCHEMA,
        'com.quant-fabric.native-history.running': request['running_record_id'],
        'com.quant-fabric.native-history.request': request['request']['sha256'],
        'com.quant-fabric.native-history.source': request['source_manifest_sha256']}


def create_arguments(parent, request, image, cache=None, *, host_limits=None, memory_swap=None):
    """No request-supplied command, mount, environment or resource parameter."""
    # Standalone descriptor bootstrap retains its original CLI arguments.
    memory, cpus = '4g', '2'
    if host_limits is not None:
        memory = str(host_limits['Memory'])
        cores, fraction = divmod(host_limits['NanoCpus'], 1_000_000_000)
        cpus = f'{cores}.{fraction:09d}'.rstrip('0').rstrip('.')
    args = ['create', '--pull', 'never', '--platform', 'linux/arm64',
        '--name', child_name(request), '--hostname', 'qf-native-history',
        '--network', 'none', '--add-host', 'qf-public-egress:127.0.0.1',
        '--read-only', '--user', '1000:1000', '--cap-drop', 'ALL',
        '--security-opt', 'no-new-privileges', '--memory', memory, '--cpus', cpus,
        '--pids-limit', '128', '--restart', 'no', '--workdir', ROOT,
        '--tmpfs', '/tmp:rw,nosuid,nodev,size=268435456',
        '--entrypoint', '/usr/local/bin/python3.14']
    if memory_swap is not None:
        args += ['--memory-swap', str(memory_swap)]
    for row in child_mounts(parent, request, cache):
        options = row.get('VolumeOptions', {})
        subpath = options.get('Subpath', '')
        need(re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,150}', row['Source'])
             and type(subpath) is str and not subpath.startswith('/')
             and '..' not in Path(subpath).parts and ',' not in subpath,
             'history_named_mount_argument')
        value = 'type=volume,src='+row['Source']+',dst='+row['Target']
        if options.get('NoCopy') is True:
            value += ',volume-nocopy'
        if subpath:
            value += ',volume-subpath='+subpath
        if row.get('ReadOnly', False):
            value += ',readonly'
        args += ['--mount', value]
    for key, value in sorted(child_environment(parent).items()):
        args += ['--env', key+'='+value]
    for key, value in sorted(child_labels(request).items()):
        args += ['--label', key+'='+value]
    return args+[image, '-I', '-B', '-c', CHILD_CODE,
                 request['request']['path'], request['request']['sha256']]


def expected_descriptor(contract, parent, request, image, cache=None):
    """Substitute only the original attempt identity in a cold-tested descriptor."""
    need(type(contract) is dict and set(contract) == {'schema', 'Config', 'HostConfig'}
         and contract['schema'] == 'QF_NATIVE_HISTORY_CHILD_DESCRIPTOR_V1',
         'history_descriptor_schema')
    config, host = deepcopy(contract['Config']), deepcopy(contract['HostConfig'])
    config['Cmd'] = ['-I', '-B', '-c', CHILD_CODE,
                     request['request']['path'], request['request']['sha256']]
    config['Labels'] = child_labels(request)
    host['Mounts'] = child_mounts(parent, request, cache)
    need(config['Image'] == image and config['User'] == '1000:1000'
         and config['Entrypoint'] == ['/usr/local/bin/python3.14']
         and config['WorkingDir'] == ROOT and not config['OpenStdin']
         and not config['StdinOnce'] and not config['Tty']
         and not config.get('ExposedPorts') and not config.get('Volumes'),
         'history_child_command_contract')
    env = environment(config['Env'])
    wanted = child_environment(parent)
    need({key: value for key, value in env.items() if key.startswith('QF_')} == wanted,
         'history_child_public_environment')
    need(host['NetworkMode'] == 'none' and host['ReadonlyRootfs'] is True
         and host['Privileged'] is False and host['CapDrop'] == ['ALL']
         and not host['CapAdd'] and host['RestartPolicy'] == {'Name': 'no', 'MaximumRetryCount': 0}
         and host['AutoRemove'] is False and host['PidsLimit'] == 128
         and type(host['Memory']) is int and 6*1024**2 <= host['Memory'] < 2**63
         and type(host['NanoCpus']) is int and 0 < host['NanoCpus'] < 2**63
         and (host.get('OomKillDisable') is None or host.get('OomKillDisable') is False)
         and host['ExtraHosts'] == ['qf-public-egress:127.0.0.1']
         and host['SecurityOpt'] == ['no-new-privileges']
         and not any(host.get(key) for key in ('Binds', 'Devices', 'DeviceRequests',
             'PortBindings', 'VolumesFrom', 'Links'))
         and host.get('IpcMode') == 'private'
         and not any(host.get(key) for key in ('PidMode', 'UTSMode', 'UsernsMode')),
         'history_child_isolation_contract')
    return {'Config': config, 'HostConfig': host}


def verify_container(value, expected, name, image):
    need(value['Name'] == '/'+name and value['Image'] == image,
         'history_container_identity')
    # Compare every Config/HostConfig leaf, including unanticipated new fields.
    config, host = deepcopy(expected['Config']), deepcopy(expected['HostConfig'])
    # The finite Docker lifecycle probe observed precisely false -> null
    # after start, with identical fixed creation parameters. Never accept
    # true, a pre-start difference, or another unlisted descriptor change.
    transitions = []
    if value['Config'].get('Env') != config.get('Env'):
        # Independent fixed creates observed Docker reordering Env only.
        # Duplicate keys, changed values or any added/missing key still fail.
        need(environment(value['Config']['Env']) == environment(config['Env']),
             'history_full_container_environment_changed')
        config['Env'] = value['Config']['Env']
        transitions.append({'path':'/Config/Env','change':'ORDER_ONLY_EXACT_KEYS_AND_VALUES'})
    state = value['State']
    if host.get('Dns') != value['HostConfig'].get('Dns'):
        # Docker may report the omitted default DNS setting as an empty list
        # after a network-isolated child has started. Preserve strictness for
        # every non-default DNS value, network mode, and pre-start descriptor.
        actual_dns = value['HostConfig'].get('Dns')
        need(host.get('NetworkMode') == 'none'
             and state.get('Status') in ('running', 'exited')
             and state.get('StartedAt') and not state['StartedAt'].startswith('0001-')
             and ((host.get('Dns') is None and actual_dns == [])
                  or (host.get('Dns') == [] and actual_dns is None)),
             'history_full_container_dns_changed')
        host['Dns'] = actual_dns
        transitions.append({'path':'/HostConfig/Dns','change':'EMPTY_DEFAULT_NULL_LIST_AFTER_START'})
    if (host.get('OomKillDisable') is False and value['HostConfig'].get('OomKillDisable') is None
            and state.get('Status') in ('running','exited')
            and state.get('StartedAt') and not state['StartedAt'].startswith('0001-')):
        host['OomKillDisable'] = None
        transitions.append({'path':'/HostConfig/OomKillDisable','before':False,'after':None})
    need(value['Config'] == config and value['HostConfig'] == host,
         'history_full_container_descriptor_changed')
    mounts = {row['Destination']: (row.get('Name'), row['RW']) for row in value['Mounts']}
    wanted = {row['Target']: (row['Source'], not row.get('ReadOnly', False))
              for row in expected['HostConfig']['Mounts']}
    need(mounts == wanted, 'history_actual_mounts_changed')
    return transitions


def slot_policy(contract, maximum):
    """Cold builder: derive the child cost from the same #599 descriptor used for create."""
    host=contract['HostConfig']
    memory,cpu=host['Memory'],host['NanoCpus']
    need(type(maximum) is int and maximum>0 and type(memory) is int and 6*1024**2<=memory<2**63
         and type(cpu) is int and 0<cpu<2**63,'history_slot_resources')
    return json.dumps(dict(maximum=maximum,memory_bytes=memory,nano_cpus=cpu),sort_keys=True,separators=(',',':'))


@contextmanager
def _history_start(root, pin):
    """Hold the shared release-directory lock until Docker's start outcome is recorded."""
    import fcntl
    fd = os.open(root.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        def check():
            st = os.fstat(fd)
            release = root.lstat()
            need(root.resolve(strict=True) == root and os.path.samestat(st, root.parent.lstat())
                 and (release.st_dev, release.st_ino) == pin and st.st_uid == release.st_uid == os.getuid()
                 and not (st.st_mode | release.st_mode) & 0o022, 'history_start_gate_changed')
        check()
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        check()
        yield check
    finally:
        os.close(fd)


def _engine_time(text):
    """Compare the daemon's own clock without losing sub-microsecond order."""
    error = 'history_child_exit_unknown'
    match = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z', text or '')
    need(match and not text.startswith('0001-'), error)
    return datetime.fromisoformat(match[1]), int((match[2] or '').ljust(9, '0'))


def _returned_start(value, slot, result):
    """Record one returned command. This never settles the request or permits a second start."""
    import hashlib
    s = value['State']
    zero = '0001-01-01T00:00:00Z'
    cid, created = slot['container_id'], value.get('Created')
    if not (type(result.returncode) is int and result.returncode == 1 and result.stdout == b''
            and result.args[-2:] == ['start', cid] and value.get('Id') == cid
            and type(created) is str and s.get('Status') == 'created'
            and all(s.get(k) is False for k in ('Running', 'Dead', 'Restarting', 'Paused', 'OOMKilled'))
            and s.get('StartedAt') == s.get('FinishedAt') == zero and s.get('Error') == ''
            and all(type(v) is int and v == 0 for v in (s.get('Pid'), s.get('ExitCode'), value.get('RestartCount')))):
        return None
    _engine_time(created)
    record = ['start', cid, slot['request_sha256'], slot['running_record_id'],
              slot['start_source'], slot['start_intent_ns'], created, 1]
    return hashlib.sha256((json.dumps(record, separators=(',', ':'))+'\n').encode()).hexdigest()


def _retirement(call, slot, request):
    """Only destruction fences a missing CID. Never infer a job result from disappearance."""
    import hashlib
    error = 'history_retirement_unconfirmed'
    cid, name = slot['container_id'], child_name(request)
    started, until = slot.get('start_intent_ns'), int(time.time())
    need(type(started) is int and 0 < started < until * 10**9
         and slot.get('name') == name and slot.get('request_sha256') == request['request']['sha256']
         and slot.get('running_record_id') == request['running_record_id']
         and slot.get('start_source') == request['source_manifest_sha256'], error)

    def read(args):
        result = call(args, timeout=2)
        need(result.returncode == 0 and result.stderr == b''
             and type(result.stdout) is bytes and len(result.stdout) <= 16384, error)
        return result.stdout

    info = ['info', '--format', '{{.ID}}']
    daemon = read(info)
    need(re.fullmatch(rb'[a-zA-Z0-9:_-]{12,128}\n', daemon), error)
    raw = read(['events', '--since', str(started // 10**9), '--until', str(until),
                '--filter', 'type=container', '--filter', 'event=destroy',
                '--filter', 'container='+cid, '--format', '{{json .}}'])
    try:
        event = json.loads(raw, object_pairs_hook=lambda rows: unique_fields(rows, error))
    except (ValueError, RecursionError):
        raise ValueError(error) from None
    need(type(event) is dict and event.get('Type') == 'container' and event.get('Action') == 'destroy'
         and event.get('scope') == 'local' and type(event.get('Actor')) is dict, error)
    actor, stamp = event['Actor'], event.get('timeNano')
    attrs = actor.get('Attributes')
    need(actor.get('ID') == cid and type(stamp) is int and started < stamp < until * 10**9
         and event.get('time') == stamp // 10**9 and type(attrs) is dict and attrs.get('name') == name
         and all(attrs.get(k) == v for k, v in child_labels(request).items()), error)
    for key in ('id='+cid, 'name=^/'+name+'$'):
        need(read(['ps', '-a', '--no-trunc', '--filter', key, '--format', '{{.ID}}']) == b'', error)
    need(read(info) == daemon, error)
    # Persist only the bound observation, never raw event attributes or daemon diagnostics.
    record = ['destroy', daemon[:-1].decode('ascii'), cid, name, slot['running_record_id'],
              slot['request_sha256'], slot['start_source'], started, stamp, until]
    return dict(daemon=record[1], destroyed_ns=stamp, observed_until=until,
                sha256=hashlib.sha256((json.dumps(record, separators=(',', ':'))+'\n').encode()).hexdigest())


class Monitor:
    """One original Host's custody; original Loop/journal still own all claims."""
    def __init__(self, *, parent, contract, image, call, inspect, state, persist):
        self.plan_memory = contract.get('plan_memory')
        self.parent, self.image = parent, image
        self.contract = contract
        if 'plan_memory' in contract:
            self.contract = {key: value for key, value in contract.items() if key != 'plan_memory'}
            scope = self.plan_memory
            normal = self.contract['HostConfig']
            need(type(scope) is dict and set(scope) == {'experiment_id', 'plan_sha256', 'memory_bytes'}
                 and re.fullmatch('[A-Za-z0-9_-]{1,160}', str(scope['experiment_id']))
                 and re.fullmatch('[a-f0-9]{64}', str(scope['plan_sha256']))
                 and type(scope['memory_bytes']) is int
                 and 6 * 1024**2 <= scope['memory_bytes'] < normal['Memory']
                 and normal['MemorySwap'] == normal['Memory'] * 2,
                 'history_plan_memory_scope')
        self.call, self.inspect, self.state, self.persist = call, inspect, state, persist
        self.next_read = 0
        self.slot = 'native_history'
        self.slot_cursor = 0
        self.next_retirement = {}
        self.release = Path(__file__).absolute().parent
        st = self.release.lstat()
        self.release_pin = (st.st_dev, st.st_ino)
        # An installed file alone cannot attest to a live controller.
        import fcntl
        import weakref
        witness = os.open(__file__, os.O_RDONLY | os.O_NOFOLLOW)
        weakref.finalize(self, os.close, witness)
        # A backup without a live witness probes this inode briefly. Only retry
        # that lock, never a Docker call or a business request.
        for attempt in range(3):
            try:
                fcntl.flock(witness, fcntl.LOCK_SH | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if attempt == 2:
                    raise
                time.sleep(.01)

    def _save(self, **changes):
        value = dict(self.state.get(self.slot, {}), **changes)
        if value != self.state.get(self.slot):
            self.state[self.slot] = value
            self.persist(self.state)
        return self.state[self.slot]

    def _reader(self, code, *args):
        result = self.call(['exec', self.parent['Id'], '/usr/local/bin/python3.14',
                            '-I', '-B', '-c', code, *args], timeout=20)
        need(result.returncode == 0 and len(result.stdout) <= 65536,
             'history_original_reader_unknown')
        return json.loads(result.stdout)

    def publish_coarse_panel(self, directory, exported):
        """Deliver original public files to the verified resident's existing campaign."""
        directory = Path(directory)
        need(directory.is_absolute() and directory.resolve() == directory,
             'history_coarse_book_directory')
        files = [(directory / name, name) for name in ('PACKET.json', 'RECEIPT.json')]
        fee_count=exported.get('fee_evidence_files',0)
        need(type(fee_count)is int and fee_count in (0,2),'history_coarse_fee_evidence_count')
        if fee_count:
            files += [(directory / name,name) for name in ('FEE_BINDING.json','FEE_HOST_STATE.json')]
        futures = directory / 'futures'
        need(futures.is_dir() and not futures.is_symlink(), 'history_coarse_book_futures')
        files += [(path, 'futures/' + path.name) for path in sorted(futures.iterdir())]
        need(len(files) == exported['files'] + 2 + fee_count and len(files) <= 512, 'history_coarse_book_members')
        payload = io.BytesIO()
        limit = 64 * 1024 * 1024
        with tarfile.open(fileobj=payload, mode='w', format=tarfile.USTAR_FORMAT) as archive:
            for path, name in files:
                need(path.resolve() == path and path.is_file()
                     and 0 < path.stat().st_size <= limit - payload.tell(), 'history_coarse_book_member')
                archive.add(path, arcname=name, recursive=False)
        raw = payload.getvalue()
        need(len(raw) <= limit, 'history_coarse_book_bound')
        development = exported.get('selection_scope') == 'DEVELOPMENT_FINE_ONLY'
        code = DEVELOPMENT_COARSE_PANEL_CODE if development else COARSE_PANEL_CODE
        result = self.call(['exec', '-i', self.parent['Id'], '/usr/local/bin/python3.14',
                            '-I', '-B', '-c', code, exported['packet_sha256'],
                            exported['receipt_sha256']], input=raw, timeout=35)
        need(result.returncode == 0 and 0 < len(result.stdout) <= 4096,
             'history_coarse_book_publish_unknown')
        reply = json.loads(result.stdout)
        need(reply.get('packet_sha256') == exported['packet_sha256']
             and (reply.get('state') in ('FINE_COARSE_BOOK_DELIVERED', 'WAIT_EXISTING_FINE_CAMPAIGN',
                                         'WAIT_FINE_PUBLICATION_CONTROL')
                  or development and reply.get('state') == 'WAIT_FINE_DEVELOPMENT_RESIDENT'),
             'history_coarse_book_reply')
        if reply['state'] == 'FINE_COARSE_BOOK_DELIVERED':
            need(reply.get('receipt_sha256') == exported['receipt_sha256']
                 and reply.get('members') == len(files)
                 and (not development or reply.get('selection_scope') == exported['selection_scope']),
                 'history_coarse_book_reply_binding')
        return reply

    def tick(self):
        """Bounded steps in the existing monitor; no new timer or start loop."""
        if time.monotonic() < self.next_read:
            return
        self.next_read = time.monotonic()+10
        try:
            self._tick()
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
            # Do not terminate the original monitor, signer, or business child.
            self._save(observation='INSPECT_ORIGINAL_NO_RESTART',
                reason=str(error)[:160] if isinstance(error, ValueError) else type(error).__name__)

    def _tick(self):
        self.slot = 'native_history'
        view = self._reader(READ_CODE)
        if type(view) is dict and 'history_slots' in view:
            indices=view['history_slots']
            need(type(indices) is list and indices and all(type(n) is int and n > 0 for n in indices)
                 and indices==sorted(set(indices)),'history_slot_directory')
        elif isinstance(view,list):
            # Prior two-slot local readback; retain its original order and custody.
            indices=list(range(1,len(view)+1))
        else:
            self._observe_request(view)
            return
        # Keep a slow reader from holding the parent for a timeout per configured child.
        start=self.slot_cursor % len(indices)
        for offset in range(len(indices)):
            pos=(start+offset)%len(indices)
            index=indices[pos]
            self.slot='native_history' if index==1 else 'native_history_'+str(index)
            self.slot_cursor=(pos+1)%len(indices)
            try:
                request=view[pos] if isinstance(view,list) else self._reader(READ_SLOT_CODE,str(index))
                self._observe_request(request)
            except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
                self._save(observation='INSPECT_ORIGINAL_NO_RESTART',reason=str(error)[:160])
            if time.monotonic()>=self.next_read:break

    def _observe_request(self,request):
        if request is None:
            return
        cache = request.pop('_prediction_cache_mount',None)
        observes_terminal = '_terminal_record_id' in request
        terminal = request.pop('_terminal_record_id',None)
        if observes_terminal:
            need(request.get('phase') == 'EXITED' and (terminal is None or
                 type(terminal) is str and re.fullmatch('[a-f0-9]{64}',terminal)),
                 'history_terminal_record_identity')
        source_manifest = environment(self.parent['Config']['Env'])['QF_NODE_SOURCE_MANIFEST_SHA256']
        custody = self.state.get(self.slot, {})
        completion = custody.get('completion')
        if (custody.get('phase') == 'EXITED_PUBLISHED' and request.get('phase') == 'EXITED'
                and type(completion) is dict and request.get('host_exit') == completion):
            # A settled slot keeps its original source binding across a resident
            # upgrade. This branch never inspects, starts, or republishes a child.
            settled_manifest = completion.get('source_manifest_sha256')
            need(type(settled_manifest) is str and re.fullmatch('[a-f0-9]{64}', settled_manifest),
                 'history_settled_receipt_binding')
            pointer(request, settled_manifest)
            need(request['request']['sha256'] == custody.get('request_sha256') == completion.get('request_sha256')
                 and request['running_record_id'] == custody.get('running_record_id') == completion.get('running_record_id')
                 and custody.get('container_id') == completion.get('container_id')
                 and child_name(request) == custody.get('name') == completion.get('container_name'),
                 'history_settled_receipt_binding')
            # Slots settled by the old Host keep their request-based wake hint.
            if observes_terminal and 'terminal_record_id' in custody:
                self._save(terminal_record_id=terminal or custody['terminal_record_id'])
            return
        pointer(request, source_manifest)
        identity = request['request']['sha256']
        contract = self._request_contract(request)
        expected = expected_descriptor(contract, self.parent, request, self.image, cache)
        if custody.get('request_sha256') != identity:
            # The original consumer can settle the committed completion and
            # publish its next request before our exec client gets a reply.
            need(not custody.get('request_sha256') or custody.get('phase') in ('EXITED_PUBLISHED','EXIT_PUBLISH_INTENT'),
                 'history_previous_custody_unresolved')
            self.state[self.slot] = {}
            if request['phase'] == 'EXITED':
                completed = request['host_exit']
                need(type(completed) is dict and completed.get('request_sha256') == identity,
                     'history_prior_completion_unknown')
                custody = self._save(request_sha256=identity,
                    running_record_id=request['running_record_id'], name=child_name(request),
                    container_id=completed['container_id'], phase='EXIT_PUBLISH_INTENT')
            else:
                custody = self._create(request, cache, contract=contract)
        self._observe_child(request, custody, expected)
        if observes_terminal and self.state[self.slot].get('phase') == 'EXITED_PUBLISHED':
            self._save(terminal_record_id=terminal)

    def _request_contract(self, request):
        scope = self.plan_memory
        if scope is None or request['experiment_id'] != scope['experiment_id']:
            return self.contract
        proof = self._reader(READ_PLAN_MEMORY_CODE, request['experiment_id'], request['request']['sha256'])
        normal = self.contract['HostConfig']
        need(type(proof) is dict and proof.get('request_sha256') == request['request']['sha256']
             and proof.get('running_record_id') == request['running_record_id']
             and proof.get('plan_sha256') == scope['plan_sha256'] and proof.get('ok') is True
             and type(proof.get('memory_bytes')) is int and proof.get('nano_cpus') == normal['NanoCpus'],
             'history_plan_memory_original_admission')
        if proof['memory_bytes'] == normal['Memory']:
            return self.contract
        memory = scope['memory_bytes']
        capacity = proof.get('capacity')
        # Capacity describes headroom. This descriptor still matches one original plan.
        need(proof['memory_bytes'] == memory and type(capacity) is int and capacity > 0
             and all(type(proof.get(key)) is int and proof[key] == value for key, value in {
                 'budget_slots': capacity, 'active': 0, 'additional': capacity}.items()),
             'history_plan_memory_initial_budget')
        return dict(self.contract, HostConfig=dict(normal, Memory=memory, MemorySwap=2 * memory))

    def _create(self, request, cache=None, *, contract=None):
        effective = self.contract if contract is None else contract
        frozen = environment(self.parent['Config']['Env']).get('QF_RESEARCH_HISTORY_SLOTS','1')
        if frozen.isascii() and frozen.isdecimal():
            need(int(frozen)>0 and str(int(frozen))==frozen,
                 'history_slot_resources_differ_from_descriptor')
        else:
            policy=json.loads(frozen,object_pairs_hook=lambda rows:
                              unique_fields(rows,'history_duplicate_slot_field'))
            need(type(policy) is dict and all(type(v) is int for v in policy.values())
                 and policy==json.loads(slot_policy(self.contract,policy.get('maximum'))),
                 'history_slot_resources_differ_from_descriptor')
        identity = request['request']['sha256']
        custody = self._save(request_sha256=identity,
            running_record_id=request['running_record_id'], name=child_name(request),
            container_id=None, phase='CREATE_INTENT', reason=None)
        args = create_arguments(self.parent, request, self.image, cache,
                                host_limits=effective['HostConfig'],
                                memory_swap=effective['HostConfig']['MemorySwap'] if effective is not self.contract else None)
        result = self.call(args, timeout=30)
        need(result.returncode == 0, 'history_create_outcome_requires_inspection')
        cid = result.stdout.decode().strip()
        need(re.fullmatch('[a-f0-9]{64}', cid), 'history_created_identity_unknown')
        return self._save(container_id=cid, phase='CREATED')

    def _observe_child(self, request, custody, expected):
        identity = request['request']['sha256']
        cid = custody.get('container_id')
        if cid is None:
            # A completed create can outlive its client. Only inspect its
            # original name; absence is not permission to create again.
            value = self.inspect(custody['name'])
            verify_container(value, expected, custody['name'], self.image)
            cid = value['Id']
            need(re.fullmatch('[a-f0-9]{64}', cid), 'history_original_create_identity')
            custody = self._save(container_id=cid, phase='CREATED')
        need(type(cid) is str and re.fullmatch('[a-f0-9]{64}', cid),
             'history_original_create_requires_inspection')
        phase = custody['phase']
        if phase == 'START_RETIRED':
            return  # A destruction receipt never authorizes a replacement, retry or completion.
        need(phase != 'START_REJECTED', 'history_legacy_refusal_requires_inspection')
        try:
            value = self.inspect(cid)
        except (ValueError, FileNotFoundError):
            if phase not in ('START_INTENT', 'START_REQUESTED'):
                raise
            now = time.monotonic()
            if now < self.next_retirement.get(self.slot, 0):
                raise ValueError('history_retirement_unconfirmed') from None
            self.next_retirement[self.slot] = now + 60
            proof = _retirement(self.call, custody, request)
            with _history_start(self.release, self.release_pin) as check:
                if check is None:
                    self.next_retirement.pop(self.slot, None)
                    return
                check()
                self._save(phase='START_RETIRED', retirement=proof,
                           observation='CHILD_DESTROYED_RESULT_UNKNOWN_NO_RESTART', reason=None)
            return
        need(value.get('Id') == cid, 'history_container_identity')
        transitions = verify_container(value, expected, custody['name'], self.image)
        if transitions:self._save(descriptor_lifecycle_changes=transitions)
        observed = value['State']
        if observed['Status'] == 'created':
            need(custody['phase'] == 'CREATED', 'history_prior_start_unknown_no_repeat')
            with _history_start(self.release, self.release_pin) as check:
                if check is None:
                    return  # Preserve CREATED and the original CID for the next monitor tick.
                intent = self._save(phase='START_INTENT', start_intent_ns=time.time_ns(),
                                    start_source=request['source_manifest_sha256'])
                check()
                result = self.call(['start', cid], timeout=20)
                if result.returncode != 0:
                    receipt = _returned_start(value, intent, result)
                    if receipt:
                        check()
                        self._save(returned_start_sha256=receipt)
                    raise ValueError('history_start_outcome_requires_inspection')
                check()
                self._save(phase='START_REQUESTED')
            return
        if observed['Running']:
            need(observed['Status'] == 'running' and not observed['Restarting'] and not observed['Dead'],
                 'history_child_running_unknown')
            self._save(observation='EXACT_CHILD_RUNNING')
            return
        need(observed['Status'] == 'exited' and not observed['Restarting']
             and not observed['Dead'], 'history_child_exit_unknown')
        if phase == 'START_INTENT' and custody.get('observation') != 'EXACT_CHILD_RUNNING':
            # A legacy intent has no host timestamp. The exact verified original
            # container can still prove its own exit, even after a missed poll.
            need(custody.get('running_record_id') == request['running_record_id']
                 and custody.get('request_sha256') == identity and observed.get('Running') is False
                 and type(observed.get('ExitCode')) is int and 0 <= observed['ExitCode'] <= 255
                 and _engine_time(value.get('Created')) <= _engine_time(observed.get('StartedAt'))
                 <= _engine_time(observed.get('FinishedAt')), 'history_child_exit_unknown')
        completion = dict(container_id=cid, container_name=custody['name'],
            request_sha256=identity, running_record_id=request['running_record_id'],
            source_manifest_sha256=request['source_manifest_sha256'],
            exit_code=observed['ExitCode'], finished_at=observed['FinishedAt'])
        self._save(phase='EXIT_PUBLISH_INTENT', completion=completion)
        reply = self._reader(COMPLETE_CODE, identity, json.dumps(completion, sort_keys=True))
        need(reply == dict(request, phase='EXITED', host_exit=completion),
             'history_original_completion_unknown')
        self._save(phase='EXITED_PUBLISHED', observation='EXACT_CHILD_EXIT_PUBLISHED',
                   terminal_record_id=None)
