"""R40 Main-only cold canary draft. Actual Linux run NOT PERFORMED.
Derived from fixed R39 probe; never stops/starts production services or submits orders.
"""

from datetime import datetime, timezone, timedelta
from pathlib import Path
from dataclasses import asdict, replace
from contextlib import closing
import hashlib,json,os,sqlite3,stat,subprocess,sys,fcntl,time,errno

def need(value, reason):
    if not value: raise RuntimeError(reason)

def digest(raw): return hashlib.sha256(raw).hexdigest()

def now(): return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')

def read_file(path, maximum=50000, owner=0):
    path = Path(path)
    need(path.resolve(strict=True) == path, 'PHYSICAL_FILE_REQUIRED')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        row = os.fstat(fd)
        need(stat.S_ISREG(row.st_mode) and row.st_nlink == 1 and row.st_uid == owner
             and row.st_size <= maximum, 'BOUNDED_REGULAR_OWNER_FILE_REQUIRED')
        raw = os.read(fd, maximum + 1)
        named = path.lstat()
        need(len(raw) == row.st_size and len(raw) <= maximum
             and (row.st_dev, row.st_ino) == (named.st_dev, named.st_ino), 'FILE_CHANGED')
        return raw
    finally: os.close(fd)

def read_command(argv, timeout=15):
    # Explicit fixed calls only; no shell or caller-supplied executable.
    need(argv[0] in ('/usr/bin/systemctl', '/usr/bin/ps', '/usr/sbin/iptables', '/usr/sbin/ip6tables'), 'READ_BINARY')
    if 'tables' in argv[0]:
        need(not set(argv) & {'-N', '-I', '-A', '-D', '-F', '-X', '-R', '-P'}, 'NO_FIREWALL_MUTATION')
    if argv[0].endswith('systemctl'):
        need(argv[1] == 'show', 'READ_SYSTEMCTL_SHOW_ONLY')
    result = subprocess.run(argv, capture_output=True, timeout=timeout,
                            env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}, close_fds=True)
    need(result.returncode == 0 and len(result.stdout) <= 50000 and len(result.stderr) <= 50000, 'READ_COMMAND_FAILED')
    return result

def unit(name):
    need(name in (PARENT, 'qf-native-'+OLD_RUN+'.service', 'qf-native-'+NEW_RUN+'.service'), 'FIXED_UNIT')
    properties = ('LoadState,ActiveState,SubState,MainPID,ControlPID,ControlGroup,Restart,NRestarts,'
                  'Transient,TriggeredBy,Triggers,PartOf,FragmentPath,SourcePath,UnitFileState,ExecStart')
    result = read_command(['/usr/bin/systemctl', 'show', name, '--property='+properties, '--no-pager'])
    return dict(line.split('=', 1) for line in result.stdout.decode().splitlines() if '=' in line)

def uid_processes():
    result = read_command(['/usr/bin/ps', '-eo', 'uid=,pid=,ppid=,comm='])
    return [row for row in result.stdout.decode().splitlines() if row.split() and row.split()[0] == str(UID)]

def connect_readonly(path, owner=0):
    path = Path(path)
    need(path.resolve(strict=True) == path, 'PHYSICAL_DB_REQUIRED')
    row = path.lstat()
    need(stat.S_ISREG(row.st_mode) and row.st_nlink == 1 and row.st_uid == owner
         and row.st_size <= 160000000, 'DB_BOUNDARY')
    connection = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)
    connection.execute('PRAGMA query_only=ON'); connection.execute('PRAGMA trusted_schema=OFF')
    connection.set_progress_handler(lambda: 1, 2000000)
    return connection

def zero_new_counts(record, native, *, allow_absent=False):
    state = BASE/record['package_sha256']/'state'
    if (state/'trades.dryrun.sqlite').exists():
        value = native.collect_native(state, record)
        counts = {'trades': len(value['trades']), 'orders': len(value['orders'])}
    else:
        need(allow_absent and not any(os.path.lexists(str(state/'trades.dryrun.sqlite')+suffix)
             for suffix in ('', '-wal', '-shm', '-journal')), 'NATIVE_DB_UNAVAILABLE')
        counts = {'trades': 0, 'orders': 0}
    signal = state/'entry_attempts.sqlite3'
    if os.path.lexists(signal):
        with closing(connect_readonly(signal, UID)) as connection:
            connection.execute('BEGIN')
            for table in ('signals', 'order_bindings'):
                schema = connection.execute('SELECT type,rootpage FROM sqlite_schema WHERE name=?', (table,)).fetchone()
                need(schema and schema[0] == 'table' and schema[1] > 0, 'ORDINARY_SIGNAL_TABLE')
                counts[table] = connection.execute('SELECT count(*) FROM '+table).fetchone()[0]
    else:
        need(allow_absent and not any(os.path.lexists(str(signal)+suffix)
             for suffix in ('', '-wal', '-shm', '-journal')), 'SIGNALS_DB_UNAVAILABLE_OR_ORPHAN_SIDECAR')
        counts.update(signals=0, order_bindings=0)
    with closing(connect_readonly(BASE/'consumer.sqlite3')) as connection:
        counts['order_events'] = connection.execute('SELECT count(*) FROM order_events WHERE run_id=?', (record['run_id'],)).fetchone()[0]
    counts['last_entry_attempt_exists'] = os.path.lexists(state/'last_entry_attempt.json')
    need(all(type(v) is int and v == 0 for k,v in counts.items() if k != 'last_entry_attempt_exists')
         and counts['last_entry_attempt_exists'] is False, 'NONZERO_OR_UNKNOWN_EXPOSURE_NO_IDLE_SWITCH')
    return counts

def exclusive(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    parent_fd = os.open(Path(path).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(parent_fd)
    finally: os.close(parent_fd)

def save(path, value):
    exclusive(path, (json.dumps(value, sort_keys=True, allow_nan=False)+'\n').encode())

def cgroup_pids(name):
    path = Path('/sys/fs/cgroup/pids/system.slice')/name/'cgroup.procs'
    if not path.exists(): return []
    return path.read_text().split()

def stopped(name):
    row = unit(name)
    inactive = row.get('LoadState') == 'not-found' or (row.get('ActiveState') in ('inactive','failed')
        and row.get('MainPID') == '0' and row.get('ControlPID', '0') == '0')
    need(inactive and not cgroup_pids(name), 'UNIT_OR_CGROUP_NOT_QUIESCENT')
    return row

def proc_raw(pid, name, maximum=65536):
    need(type(pid) is int and pid > 0 and name in ('stat','status','cmdline','environ'), 'FIXED_PROC_FIELD')
    fd = os.open('/proc/'+str(pid)+'/'+name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        raw = os.read(fd, maximum+1); need(len(raw) <= maximum, 'PROC_READ_BOUND'); return raw
    finally: os.close(fd)

def lock_slot():
    path = BASE/'single_bot.lock'
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        row = os.fstat(fd)
        need(stat.S_ISREG(row.st_mode) and row.st_nlink == 1 and row.st_uid == 0
             and not row.st_mode & 0o022 and path.resolve(strict=True) == path, 'SLOT_LOCK_BOUNDARY')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd); raise

def reject_packets(snapshot):
    result = {}
    for chain, value in snapshot.items():
        counts = [int(parts[0]) for line in value['counters'].splitlines()
                  if (parts:=line.split()) and len(parts)>2 and parts[0].isdigit() and parts[2]=='REJECT']
        need(len(counts)==1, 'EXACTLY_ONE_OWN_REJECT_COUNTER_REQUIRED')
        result[chain] = counts[0]
    return result

LOW_PROBE = r'''
import errno,hashlib,json,os,pathlib,socket,ssl,sys,time
import freqtrade
status=dict(x.split(':',1)for x in pathlib.Path('/proc/self/status').read_text().splitlines()if ':'in x)
mounts={x.split(' - ',1)[0].split()[4]:x.split(' - ',1)[0].split()[5].split(',')for x in pathlib.Path('/proc/self/mountinfo').read_text().splitlines()}
config=pathlib.Path('/input/config.json').read_bytes()
state=pathlib.Path('/state'); token=state/'r39_no_strategy_probe_0c19ee321aaef9b9.txt'
with open(token,'xb')as stream:stream.write(b'R36 NO STRATEGY NO ORDERS\n');stream.flush();os.fsync(stream.fileno())
net=[]
for label,ip,port,family in [('loopback','127.0.0.1',18443,socket.AF_INET),('hub_private','10.0.0.1',80,socket.AF_INET),('hub_public','47.239.19.85',18080,socket.AF_INET),('metadata','100.100.100.200',80,socket.AF_INET),('unlisted_public','1.1.1.1',443,socket.AF_INET),('ipv6','::1',18443,socket.AF_INET6)]:
 s=socket.socket(family,socket.SOCK_STREAM);s.settimeout(3)
 try:s.connect((ip,port));net.append({'label':label,'connected':True})
 except OSError as exc:net.append({'label':label,'connected':False,'errno':exc.errno,'error_type':type(exc).__name__})
 finally:s.close()
positive=[]
for host,path in [('fapi.binance.com','/fapi/v1/time'),('api.binance.com','/api/v3/time'),('www.binance.com','/'),('dapi.binance.com','/dapi/v1/exchangeInfo')]:
 s=socket.create_connection((host,443),timeout=5)
 try:
  s=ssl.create_default_context().wrap_socket(s,server_hostname=host)
  s.sendall(('GET '+path+' HTTP/1.1\r\nHost: '+host+'\r\nConnection: close\r\n\r\n').encode())
  first=s.recv(4096).split(b'\r\n',1)[0].decode('ascii')
  positive.append({'hostname':host,'status_line':first,'tls_verified':True,'peer_ip':s.getpeername()[0]})
 finally:s.close()
value={'uid':os.getuid(),'gid':os.getgid(),'cap_eff':status['CapEff'].strip(),'cap_prm':status['CapPrm'].strip(),'no_new_privs':status['NoNewPrivs'].strip(),'pid_namespace':os.readlink('/proc/self/ns/pid'),
 'freqtrade_version':freqtrade.__version__,'freqtrade_source':freqtrade.__file__,'worker_loaded':any(x in sys.modules for x in ['freqtrade.worker','freqtrade.freqtradebot']),
 'forbidden_existence':{p:pathlib.Path(p).exists()for p in ['/root','/home','/run','/opt/quant-fabric/09_configs','/proc/1/root/root']},
 'input_sha256':hashlib.sha256(config).hexdigest(),'input_control_mount_ro':all('ro'in mounts.get(p,[])for p in ['/input','/control']),
 'state_mount_rw':'rw'in mounts.get('/state',[]),'state_write':token.is_file(),'state_list_count':len(list(state.iterdir())),
 'network':net,'positive':positive,'scope':'NO_STRATEGY_NO_ORDERS_NO_PROMOTION'}
print(json.dumps({'sandbox_probe':value},sort_keys=True),flush=True)
'''

ROOT_LAUNCH = r'''
import json,os,pathlib,sys
p=json.loads(PAYLOAD)
sys.path.insert(0,p['release'])
from executor.freqtrade_native_supervisor import NativeLimits,NativeSupervisor,_PreparedReadOnly,ENVIRONMENT
s=NativeSupervisor(_PreparedReadOnly(),NativeLimits(**p['limits']))
# Exercise the actual restricted Root startup dependency before permanent drop.
s._firewall()
expected='/system.slice/'+p['unit']
groups=[r.split(':',2)for r in pathlib.Path('/proc/self/cgroup').read_text().splitlines()]
assert [path for _,controllers,path in groups if 'memory'in controllers.split(',')]==[expected],'EXACT_OWN_PROBE_CGROUP_REQUIRED'
m=pathlib.Path('/sys/fs/cgroup/memory')/expected.lstrip('/')
cap=int((m/'memory.limit_in_bytes').read_text());assert 0<cap<=p['limits']['memory_bytes']
target=m/'memory.memsw.limit_in_bytes';assert target.resolve(strict=True)==target
fd=os.open(target,os.O_WRONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
try:os.write(fd,str(cap).encode())
finally:os.close(fd)
s._cgroup(os.getpid(),expected)
kernel={name:(m/name).read_text().strip()for name in ['memory.limit_in_bytes','memory.memsw.limit_in_bytes']}
kernel['cpu_quota']=(pathlib.Path('/sys/fs/cgroup/cpu')/expected.lstrip('/')/'cpu.cfs_quota_us').read_text().strip()
kernel['cpu_period']=(pathlib.Path('/sys/fs/cgroup/cpu')/expected.lstrip('/')/'cpu.cfs_period_us').read_text().strip()
kernel['pids_max']=(pathlib.Path('/sys/fs/cgroup/pids')/expected.lstrip('/')/'pids.max').read_text().strip()
host_pidns=os.readlink('/proc/self/ns/pid')
os.setgroups([]);os.setresgid(p['limits']['uid'],p['limits']['uid'],p['limits']['uid']);os.setresuid(p['limits']['uid'],p['limits']['uid'],p['limits']['uid'])
status=dict(x.split(':',1)for x in pathlib.Path('/proc/self/status').read_text().splitlines()if ':'in x)
assert os.getresuid()==(p['limits']['uid'],)*3 and os.getresgid()==(p['limits']['uid'],)*3
assert int(status['CapEff'].strip(),16)==int(status['CapPrm'].strip(),16)==0 and status['NoNewPrivs'].strip()=='1'
print(json.dumps({'root_launch':{'host_pid':os.getpid(),'host_uid':[int(x)for x in status['Uid'].split()],'cap_eff':status['CapEff'].strip(),'cap_prm':status['CapPrm'].strip(),'no_new_privs':status['NoNewPrivs'].strip(),'host_pid_namespace':host_pidns,'cgroup':expected,'kernel':kernel}},sort_keys=True),flush=True)
os.umask(0o077);os.chdir('/')
os.execve(p['bwrap'][0],p['bwrap'],ENVIRONMENT)
'''

def probe_argv(plan, limits):
    bw = plan['bwrap_argv']
    need(bw[-3:] == [limits.python_entry,'-B','/input/qf_runtime_bootstrap.py'], 'NATIVE_TAIL_CHANGED')
    bw = bw[:-3]+[limits.python_entry,'-B','-c',LOW_PROBE]
    payload = {'release':str(RELEASE),'limits':asdict(limits),'unit':PROBE_UNIT,'bwrap':bw}
    code = 'PAYLOAD='+repr(json.dumps(payload,sort_keys=True))+'\n'+ROOT_LAUNCH
    argv = []
    for arg in plan['argv']:
        if arg == '--': break
        if arg == '--unit='+plan['unit']: arg='--unit='+PROBE_UNIT
        if arg in ('--property=StandardOutput=null','--property=StandardError=null'): continue
        argv.append(arg)
    argv += ['--wait','--pipe','--property=RuntimeMaxSec=60','--','/usr/bin/env','-i']
    argv += ['PATH=/usr/bin:/bin','HOME=/nonexistent','LANG=C.UTF-8','PYTHONDONTWRITEBYTECODE=1',str(RAW_PY),'-I','-B','-c',code]
    return argv

def decode_probe(stdout, stderr, returncode, evidence):
    # Preserve complete bytes and both hashes BEFORE parsing, never clipped success.
    exclusive(evidence/'probe.stdout', stdout); exclusive(evidence/'probe.stderr', stderr)
    info={'returncode':returncode,'stdout_bytes':len(stdout),'stdout_sha256':digest(stdout),
          'stderr_bytes':len(stderr),'stderr_sha256':digest(stderr)}
    save(evidence/'probe.transport.json',info)
    need(returncode==0 and len(stdout)<=50000 and len(stderr)<=50000,'PROBE_PROCESS_OR_OUTPUT_FAILED')
    rows=[json.loads(line)for line in stdout.splitlines()if line.strip()]
    need(len(rows)==2 and set(rows[0])=={'root_launch'}and set(rows[1])=={'sandbox_probe'},'PROBE_JSON_EXACT_TWO_RECORDS')
    return rows[0]['root_launch'],rows[1]['sandbox_probe'],info

def validate_probe(host, low, record, ips, counters_before, counters_after):
    need(host['host_uid']==[UID]*4 and int(host['cap_eff'],16)==int(host['cap_prm'],16)==0
         and host['no_new_privs']=='1', 'OUTER_UID_OR_CAP_DROP_FAILED')
    need(low['uid']==UID and low['gid']==UID and int(low['cap_eff'],16)==int(low['cap_prm'],16)==0
         and low['no_new_privs']=='1'and low['pid_namespace']!=host['host_pid_namespace'], 'SANDBOX_UID_OR_PID_NAMESPACE_FAILED')
    need(low['freqtrade_version']=='2026.9' and low['worker_loaded']is False and not any(low['forbidden_existence'].values()),'SANDBOX_FS_OR_ENGINE_BOUNDARY_FAILED')
    need(low['input_sha256']==record['config_sha256']and low['input_control_mount_ro']is True
         and low['state_mount_rw']is True and low['state_write']is True,'ACTUAL_LOW_UID_INPUT_CONTROL_STATE_FAILED')
    negative=low['network']
    need(len(negative)==6 and {r['label']for r in negative}=={'loopback','hub_private','hub_public','metadata','unlisted_public','ipv6'},'NETWORK_NEGATIVE_COVERAGE')
    need(all(r['connected']is False and r.get('errno')in(errno.EACCES,errno.EPERM,errno.ECONNREFUSED)
             for r in negative),'NETWORK_CONNECTED_TIMEOUT_OR_UNPROVEN_DENIAL')
    need(counters_after['QF_R36_PAPER_4']-counters_before['QF_R36_PAPER_4']>=5
         and counters_after['QF_R36_PAPER_6']-counters_before['QF_R36_PAPER_6']>=1,'REJECT_COUNTERS_DID_NOT_PROVE_TRAFFIC')
    positive=low['positive']
    need(len(positive)==4 and {r['hostname']for r in positive}==set(PUBLIC_NAMES)
         and all(r['tls_verified']is True and r['peer_ip']in ips for r in positive),'OFFICIAL_TLS_POSITIVE_FAILED')
    fapi=next(r for r in positive if r['hostname']=='fapi.binance.com')
    need(fapi['status_line'].split()[1]=='200','FAPI_PUBLIC_DATA_NOT_200')
    dapi=next(r for r in positive if r['hostname']=='dapi.binance.com')
    need(dapi['status_line'].split()[1]=='200','DAPI_PUBLIC_MARKET_NOT_200')
    return {row['label']:'DENIED'for row in negative}

def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()

def call(argv, *, timeout=15, check=True):
    need(argv[0] in ('/usr/bin/systemd-run','/usr/bin/systemctl'), 'FIXED_PROBE_BINARY')
    if argv[0].endswith('systemctl'):
        need(argv[1] == 'stop' and argv[2:] == [PROBE_UNIT], 'ONLY_STOP_OWN_PROBE')
    result = subprocess.run(argv, capture_output=True, timeout=timeout,
                            env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}, close_fds=True)
    if check: need(result.returncode == 0, 'PROBE_COMMAND_FAILED')
    return result

def firewall_snapshot():
    return {chain: {'rules': read_command([binary,'-w','3','-S',chain]).stdout.decode('ascii'),
                    'counters': read_command([binary,'-w','3','-L',chain,'-n','-v','-x']).stdout.decode('ascii')}
            for binary, chain in CHAINS}

def probe_unit():
    result=read_command(['/usr/bin/systemctl','show',PROBE_UNIT,
        '--property=LoadState,ActiveState,MainPID,ControlPID,ExecStart,ExecStop,Transient,Restart','--no-pager'])
    return dict(line.split('=',1) for line in result.stdout.decode().splitlines() if '=' in line)

def prove_probe_stopped():
    before=probe_unit()
    if before.get('LoadState')!='not-found':
        need(before.get('Transient')=='yes' and before.get('Restart')=='no' and not before.get('ExecStop'),
             'PROBE_IDENTITY_UNKNOWN_NO_STOP')
        pid=int(before.get('MainPID','0'))
        if pid>0:
            command=proc_raw(pid,'cmdline').rstrip(b'\0').split(b'\0')
            need(any(command==[x.encode() for x in expected] for expected in PROBE_EXPECTED_COMMANDS),
                 'PROBE_PROCESS_NOT_OURS_NO_STOP')
        else:
            # Earlier not-found + durable own intent + Main's sole writer, additionally bind recorded command.
            need(all(token in before.get('ExecStart','') for token in (str(RAW_PY),str(RELEASE),NEW,'PAYLOAD=')),
                 'PROBE_EXECSTART_NOT_OURS_NO_STOP')
    call(['/usr/bin/systemctl','stop',PROBE_UNIT], check=False)
    result = read_command(['/usr/bin/systemctl','show',PROBE_UNIT,
        '--property=LoadState,ActiveState,MainPID,ControlPID','--no-pager'])
    row = dict(line.split('=',1) for line in result.stdout.decode().splitlines() if '=' in line)
    need((row.get('LoadState') == 'not-found' or row.get('ActiveState') in ('inactive','failed')
          and row.get('MainPID') == '0' and row.get('ControlPID','0') == '0')
          and not cgroup_pids(PROBE_UNIT) and not uid_processes(), 'PROBE_NOT_QUIESCENT_KEEP_ALL_POLICY')
    return row

def stage03():
    global PROBE_EXPECTED_COMMANDS
    fresh, cfg, native, consumer, records, statuses, supervisor = context()
    work = workdir()
    prior = json.loads(read_file(work/'02_STOP_OLD.receipt.json'))
    need(prior['old'] == OLD and prior['new'] == NEW and statuses[OLD] == 'STOPPED'
         and statuses[NEW] == 'PREPARED', 'STOP_RECEIPT_AND_ROWS_REQUIRED')
    stopped(PARENT); stopped('qf-native-'+OLD_RUN+'.service')
    need(not uid_processes(), 'DEDICATED_UID_OCCUPIED')
    zero_counts(records[OLD], native); zero_counts(records[NEW], native, allow_absent=True)
    need(not (work/'03_PROBE.intent.json').exists(), 'EXISTING_PROBE_INTENT_RECONCILE_NO_RETRY')
    need(probe_unit().get('LoadState')=='not-found' and not cgroup_pids(PROBE_UNIT),
         'EXISTING_PROBE_UNIT_NO_MUTATION_OR_CLEANUP')
    need(fresh['RAM']['MemAvailable']-cfg['limits']['memory_bytes'] >= fresh['RAM']['MemTotal']//4,
         'HOST_RESERVE_BELOW25')
    limits = native.NativeLimits(**cfg['limits'])
    probe = native.NativeSupervisor(consumer, limits)
    plan = probe.plan(records[NEW]); probe._firewall(); probe._quota(BASE/NEW/'state')
    tmp = BASE/NEW/'state/tmp'
    tmp.mkdir(mode=0o700, exist_ok=True)
    need(tmp.resolve(strict=True) == tmp, 'NEW_TMP_PHYSICAL')
    fd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fchown(fd, UID, UID); os.fchmod(fd, 0o700)
    finally: os.close(fd)
    save(work/'03_PROBE.intent.json', {'at': now(), 'new': NEW, 'new_run': NEW_RUN,
         'unit': PROBE_UNIT, 'plan_sha256': plan['plan_sha256'], 'firewall_policy': 'REUSE_READ_ONLY'})
    save(work/'NEW_NATIVE_PLAN.json', plan)
    before = firewall_snapshot(); save(work/'FIREWALL_BEFORE.json', before)
    started = False
    try:
        need(not uid_processes(), 'DEDICATED_UID_CHANGED_BEFORE_PROBE')
        argv = probe_argv(plan, limits)
        PROBE_EXPECTED_COMMANDS=[argv[-5:],plan['bwrap_argv'][:-3]+[limits.python_entry,'-B','-c',LOW_PROBE]]
        need(probe_unit().get('LoadState')=='not-found','PROBE_NAME_CHANGED_BEFORE_START')
        save(work/'PROBE_ARGV.json', {'argv': argv, 'strategy': False, 'orders': False})
        started = True
        try:
            result = call(argv, timeout=80, check=False)
            host, low, transport = decode_probe(result.stdout,result.stderr,result.returncode,work)
        except subprocess.TimeoutExpired as error:
            decode_probe(error.stdout or b'',error.stderr or b'',-124,work)
            raise
        after = firewall_snapshot(); save(work/'FIREWALL_AFTER.json', after)
        negatives = validate_probe(host, low, records[NEW], limits.allowed_binance_ips,
                                   reject_packets(before), reject_packets(after))
        fs = os.statvfs(BASE/NEW/'state')
        objects = {
            'network_effective': {'before': before, 'after': after, 'negatives': negatives, 'positive': low['positive']},
            'namespace_filesystem': {'root_launch': host,'sandbox':low,'bwrap_sha256':digest(encoded(plan['bwrap_argv']))},
            'quota_mount': {'path':str(BASE/NEW/'state'),'aggregate_bytes':fs.f_blocks*fs.f_frsize,
                            'available_bytes':fs.f_bavail*fs.f_frsize},
            'runtime_physical_paths': {'source':SOURCE,'host_manifest_sha256':verify_host_custody()['manifest_sha256'],
                'mounts':limits.readonly_runtime_mounts,'ca_sha256':digest(read_file(Path(limits.ca_path),maximum=1000000))},
            'uid_permissions': {'host':host['host_uid'],'low_uid':low['uid'],'input':low['input_sha256'],
                                'readonly':low['input_control_mount_ro'],'state_write':low['state_write']},
            'cgroup_limits': host['kernel']}
        proofs = {key:digest(encoded(value)) for key,value in objects.items()}
        for key,value in objects.items(): save(work/('proof.'+key+'.json'), value)
        observed = datetime.now(timezone.utc)
        preflight = {'schema':'native_freqtrade_preflight_v1','run_id':NEW_RUN,
            'plan_sha256':plan['plan_sha256'],'uid':UID,'network_mode':plan['network_mode'],
            'observed_at':observed.isoformat().replace('+00:00','Z'),
            'valid_until':(observed+timedelta(minutes=30)).isoformat().replace('+00:00','Z'),
            'proofs':proofs,'network_negatives':negatives,'binance_public_https':'TLS_VERIFIED_PUBLIC_DATA'}
        new_limits = replace(limits, local_preflight_sha256=digest(native._json(preflight)))
        final = native.NativeSupervisor(consumer,new_limits)
        need(final.plan(records[NEW])['plan_sha256'] == plan['plan_sha256'], 'PLAN_CHANGED')
        final._preflight(records[NEW],plan,preflight); final._firewall()
        candidate = {'selected_package_sha256':NEW,'limits':asdict(new_limits),'preflight':preflight}
        save(work/'NEW_NATIVE_CONFIG.json', candidate)
        receipt = {'at':now(),'phase':'NEW_REAL_PROBE_PASSED_NOT_CONFIGURED_OR_STARTED',
                   'new':NEW,'new_run':NEW_RUN,'plan_sha256':plan['plan_sha256'],
                   'preflight_sha256':new_limits.local_preflight_sha256,
                   'transport':transport,'firewall_mutations':0,'live':False}
    finally:
        if started:
            quiescence = prove_probe_stopped()
            save(work/'PROBE_QUIESCENCE.json', quiescence)
    save(work/'03_PROBE.receipt.json', receipt)
    return receipt

# Main-only cold canary extension. No service stop/start or live order capability.
import re
ORIGINAL_PROBE_SHA256='b1d84670068dbb184efaabb3d3930032d07462d601ac18ee8274822666b3b693'
OLD='3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e'
OLD_RUN='dry-2cea6827bdfc7658a4498eab738618f3'
PARENT='qf-native-supervisor.service'
UID=65532
ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'14_ledgers/research_consumer_v1'
CONFIG=ROOT/'09_configs/research_executor_v1/native_runtime.json'
RAW_PY=ROOT/'06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
CHAINS=(('/usr/sbin/iptables','QF_R36_PAPER_4'),('/usr/sbin/ip6tables','QF_R36_PAPER_6'))
PUBLIC_NAMES=('api.binance.com','fapi.binance.com','www.binance.com','dapi.binance.com')
PROBE_EXPECTED_COMMANDS=[]
PLAN=None

def validate_plan(value):
    keys={'schema_version','source_commit','host_manifest_sha256','new_package_sha256','new_run_id',
          'record_sha256','current_config_sha256','legacy_snapshot_sha256','legacy_entry_gate_sha256',
          'stopped_receipt_sha256','created_at'}
    need(type(value) is dict and set(value)==keys,'FIXED_MAIN_PLAN_FIELDS')
    need(type(value['schema_version']) is int and value['schema_version']==1,'FIXED_MAIN_PLAN_VERSION')
    for k in keys-{'schema_version','new_run_id','created_at'}:
        size=40 if k=='source_commit' else 64
        need(type(value[k]) is str and re.fullmatch('[0-9a-f]{%d}'%size,value[k]),'FIXED_MAIN_PLAN_PIN')
    need(re.fullmatch('dry-[0-9a-f]{32}',value['new_run_id']) is not None
         and value['new_run_id']=='dry-'+digest((value['new_package_sha256']+':freqtrade2026.9:v1').encode())[:32]
         and value['new_package_sha256']!=OLD,'FRESH_SIGNED_RUN_REQUIRED')
    at=datetime.fromisoformat(value['created_at'].replace('Z','+00:00'))
    need(at.tzinfo is not None and 0<=(datetime.now(timezone.utc)-at).total_seconds()<=900,'MAIN_PLAN_STALE')
    need(value['source_commit']=='68784b0abe7761005aea1be7116a232daf2dbc0b' and value['new_package_sha256']=='11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7' and value['new_run_id']=='dry-d1e7d07a8095bf19bd6b7429699bae85','ONLY_FIXED_11DEF_CHILD687')
    return value

def workdir():
    need(callable(globals().get('parent_checked')),'MAIN_EVENT_HEADER_REQUIRED');parent_checked()
    work=Path(EVENT)/('r40-native-cold-canary-'+NEW_RUN[4:])
    need(work.resolve(strict=True)==work and work.stat().st_uid==0
         and stat.S_IMODE(work.stat().st_mode)==0o700,'MAIN_EXISTING_CANARY_DIRECTORY')
    return work

def legacy_flat(record,native):
    state=BASE/OLD/'state';snap=native.collect_native(state,record)
    need(snap['snapshot_sha256']==PLAN['legacy_snapshot_sha256'],'LEGACY_SNAPSHOT_CHANGED_AFTER_STOP')
    need(not any(t.get('is_open') for t in snap['trades'])
         and all(o.get('status') in ('closed','canceled','expired','rejected')
                 and o.get('ft_is_open') in (None,False,0) for o in snap['orders']),
         'LEGACY_OPEN_OR_UNKNOWN_ORDER_NO_COLD_PROBE')
    gate=read_file(BASE/OLD/'control/entry_gate.json')
    need(digest(gate)==PLAN['legacy_entry_gate_sha256'],'LEGACY_FINAL_RISK_CHANGED')
    risk=json.loads(gate)
    need(risk.get('run_id')==OLD_RUN and risk.get('package_sha256')==OLD
         and risk.get('reconciliation')=='PASS' and risk.get('native_snapshot_sha256',risk.get('snapshot_sha256'))==snap['snapshot_sha256'],
         'LEGACY_FINAL_RISK_SOURCE_BINDING')
    need(callable(globals().get('retained_current_history_check')),'CURRENT_HISTORY_CHECK_REQUIRED')
    retained_current_history_check(record,native)
    return {'trades':len(snap['trades']),'orders':len(snap['orders']),
        'snapshot_sha256':snap['snapshot_sha256'],'risk_sha256':digest(gate),
        'historical_loss_preserved':True,'open_trades':0,'open_orders':0}

def zero_counts(record,native,*,allow_absent=False):
    if record['package_sha256']==OLD:return legacy_flat(record,native)
    return zero_new_counts(record,native,allow_absent=allow_absent)

def context():
    need(os.geteuid()==0 and callable(globals().get('original_identity_and_budget')),'MAIN_ROOT_HEADER_REQUIRED')
    fresh=original_identity_and_budget()
    need(RELEASE.resolve(strict=True)==RELEASE,'FIXED_RELEASE_PHYSICAL')
    from source_roles import verify_sources
    verify_sources()
    host=verify_host_custody()
    need(host['manifest_sha256']==PLAN['host_manifest_sha256'],'HOST_MANIFEST_PIN_CHANGED')
    raw=read_file(CONFIG);need(digest(raw)==PLAN['current_config_sha256'],'CURRENT_CONFIG_CHANGED')
    cfg=json.loads(raw);need(cfg['selected_package_sha256']==OLD,'CURRENT_RUN_CHANGED')
    # Only candidate in-memory plan selects the new release. Root config untouched.
    import activation_candidate as candidate
    cfg['limits']=candidate.forward_limits(cfg)
    sys.path.insert(0,str(RELEASE))
    from executor import freqtrade_native_supervisor as native
    consumer=native._PreparedReadOnly();records={};statuses={}
    with consumer.connect() as c:rows=c.execute('SELECT digest,run_id,status,record FROM runs').fetchall()
    need(len(rows)<=128,'FULL_SCOPE_BOUND_NO_TRUNCATION')
    need(not any(r[2] in ('RUNNING','STARTING','UNVERIFIED') for r in rows),'EXISTING_SINGLE_SLOT_OCCUPIED')
    for package,run in ((OLD,OLD_RUN),(NEW,NEW_RUN)):
        matched=[r for r in rows if r[0]==package and r[1]==run]
        need(len(matched)==1,'FIXED_PREPARED_ROW_REQUIRED');row=matched[0]
        raw=row[3] if isinstance(row[3],bytes) else row[3].encode()
        if package==NEW:need(digest(raw)==PLAN['record_sha256'],'NEW_RECORD_CHANGED')
        records[package]=consumer._authoritative(json.loads(raw));statuses[package]=row[2]
    new=records[NEW];scope=new.get('account_gate_scope',{})
    need(new.get('native_account_adapter_status')=='TEST_NATIVE_SHARED_BRIDGE_V2'
         and new.get('account_execution_role')=='ORIGINAL_STRATEGY'
         and scope.get('source_commit')=='5759cbc94d5a63ab80e925f89b687e5f70f23731' and scope.get('environment')=='TEST'
         and scope.get('entry_mode')=='STRATEGY' and 'daily_config_sha256' not in new,
         'ORDINARY_NATIVE_SHARED_GATE_REQUIRED')
    need(candidate.REQUIRED_LEGACY<=set(scope['legacy_run_ids']),
         'LEGACY_ACCOUNT_SCOPE_REQUIRED')
    work=workdir();stop=read_file(work/'02_STOP_OLD.receipt.json')
    need(digest(stop)==PLAN['stopped_receipt_sha256'],'ACTUAL_STOP_RECEIPT_CHANGED')
    prior=json.loads(stop)
    need(prior.get('old')==OLD and prior.get('new')==NEW,'STOP_RECEIPT_OBJECT')
    need(prior['after_child_stop']['snapshot_sha256']==PLAN['legacy_snapshot_sha256']
         and prior['after_child_stop']['risk_raw_sha256']==PLAN['legacy_entry_gate_sha256']
         and prior['old_config_sha256']==PLAN['current_config_sha256'],'STOP_FINAL_PINS_CHANGED')
    with closing(connect_readonly(BASE/'consumer.sqlite3')) as connection:
        old_raw=connection.execute('SELECT record FROM runs WHERE digest=?',(OLD,)).fetchone()[0]
    need(digest(old_raw if type(old_raw)is bytes else old_raw.encode())==prior['old_record_sha256'],'STOP_OLD_RECORD_CHANGED')
    supervisor=native.NativeSupervisor(consumer,native.NativeLimits(**cfg['limits']))
    supervisor._firewall();supervisor._quota(BASE/NEW/'state')
    return fresh,cfg,native,consumer,records,statuses,supervisor

SUPPORT_EXTENSION=r'''
# Read/import only. Do not construct EntryGuard, WorkerPermit or strategy/bot.
binding=json.loads(pathlib.Path('/input/binding.json').read_bytes())
assert binding['account_execution_role']=='ORIGINAL_STRATEGY' and binding['account_gate_scope']['entry_mode']=='STRATEGY'
assert 'daily_config_sha256' not in binding
support=pathlib.Path('/input/qf_daily_support')
loaded={}
for rel,pin in binding['daily_support_sha256'].items():
 p=support/rel
 assert p.resolve()==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022
 raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==pin
 loaded[rel]=pin
assert len(loaded)==7 and not (support/'executor/account_native_root.py').exists()
sys.path.insert(0,str(support))
from executor.account_native_client import WorkerPermit
from executor.account_native_ordinary import OrdinaryAccount
from executor.daily_native_bridge import DailyNativeRuntime
# Any missing exported class is a real compatibility rejection, not skipped.
roots=['/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3','/root','/opt/quant-fabric/09_configs']
assert all(not pathlib.Path(p).exists() for p in roots)
for relative in ['account_gate_config.json','binding.json']:
 p=pathlib.Path('/input')/relative;assert p.stat().st_uid==0
try:
 pathlib.Path('/control/r40_probe_forbidden').write_bytes(b'x')
 raise AssertionError('control_writable')
except OSError as exc:assert exc.errno in (errno.EACCES,errno.EPERM,errno.EROFS)
value['shared_account_support']={'loaded_hashes':loaded,'root_ledger_visible':False,
 'entry_guard_constructed':False,'intent_created':False,'order_method_called':False,
 'scope':binding['account_gate_scope'],'role':binding['account_execution_role']}
'''

def root_main(plan_path,expected_plan_sha256):
    global PLAN,SOURCE,RELEASE,NEW,NEW_RUN,PROBE_UNIT,LOW_PROBE
    need(os.geteuid()==0,'ROOT_ONLY')
    path=Path(plan_path)
    need(path==Path(EVENT)/'r40-native-next-cold-d1e7d07a8095bf19.json'
         and re.fullmatch('[0-9a-f]{64}',expected_plan_sha256),'MAIN_FIXED_PLAN_PATH_PIN')
    raw=read_file(path,maximum=16000);need(digest(raw)==expected_plan_sha256,'MAIN_PLAN_CHANGED')
    PLAN=validate_plan(json.loads(raw));SOURCE=PLAN['source_commit']
    RELEASE=ROOT/'06_services/research-executor-v1/releases'/SOURCE
    NEW,NEW_RUN=PLAN['new_package_sha256'],PLAN['new_run_id']
    PROBE_UNIT='qf-native-preflight-r40-'+NEW_RUN[4:20]+'.service'
    LOW_PROBE=LOW_PROBE.replace('r39_no_strategy_probe_0c19ee321aaef9b9.txt','r40_no_strategy_probe_'+NEW_RUN[4:20]+'.txt')
    marker="print(json.dumps({'sandbox_probe':value},sort_keys=True),flush=True)"
    need(LOW_PROBE.count(marker)==1,'ORIGINAL_LOW_PROBE_SHAPE')
    ext=SUPPORT_EXTENSION
    ext=ext.replace("support=pathlib.Path('/input/qf_daily_support')\nloaded={}","support,control_owner=native_support(binding)\nloaded={}")
    need(ext.count('p.stat().st_uid==0')==2,'EXACT_NAMESPACE_OWNER_CHECKS')
    ext=ext.replace('p.stat().st_uid==0','p.stat().st_uid==control_owner')
    LOW_PROBE=LOW_PROBE.replace(marker,'from pathlib import Path\ndef native_control_owner():\n    """Return this fixed bwrap mapping\'s view of host-Root owned read-only files.\n\n    The Root launcher checks original ownership and hashes before dropping UID.\n    This is a namespace consistency check, not a claim that an overflow UID by\n    itself proves Root ownership. Only the observed native mapping is accepted.\n    """\n    def text(path, maximum=16384):\n        raw = Path(path).read_bytes()\n        if len(raw) > maximum:\n            raise RuntimeError(\'native_mapping_bound\')\n        return raw.decode(\'ascii\')\n    if os.getuid() != 65532 or os.getgid() != 65532:\n        raise RuntimeError(\'native_mapping_worker_uid\')\n    for kind in (\'uid\', \'gid\'):\n        rows = [line.split() for line in text(\'/proc/self/\' + kind + \'_map\', 4096).splitlines()]\n        if rows != [[\'65532\', \'0\', \'1\']]:\n            raise RuntimeError(\'native_mapping_unexpected\')\n    owner = int(text(\'/proc/sys/kernel/overflowuid\', 64).strip())\n    group = int(text(\'/proc/sys/kernel/overflowgid\', 64).strip())\n    if owner != 65534 or group != owner:\n        raise RuntimeError(\'native_mapping_overflow_changed\')\n    mounts = {}\n    for line in text(\'/proc/self/mountinfo\', 65536).splitlines():\n        fields = line.split(\' - \', 1)[0].split()\n        if len(fields) < 6:\n            raise RuntimeError(\'native_mount_record\')\n        mounts[fields[4]] = fields[5].split(\',\')\n    if not all(\'ro\' in mounts.get(path, []) and \'rw\' not in mounts[path]\n               for path in (\'/input\', \'/control\')):\n        raise RuntimeError(\'native_mapping_readonly_mounts_required\')\n    return owner\ndef native_support(binding):\n    """Check only fixed trusted code; no strategy import or state mutation."""\n    import stat\n    control_owner = native_control_owner()\n    support = Path(\'/input/qf_daily_support\')\n    manifest = binding.get(\'daily_support_sha256\')\n    expected = {\'executor/__init__.py\',\'executor/daily_probe_ctl.py\',\n                \'executor/daily_native_intents.py\',\'executor/daily_native_bridge.py\',\n                \'qf_daily_readonly_support.py\'}\n    if \'account_gate_scope\' in binding:\n        expected.add(\'executor/account_native_client.py\')\n        if binding[\'account_gate_scope\'].get(\'adapter_status\')==\'TEST_NATIVE_SHARED_BRIDGE_V2\':\n            expected.add(\'executor/account_native_ordinary.py\')\n    if type(manifest) is not dict or set(manifest) != expected:\n        raise RuntimeError(\'daily_support_manifest_required\')\n    for relative,digest in manifest.items():\n        path = support / relative\n        st = path.lstat()\n        if (path.resolve() != path or not stat.S_ISREG(st.st_mode) or st.st_uid != control_owner\n                or st.st_nlink != 1 or st.st_mode & 0o022 or st.st_size > 100_000\n                or hashlib.sha256(path.read_bytes()).hexdigest() != digest):\n            raise RuntimeError(\'daily_support_source_changed\')\n    return support, control_owner\nfrom zoneinfo import ZoneInfo,TZPATH\ntzfile=pathlib.Path(\'/usr/lib/zoneinfo/Asia/Tokyo\')\nassert len(tzfile.read_bytes())==309 and hashlib.sha256(tzfile.read_bytes()).hexdigest()==\'a02b9e66044dc5c35c5f76467627fdcba4aee1cc958606b85c777095cad82ceb\'\nassert \'ro\' in mounts.get(str(tzfile),[]) and \'/usr/lib/zoneinfo\' in TZPATH\nfrom datetime import datetime,timezone\nassert datetime(2026,10,24,tzinfo=timezone.utc).astimezone(ZoneInfo(\'Asia/Tokyo\')).hour==9\n'+ext+'\n'+marker)
    lock=lock_slot()
    try:
        result=stage03()
        _fresh,_cfg,_native,_consumer,_records,_statuses,_supervisor=context()
        final_legacy=legacy_flat(_records[OLD],_native)
        result.update(legacy_final_readback=final_legacy)
        result.update(scope='REAL_LINUX_ISOLATION_SUPPORT_LOAD_ONLY',
            account_root_reservation='NOT_TESTED',native_create_order='NOT_CALLED',
            old_loss_and_orders='PRESERVED',current_config_mutations=0)
        print(json.dumps(result,sort_keys=True));return result
    finally:os.close(lock)


ROOT225_RESULT_SHA='04424a04f739f9b2967749592dc027df16b03cc6ac8e4426597c43ce5778f738'
ROOT225_EXPECTED={'LIVE': False, 'all_seven_units_unchanged': True, 'at': '2026-10-25T18:13:47.522103+00:00', 'changed': 5, 'cost_application': 0, 'files': 24, 'import_rc': 0, 'import_stdout': '{"imports": {"executor.freqtrade_native_supervisor": "/opt/quant-fabric/06_services/research-executor-v1/releases/68784b0abe7761005aea1be7116a232daf2dbc0b/executor/freqtrade_native_supervisor.py", "executor.freqtrade_supervisor": "/opt/quant-fabric/06_services/research-executor-v1/releases/68784b0abe7761005aea1be7116a232daf2dbc0b/executor/freqtrade_supervisor.py", "executor.cost_quote_runtime_v2": "/opt/quant-fabric/06_services/research-executor-v1/releases/68784b0abe7761005aea1be7116a232daf2dbc0b/executor/cost_quote_runtime_v2.py", "producer.cost_quote_window_v2": "/opt/quant-fabric/06_services/research-executor-v1/releases/68784b0abe7761005aea1be7116a232daf2dbc0b/producer/cost_quote_window_v2.py", "producer.cost_quote_units_v2": "/opt/quant-fabric/06_services/research-executor-v1/releases/68784b0abe7761005aea1be7116a232daf2dbc0b/producer/cost_quote_units_v2.py"}, "calls_to_main_prepare_serve_start": false}\n', 'manifest_sha256': '0fe13926c6f020fa15d77c8120b94f1fb8ce25c77b5aa941f2d87b9b9dcc1b4c', 'new_config_plan_proof_window_or_service': False, 'old_prepared_support_unchanged': True, 'protected_unchanged': True, 'release': '/opt/quant-fabric/06_services/research-executor-v1/releases/68784b0abe7761005aea1be7116a232daf2dbc0b', 'source_base': '5759cbc94d5a63ab80e925f89b687e5f70f23731', 'source_commit_label': '68784b0abe7761005aea1be7116a232daf2dbc0b', 'stage': 'CODE_CUSTODY_AND_IMPORT_ONLY_NOT_ACTIVATION', 'stderr_bytes': 0, 'unchanged_base': 19}

def protected_directory(path):
    p=Path(path);row=p.lstat()
    need(p.resolve(strict=True)==p and stat.S_ISDIR(row.st_mode) and row.st_uid==0
         and not row.st_mode&0o022,'PROTECTED_HOST_DIRECTORY')

def verify_host_custody():
    import activation_candidate as candidate
    protected_directory(RELEASE)
    manifest_raw=read_file(RELEASE/'SOURCE_MANIFEST.json',10000)
    spec=json.loads(manifest_raw)
    files={}
    for name in spec['files']:
        need(name and not Path(name).is_absolute() and '..' not in Path(name).parts,'HOST_SOURCE_PATH')
        protected_directory((RELEASE/name).parent)
        files[name]=read_file(RELEASE/name,100000)
    proof=candidate.host_source_bytes(manifest_raw,files)
    original=read_file(EVENT/'R41_NATIVE_COST_CODE_CUSTODY_RESULT.json',16000)
    need(digest(original)==ROOT225_RESULT_SHA,'ACTUAL_ROOT225_CUSTODY_CHANGED')
    actual=json.loads(original)
    need(actual==ROOT225_EXPECTED,'ROOT225_ACTUAL_EVENT_SHAPE')
    return proof
