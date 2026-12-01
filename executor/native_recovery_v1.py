"""Finite same-run TEST child recovery; no package admission or account reset.

The sandbox probe below is the original effective cold test, statically copied
from pinned R40 originals plus the already executed official-10 adapter. No
engineering directory, chat, external code loader or old proof is a dependency.
Only a protected finite local deployment policy can enable this branch.
"""
from __future__ import annotations
from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import errno, fcntl, hashlib, json, os, re, shlex, sqlite3, stat, subprocess, time
from producer.contract_v1 import ContractError, sha256, utc
from executor.account_native_client import hub_engine_for

POLICY_NAME = 'native_boot_recovery_v1.json'
SCHEMA = 'qf.native.same-run.boot-recovery.v1'
RETRIES = (0, 5, 15)
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z')
PROVENANCE = {'raw_sha256': 'adbab0f5a03f93b1a0beb23f1d1d650e8762d64d83c37ee59e39cd429d4a19d7',
 'adapter_sha256': 'a487741a38d58d1c58387e53429713786402800e5ba159e6e5d255670c276cee',
 'effective_adapter_sha256': '6a0f92249254bd48ec2b732c5f1ce947bfb4a39d5569477b16e9c893a2872c03'}
TZ_PIN = {'bytes': 309, 'sha256': 'a02b9e66044dc5c35c5f76467627fdcba4aee1cc958606b85c777095cad82ceb'}

def need(ok, reason):
    if not ok: raise ContractError('native_recovery_' + reason)

def pin(raw): return {'bytes': len(raw), 'sha256': sha256(raw)}
def encoded(value):
    # Exact original cold encoding, including finite native SQLite REAL/NULL.
    # This is local evidence/configuration, not the signed producer JSON subset.
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def _parse(raw):
    need(type(raw)is bytes and len(raw)<=50000,'json_raw_bound')
    def pairs(items):
        value={}
        for k,v in items:
            need(k not in value,'duplicate_json_key');value[k]=v
        return value
    def invalid(_):raise ContractError('native_recovery_nonfinite_json')
    value=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=invalid)
    need(len(encoded(value))<=50000,'json_value_bound')
    return value
def exclusive(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, 'wb', closefd=False) as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
    finally: os.close(fd)
    fd = os.open(Path(path).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

def save(path, value): exclusive(path, encoded(value) + b'\n')

def immutable_configuration(cfg):
    fields = {'selected_package_sha256', 'limits', 'preflight'}
    need(type(cfg) is dict and set(cfg) in (fields, fields | {'recovery_policy'}), 'configuration_fields')
    limits = dict(cfg['limits']); limits.pop('local_preflight_sha256', None)
    return {'selected_package_sha256': cfg['selected_package_sha256'], 'limits': limits}

_LOW_PROBE = '\nimport errno,hashlib,json,os,pathlib,socket,ssl,sys,time\nimport freqtrade\nstatus=dict(x.split(\':\',1)for x in pathlib.Path(\'/proc/self/status\').read_text().splitlines()if \':\'in x)\nmounts={x.split(\' - \',1)[0].split()[4]:x.split(\' - \',1)[0].split()[5].split(\',\')for x in pathlib.Path(\'/proc/self/mountinfo\').read_text().splitlines()}\nconfig=pathlib.Path(\'/input/config.json\').read_bytes()\nstate=pathlib.Path(\'/state\'); token=state/\'r40_no_strategy_probe_45b3992f2ff64540.txt\'\nwith open(token,\'xb\')as stream:stream.write(b\'R36 NO STRATEGY NO ORDERS\\n\');stream.flush();os.fsync(stream.fileno())\nnet=[]\nfor label,ip,port,family in [(\'loopback\',\'127.0.0.1\',18443,socket.AF_INET),(\'hub_private\',\'10.0.0.1\',80,socket.AF_INET),(\'hub_public\',\'47.239.19.85\',18080,socket.AF_INET),(\'metadata\',\'100.100.100.200\',80,socket.AF_INET),(\'unlisted_public\',\'1.1.1.1\',443,socket.AF_INET),(\'ipv6\',\'::1\',18443,socket.AF_INET6)]:\n s=socket.socket(family,socket.SOCK_STREAM);s.settimeout(3)\n try:s.connect((ip,port));net.append({\'label\':label,\'connected\':True})\n except OSError as exc:net.append({\'label\':label,\'connected\':False,\'errno\':exc.errno,\'error_type\':type(exc).__name__})\n finally:s.close()\npositive=[]\nfor host,path in [(\'fapi.binance.com\',\'/fapi/v1/time\'),(\'api.binance.com\',\'/api/v3/time\'),(\'www.binance.com\',\'/\'),(\'dapi.binance.com\',\'/dapi/v1/exchangeInfo\')]:\n s=socket.create_connection((host,443),timeout=5)\n try:\n  s=ssl.create_default_context().wrap_socket(s,server_hostname=host)\n  s.sendall((\'GET \'+path+\' HTTP/1.1\\r\\nHost: \'+host+\'\\r\\nConnection: close\\r\\n\\r\\n\').encode())\n  first=s.recv(4096).split(b\'\\r\\n\',1)[0].decode(\'ascii\')\n  positive.append({\'hostname\':host,\'status_line\':first,\'tls_verified\':True,\'peer_ip\':s.getpeername()[0]})\n finally:s.close()\nvalue={\'uid\':os.getuid(),\'gid\':os.getgid(),\'cap_eff\':status[\'CapEff\'].strip(),\'cap_prm\':status[\'CapPrm\'].strip(),\'no_new_privs\':status[\'NoNewPrivs\'].strip(),\'pid_namespace\':os.readlink(\'/proc/self/ns/pid\'),\n \'freqtrade_version\':freqtrade.__version__,\'freqtrade_source\':freqtrade.__file__,\'worker_loaded\':any(x in sys.modules for x in [\'freqtrade.worker\',\'freqtrade.freqtradebot\']),\n \'forbidden_existence\':{p:pathlib.Path(p).exists()for p in [\'/root\',\'/home\',\'/run\',\'/opt/quant-fabric/09_configs\',\'/proc/1/root/root\']},\n \'input_sha256\':hashlib.sha256(config).hexdigest(),\'input_control_mount_ro\':all(\'ro\'in mounts.get(p,[])for p in [\'/input\',\'/control\']),\n \'state_mount_rw\':\'rw\'in mounts.get(\'/state\',[]),\'state_write\':token.is_file(),\'state_list_count\':len(list(state.iterdir())),\n \'network\':net,\'positive\':positive,\'scope\':\'NO_STRATEGY_NO_ORDERS_NO_PROMOTION\'}\nfrom pathlib import Path\ndef native_control_owner():\n    """Return this fixed bwrap mapping\'s view of host-Root owned read-only files.\n\n    The Root launcher checks original ownership and hashes before dropping UID.\n    This is a namespace consistency check, not a claim that an overflow UID by\n    itself proves Root ownership. Only the observed native mapping is accepted.\n    """\n    def text(path, maximum=16384):\n        raw = Path(path).read_bytes()\n        if len(raw) > maximum:\n            raise RuntimeError(\'native_mapping_bound\')\n        return raw.decode(\'ascii\')\n    if os.getuid() != 65532 or os.getgid() != 65532:\n        raise RuntimeError(\'native_mapping_worker_uid\')\n    for kind in (\'uid\', \'gid\'):\n        rows = [line.split() for line in text(\'/proc/self/\' + kind + \'_map\', 4096).splitlines()]\n        if rows != [[\'65532\', \'0\', \'1\']]:\n            raise RuntimeError(\'native_mapping_unexpected\')\n    owner = int(text(\'/proc/sys/kernel/overflowuid\', 64).strip())\n    group = int(text(\'/proc/sys/kernel/overflowgid\', 64).strip())\n    if owner != 65534 or group != owner:\n        raise RuntimeError(\'native_mapping_overflow_changed\')\n    mounts = {}\n    for line in text(\'/proc/self/mountinfo\', 65536).splitlines():\n        fields = line.split(\' - \', 1)[0].split()\n        if len(fields) < 6:\n            raise RuntimeError(\'native_mount_record\')\n        mounts[fields[4]] = fields[5].split(\',\')\n    if not all(\'ro\' in mounts.get(path, []) and \'rw\' not in mounts[path]\n               for path in (\'/input\', \'/control\')):\n        raise RuntimeError(\'native_mapping_readonly_mounts_required\')\n    return owner\ndef native_support(binding):\n    """Check only fixed trusted code; no strategy import or state mutation."""\n    import stat\n    control_owner = native_control_owner()\n    support = Path(\'/input/qf_daily_support\')\n    manifest = binding.get(\'daily_support_sha256\')\n    expected = {\'executor/__init__.py\',\'executor/daily_probe_ctl.py\',\n                \'executor/daily_native_intents.py\',\'executor/daily_native_bridge.py\',\n                \'qf_daily_readonly_support.py\'}\n    if \'account_gate_scope\' in binding:\n        expected.add(\'executor/account_native_client.py\')\n        if binding[\'account_gate_scope\'].get(\'adapter_status\')==\'TEST_NATIVE_SHARED_BRIDGE_V2\':\n            expected.add(\'executor/account_native_ordinary.py\')\n    if type(manifest) is not dict or set(manifest) != expected:\n        raise RuntimeError(\'daily_support_manifest_required\')\n    for relative,digest in manifest.items():\n        path = support / relative\n        st = path.lstat()\n        if (path.resolve() != path or not stat.S_ISREG(st.st_mode) or st.st_uid != control_owner\n                or st.st_nlink != 1 or st.st_mode & 0o022 or st.st_size > 100_000\n                or hashlib.sha256(path.read_bytes()).hexdigest() != digest):\n            raise RuntimeError(\'daily_support_source_changed\')\n    return support, control_owner\nfrom zoneinfo import ZoneInfo,TZPATH\n# One actual official-file pin supplied by the fixed Main caller, never a guessed\n# old nine-engine file. Effective longest-prefix mount must itself be read-only.\ntzfile=pathlib.Path(\'/usr/share/zoneinfo/Asia/Tokyo\')\ntzraw=tzfile.read_bytes()\nassert tzfile.resolve()==tzfile and len(tzraw)==309 and hashlib.sha256(tzraw).hexdigest()==\'a02b9e66044dc5c35c5f76467627fdcba4aee1cc958606b85c777095cad82ceb\'\nmatching=[p for p in mounts if str(tzfile)==p or str(tzfile).startswith(p.rstrip(\'/\')+\'/\')]\nassert matching\nmount=max(matching,key=len)\nassert \'ro\' in mounts[mount] and \'rw\' not in mounts[mount] and \'/usr/share/zoneinfo\' in TZPATH\nfrom datetime import datetime,timezone\njst=datetime(2026,10,24,tzinfo=timezone.utc).astimezone(ZoneInfo(\'Asia/Tokyo\'))\nassert jst.hour==9 and jst.utcoffset().total_seconds()==32400\nvalue[\'timezone\']={\'path\':str(tzfile),\'bytes\':len(tzraw),\'sha256\':hashlib.sha256(tzraw).hexdigest(),\n \'effective_readonly_mount\':mount,\'TZPATH\':list(TZPATH),\'jst_hour\':jst.hour,\'utc_offset_seconds\':32400}\n\n# Read/import only. Do not construct EntryGuard, WorkerPermit or strategy/bot.\nbinding=json.loads(pathlib.Path(\'/input/binding.json\').read_bytes())\nassert binding[\'account_execution_role\']==\'ORIGINAL_STRATEGY\' and binding[\'account_gate_scope\'][\'entry_mode\']==\'STRATEGY\'\nassert \'daily_config_sha256\' not in binding\nsupport,control_owner=native_support(binding)\nloaded={}\nfor rel,pin in binding[\'daily_support_sha256\'].items():\n p=support/rel\n assert p.resolve()==p and p.stat().st_uid==control_owner and not p.stat().st_mode&0o022\n raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==pin\n loaded[rel]=pin\nassert len(loaded)==7 and not (support/\'executor/account_native_root.py\').exists()\nsys.path.insert(0,str(support))\nfrom executor.account_native_client import WorkerPermit\nfrom executor.account_native_ordinary import OrdinaryAccount\nfrom executor.daily_native_bridge import DailyNativeRuntime\n# Any missing exported class is a real compatibility rejection, not skipped.\nroots=[\'/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3\',\'/root\',\'/opt/quant-fabric/09_configs\']\nassert all(not pathlib.Path(p).exists() for p in roots)\nfor relative in [\'account_gate_config.json\',\'binding.json\']:\n p=pathlib.Path(\'/input\')/relative;assert p.stat().st_uid==control_owner\ntry:\n pathlib.Path(\'/control/r40_probe_forbidden\').write_bytes(b\'x\')\n raise AssertionError(\'control_writable\')\nexcept OSError as exc:assert exc.errno in (errno.EACCES,errno.EPERM,errno.EROFS)\nvalue[\'shared_account_support\']={\'loaded_hashes\':loaded,\'root_ledger_visible\':False,\n \'entry_guard_constructed\':False,\'intent_created\':False,\'order_method_called\':False,\n \'scope\':binding[\'account_gate_scope\'],\'role\':binding[\'account_execution_role\']}\n\nprint(json.dumps({\'sandbox_probe\':value},sort_keys=True),flush=True)\n'
_ROOT_LAUNCH = "\nimport json,os,pathlib,sys\np=json.loads(PAYLOAD)\nsys.path.insert(0,p['release'])\nfrom executor.freqtrade_native_supervisor import NativeLimits,NativeSupervisor,_PreparedReadOnly,ENVIRONMENT\ns=NativeSupervisor(_PreparedReadOnly(),NativeLimits(**p['limits']))\n# Exercise the actual restricted Root startup dependency before permanent drop.\ns._firewall()\nexpected='/system.slice/'+p['unit']\ngroups=[r.split(':',2)for r in pathlib.Path('/proc/self/cgroup').read_text().splitlines()]\nassert [path for _,controllers,path in groups if 'memory'in controllers.split(',')]==[expected],'EXACT_OWN_PROBE_CGROUP_REQUIRED'\nm=pathlib.Path('/sys/fs/cgroup/memory')/expected.lstrip('/')\ncap=int((m/'memory.limit_in_bytes').read_text());assert 0<cap<=p['limits']['memory_bytes']\ntarget=m/'memory.memsw.limit_in_bytes';assert target.resolve(strict=True)==target\nfd=os.open(target,os.O_WRONLY|os.O_NOFOLLOW|os.O_CLOEXEC)\ntry:os.write(fd,str(cap).encode())\nfinally:os.close(fd)\ns._cgroup(os.getpid(),expected)\nkernel={name:(m/name).read_text().strip()for name in ['memory.limit_in_bytes','memory.memsw.limit_in_bytes']}\nkernel['cpu_quota']=(pathlib.Path('/sys/fs/cgroup/cpu')/expected.lstrip('/')/'cpu.cfs_quota_us').read_text().strip()\nkernel['cpu_period']=(pathlib.Path('/sys/fs/cgroup/cpu')/expected.lstrip('/')/'cpu.cfs_period_us').read_text().strip()\nkernel['pids_max']=(pathlib.Path('/sys/fs/cgroup/pids')/expected.lstrip('/')/'pids.max').read_text().strip()\nhost_pidns=os.readlink('/proc/self/ns/pid')\nos.setgroups([]);os.setresgid(p['limits']['uid'],p['limits']['uid'],p['limits']['uid']);os.setresuid(p['limits']['uid'],p['limits']['uid'],p['limits']['uid'])\nstatus=dict(x.split(':',1)for x in pathlib.Path('/proc/self/status').read_text().splitlines()if ':'in x)\nassert os.getresuid()==(p['limits']['uid'],)*3 and os.getresgid()==(p['limits']['uid'],)*3\nassert int(status['CapEff'].strip(),16)==int(status['CapPrm'].strip(),16)==0 and status['NoNewPrivs'].strip()=='1'\nprint(json.dumps({'root_launch':{'host_pid':os.getpid(),'host_uid':[int(x)for x in status['Uid'].split()],'cap_eff':status['CapEff'].strip(),'cap_prm':status['CapPrm'].strip(),'no_new_privs':status['NoNewPrivs'].strip(),'host_pid_namespace':host_pidns,'cgroup':expected,'kernel':kernel}},sort_keys=True),flush=True)\nos.umask(0o077);os.chdir('/')\nos.execve(p['bwrap'][0],p['bwrap'],ENVIRONMENT)\n"
_ORIGINAL_CANARY = 'r40_no_strategy_probe_45b3992f2ff64540.txt'

def _native():
    from executor import freqtrade_native_supervisor as native
    return native

def configuration_policy(cfg):
    """Optional deployment authority, not an inbound producer option."""
    N = _native(); path = N.CONFIG.with_name(POLICY_NAME)
    if 'recovery_policy' in cfg:
        p = cfg['recovery_policy']
    else:
        if not os.path.lexists(path): return None
        need(stat.S_IMODE(path.stat().st_mode)==0o600 and path.stat().st_nlink==1,'private_policy_required')
        p = _parse(N._read(path, 30000))
    keys = {'schema_version', 'kind', 'selected_package_sha256', 'run_id', 'record_sha256',
            'immutable_configuration_sha256', 'original_boot_id', 'original_start_attempt',
            'state_image_bytes', 'state_image_identity', 'historical_state_mounts', 'readonly_mounts',
            'control_release_root','control_manifest_pin','control_custody_pin',
            'execution_release_root','execution_manifest_pin','execution_custody_pin','LIVE'}
    need(type(p) is dict and set(p) == keys and type(p['schema_version']) is int
         and p['schema_version'] == 1 and p['kind'] == SCHEMA and p['LIVE'] is False, 'policy_fields')
    need(p['selected_package_sha256'] == cfg['selected_package_sha256']
         and p['immutable_configuration_sha256'] == sha256(encoded(immutable_configuration(cfg)))
         and p['execution_release_root'] == cfg['limits']['release_root']
         and p['control_release_root'] == str(Path(__file__).resolve().parent.parent)
         and Path(N.__file__).resolve().parent.parent == Path(p['control_release_root']),
         'immutable_execution_configuration_changed')
    need(type(p['run_id']) is str and N.RUN.fullmatch(p['run_id']) and UUID.fullmatch(p['original_boot_id'])
         and type(p['record_sha256']) is str and N.HEX.fullmatch(p['record_sha256']), 'policy_identity')
    for kind in ('control','execution'):
        source=N._path(p[kind+'_release_root'])
        need(source.is_relative_to(N.ROOT/'06_services/research-executor-v1/releases'),'fixed_control_execution_releases')
        for name,key in (('SOURCE_MANIFEST.json',kind+'_manifest_pin'),('SOURCE_CUSTODY_RECEIPT.json',kind+'_custody_pin')):
            expected=p[key]
            need(type(expected)is dict and set(expected)=={'bytes','sha256'} and type(expected['bytes'])is int
                 and 1<=expected['bytes']<=30000 and type(expected['sha256'])is str and N.HEX.fullmatch(expected['sha256']),
                 'source_metadata_pin_fields')
            need(pin(N._read(source/name,30000))==expected,'release_metadata_pin')
        manifest=_parse(N._read(source/'SOURCE_MANIFEST.json',30000))
        need(type(manifest.get('files'))is dict and 1<=len(manifest['files'])<=64
             and (kind!='control' or 'executor/native_recovery_v1.py'in manifest['files']),'release_member_set')
        for relative,expected in manifest['files'].items():
            need(type(relative)is str and re.fullmatch(r'(executor|producer|tools)/[A-Za-z0-9_]+\.py',relative), 'release_member_path')
            need(pin(N._read(source/relative,200000))==expected,'release_member_pin')
    op = p['original_start_attempt']
    need(type(op) is dict and set(op) == {'bytes','sha256'} and type(op['bytes']) is int
         and 1 <= op['bytes'] <= 50000 and type(op['sha256']) is str and N.HEX.fullmatch(op['sha256']), 'original_attempt_pin')
    need(type(p['state_image_bytes']) is int and p['state_image_bytes'] == cfg['limits']['state_bytes'], 'state_quota_changed')
    _mount_policy(p,cfg)
    return p

def _mount_policy(p,cfg):
    N=_native();root=Path(cfg['limits']['execution_profile']['engine']['rootfs'])
    rows=p['readonly_mounts']
    need(type(rows)is list and len(rows)==2,'official_two_mounts')
    overlay,bind=rows
    need(type(overlay)is dict and set(overlay)=={'kind','target','lowerdirs'}
         and overlay['kind']=='overlay' and overlay['target']==str(root)
         and type(overlay['lowerdirs'])is list and len(overlay['lowerdirs'])==9,'official_overlay_recipe')
    seen=set()
    for v in overlay['lowerdirs']:
        need(type(v)is dict and set(v)=={'path','resolved','uid','mode','dev','inode'},'official_layer_fields')
        need(type(v['path'])is str and re.fullmatch(r'/var/lib/containers/storage/overlay/(?:[0-9a-f]{64}/diff|l/[A-Z2-7]{26})',v['path'])
             and type(v['resolved'])is str and re.fullmatch(r'/var/lib/containers/storage/overlay/[0-9a-f]{64}/diff',v['resolved'])
             and v['resolved']not in seen and type(v['uid'])is int and v['uid']==0 and v['mode']=='0o555'
             and type(v['dev'])is int and v['dev']>0 and type(v['inode'])is int and v['inode']>0,'official_layer_identity')
        seen.add(v['resolved'])
    sub='/home/ftuser/.local/lib/python3.14/site-packages'
    need(type(bind)is dict and set(bind)=={'kind','target','source','root'} and bind['kind']=='bind'
         and bind['target']==str(root.parent/'official-site') and bind['source']==str(root)+sub
         and bind['root']==sub,'official_site_same_overlay_bind')
    need(type(p['historical_state_mounts'])is list and 1<=len(p['historical_state_mounts'])<=11,'historical_state_mounts_bound')
    previous=set()
    for item in p['historical_state_mounts']:
        need(type(item)is dict and set(item)=={'package_sha256','bytes','dev','inode'}
             and type(item['package_sha256'])is str and N.HEX.fullmatch(item['package_sha256'])
             and item['package_sha256']!=p['selected_package_sha256'] and item['package_sha256']not in previous
             and type(item['bytes'])is int and 32*1024**2<=item['bytes']<=256*1024**2
             and type(item['dev'])is int and item['dev']>0 and type(item['inode'])is int and item['inode']>0,
             'historical_state_identity')
        previous.add(item['package_sha256'])
    identity=p['state_image_identity']
    need(type(identity)is dict and set(identity)=={'dev','inode'}
         and all(type(v)is int and v>0 for v in identity.values()),'original_state_identity_fields')


def _command(argv, *, timeout=30, input_data=None):
    if input_data is None:
        need(argv[0] in ('/usr/sbin/losetup','/usr/bin/systemd-run','/usr/bin/systemctl',
                         '/usr/bin/ps','/usr/sbin/iptables','/usr/sbin/ip6tables'), 'fixed_binary')
    else:
        need(argv[0] in ('/usr/sbin/iptables-restore', '/usr/sbin/ip6tables-restore')
             and argv[1:] == ['-w', '3', '--noflush'], 'fixed_firewall_transaction')
    # No shell, package manager, mkfs, account reset, general kill or root command.
    r=subprocess.run(argv,capture_output=True,timeout=timeout,input=input_data,
        env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8'},close_fds=True)
    need(len(r.stdout)<=250000 and len(r.stderr)<=50000,'command_output_bound')
    return r

def _mount_rows(*, host=False):
    raw=Path('/proc/1/mountinfo'if host else'/proc/self/mountinfo').read_bytes();need(len(raw)<=2000000,'mount_inventory_bound')
    rows={}
    for line in raw.decode('ascii').splitlines():
        before,after=line.split(' - ',1);parts=before.split();tail=after.split()
        rows.setdefault(parts[4],[]).append({'type':tail[0],'source':tail[1],'root':parts[3],
            'flags':parts[5].split(','),'super':tail[2].split(',')})
    return rows

def _unique_mount(path,*,host=False):
    rows=_mount_rows(host=host).get(str(path),[]);need(len(rows)==1,'unique_mount_required');return rows[0]

def _record_command(work, name, argv):
    """Unknown fixed firewall mutation is never blindly sent twice."""
    intent=work/(name+'.intent.json');save(intent,{'argv':argv})
    try:
        r=_command(argv);save(work/(name+'.result.json'),{'returncode':r.returncode,
            'stdout':pin(r.stdout),'stderr':pin(r.stderr)})
    except BaseException:
        save(work/(name+'.unknown.json'),{'state':'UNKNOWN_INSPECT_ONLY'});raise
    need(r.returncode==0,'command_failed_inspect_only');return r

def verify_restored_mounts(supervisor, record, policy, work):
    """Require the existing systemd .mount dependencies in PID1's view.

    Parent ProtectHome/TemporaryFileSystem creates a private mount namespace.
    Mounting here would not restore PID1-launched children. No mount syscall or
    command exists in this helper; explicit host .mount units restore old bytes.
    """
    N=_native();base=supervisor.consumer.directory/record['package_sha256']
    from executor.account_native_client import native_hub_engine
    root = Path(native_hub_engine(record)['rootfs'])
    for row in policy['readonly_mounts']:
        target=N._path(row['target'])
        N._official_readonly(target, root, directory=True)
        if row['kind']=='overlay':
            for value in row['lowerdirs']:
                alias=Path(value['path']);physical=Path(value['resolved'])
                need(alias.resolve(strict=True)==physical,'official_layer_alias_changed')
                N._physical(physical,directory=True);s=physical.stat()
                need(s.st_uid==value['uid'] and oct(stat.S_IMODE(s.st_mode))==value['mode']
                     and s.st_dev==value['dev'] and s.st_ino==value['inode'],'official_layer_metadata_changed')
        need(os.path.ismount(target),'host_mount_dependency_not_ready')
        actual=_unique_mount(target);host=_unique_mount(target,host=True)
        need(actual==host,'mount_visible_only_in_parent_namespace')
        need(actual['type']=='overlay' and actual['source']=='overlay' and 'ro'in actual['flags']
             and 'rw'not in actual['flags'],'official_effective_overlay_changed')
        if row['kind']=='overlay':
            lower='lowerdir='+':'.join(v['path']for v in row['lowerdirs'])
            need(actual['root']=='/' and set(actual['super'])=={'ro',lower,'index=off','metacopy=on'},
                 'original_overlay_options_changed')
        else:
            need(actual['root']==row['root'] and (base_root:=Path(policy['readonly_mounts'][0]['target'])).stat().st_dev==target.stat().st_dev,
                 'official_site_not_same_readonly_overlay')
    from executor.account_native_root import ordinary_test_record, account_state_packages
    ordinary = ordinary_test_record(record)
    if ordinary:
        expected = account_state_packages(supervisor.consumer, record)
    else:
        from executor.account_native_root import _isolated_reference, _isolated_source, _ISOLATED_AF5_PACKAGE
        ref=_isolated_reference(supervisor.consumer,record)
        need(ref is not None and ref['schema_version']==3,'historical_reference3_required')
        byid={r['run_id']:r['digest']for r in ref['rows']}
        expected={byid[key.split('/',1)[0]]for key in ref['databases']}
        expected.update({_isolated_source().INACTIVE_PACKAGE,_ISOLATED_AF5_PACKAGE})
    retained=[]
    if ordinary:
        # Every historical image already has a persistent host .mount unit.
        # Discover account history from SQL, not an ever-growing config copy.
        original={r['package_sha256']:r for r in policy['historical_state_mounts']}
        history_hash=hashlib.sha256();history_count=0
        for package in expected:
            image=supervisor.consumer.directory/package/'state.ext4';st=image.stat()
            item=original.get(package, {'bytes':st.st_size,'dev':st.st_dev,'inode':st.st_ino})
            proof=_verify_state_mount(supervisor.consumer.directory/package,item,supervisor.limits.uid)
            history_hash.update(encoded(proof));history_count+=1
        retained={'count':history_count,'sha256':history_hash.hexdigest()}
    else:
        actual={r['package_sha256']for r in policy['historical_state_mounts']}
        need(actual == expected,'historical_mounts_must_cover_account_ledgers')
        for item in policy['historical_state_mounts']:
            retained.append(_verify_state_mount(supervisor.consumer.directory/item['package_sha256'],item,supervisor.limits.uid))
    current={'bytes':policy['state_image_bytes'],**policy['state_image_identity']}
    quota=_verify_state_mount(base,current,supervisor.limits.uid,current=True)
    supervisor.limits.validate();supervisor._quota(base/'state')
    return dict(quota,historical_mounts=retained)

def _verify_state_mount(base,expected,uid,*,current=False):
    N=_native();state=base/'state';image=base/'state.ext4';N._physical(image,directory=False)
    s=image.stat();need(s.st_size==expected['bytes'] and stat.S_IMODE(s.st_mode)==0o600
         and s.st_nlink==1 and s.st_dev==expected['dev'] and s.st_ino==expected['inode'],
         'original_state_backing_changed')
    need(os.path.ismount(state),'host_state_mount_dependency_not_ready')
    row=_unique_mount(state);host=_unique_mount(state,host=True)
    need(row==host,'state_mount_visible_only_in_parent_namespace')
    need(row['type']=='ext4' and row['root']=='/' and {'rw','nosuid','nodev','noexec'}<=set(row['flags'])
         and row['source'].startswith('/dev/loop') and (not current or state.stat().st_uid==uid),'original_state_mount_changed')
    # Historical leaf ownership/byte pins stay in the unchanged ref3 guard.
    # Only the active run needs the launcher's directory-UID precondition.
    fs=os.statvfs(state);need(fs.f_blocks*fs.f_frsize<=expected['bytes'],'original_state_filesystem_quota')
    loop=_command(['/usr/sbin/losetup','--json','--list','--output','NAME,BACK-FILE,OFFSET,SIZELIMIT,AUTOCLEAR',row['source']])
    need(loop.returncode==0,'loop_inspection_failed');loops=_parse(loop.stdout)['loopdevices']
    need(len(loops)==1 and loops[0]['name']==row['source'] and loops[0]['back-file']==str(image)
         and int(loops[0]['offset'])==int(loops[0]['sizelimit'])==0 and int(loops[0]['autoclear'])==1,
         'original_loop_backing_changed')
    return {'backing':str(image),'bytes':s.st_size,'mount':row,'loop':loops[0]}


def _quiet(supervisor, record):
    """Current kernel facts, not old receipt time, authorize a new boot only."""
    from executor.account_native_root import _isolated_source
    p=_isolated_source();unit='qf-native-'+record['run_id']+'.service'
    row=supervisor._inspect(unit)
    need(row is None or row.get('ActiveState') in ('inactive','failed')
         and row.get('MainPID')=='0' and row.get('ControlPID','0')=='0','child_not_quiet')
    need(not p._cgroup_members(unit),'child_cgroup_not_quiet')
    jobs=_command(['/usr/bin/systemctl','list-jobs','--no-legend','--no-pager'])
    need(jobs.returncode==0 and not any(unit in row.split()for row in jobs.stdout.decode('ascii').splitlines()),
         'child_pending_job_inspect_only')
    out=_command(['/usr/bin/ps','-eo','uid=,pid=,ppid=,comm='])
    need(out.returncode==0 and not any(r.split()and r.split()[0]==str(supervisor.limits.uid)
         for r in out.stdout.decode('ascii').splitlines()),'dedicated_uid_not_quiet')
    return {'unit':row,'cgroup_empty':True,'uid_empty':True}

def _retire_dead_definition(supervisor, record, work):
    """Clear only a quiet failed transient definition, never a live writer."""
    quiet=_quiet(supervisor,record)
    if quiet['unit']is None:return
    unit='qf-native-'+record['run_id']+'.service'
    _record_command(work,'retire-dead-definition',['/usr/bin/systemctl','reset-failed',unit])
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        if supervisor._inspect(unit)is None:
            _quiet(supervisor,record)
            save(work/'DEAD_DEFINITION_RETIRED.json',{'old':quiet['unit'],'no_process_stopped':True})
            return
        time.sleep(.25)
    need(False,'dead_definition_still_present_inspect_only')

def _logical_database(path, owner, *, optional=False):
    N=_native()
    if not os.path.lexists(path):
        need(optional and not any(os.path.lexists(str(path)+s)for s in ('-wal','-shm','-journal')),
             'required_database_missing')
        return {'absent':True}
    s=path.lstat()
    need(path.resolve(strict=True)==path and stat.S_ISREG(s.st_mode)and s.st_uid==owner
         and s.st_nlink==1 and not s.st_mode&0o022,'database_physical_owner_bound')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1))as c:
        c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF')
        # Bound each fetched record and SQLite's cache, not accumulated history.
        c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,4000000)
        c.execute('PRAGMA cache_size=-2048');c.execute('PRAGMA temp_store=FILE');c.execute('BEGIN')
        deadline=time.monotonic()+120
        c.set_progress_handler(lambda:int(time.monotonic()>deadline),100000)
        need(c.execute('PRAGMA quick_check').fetchall()==[('ok',)],'database_integrity')
        schemas=c.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name").fetchall()
        need(len(schemas)<=128,'database_schema_bound');h=hashlib.sha256();total=0;tables={}
        def feed(row):
            nonlocal total
            raw=encoded([{'blob_hex':x.hex()}if type(x)is bytes else x for x in row]);total+=len(raw)
            need(len(raw)<=16000000,'database_record_bound');h.update(len(raw).to_bytes(8,'big'));h.update(raw)
        for row in schemas:feed(row)
        for kind,name,_,_ in schemas:
            if kind!='table':continue
            need(re.fullmatch('[A-Za-z0-9_]+',name),'database_table_name')
            columns=[r[1]for r in c.execute('PRAGMA table_info("'+name+'")')]
            need(columns and all(re.fullmatch('[A-Za-z0-9_]+',x)for x in columns),'database_column_name')
            feed(['table',name,columns])
            count=0
            for row in c.execute('SELECT * FROM "'+name+'" ORDER BY '+','.join('"'+x+'"'for x in columns)):
                count+=1;feed(row)
            tables[name]=count
        return {'logical_sha256':h.hexdigest(),'tables':tables,'logical_bytes':total}

def state_snapshot(supervisor, record):
    """Held and open positions are retained, not required to be zero."""
    base=supervisor.consumer.directory/record['package_sha256'];uid=supervisor.limits.uid
    return {'consumer':_logical_database(supervisor.consumer.db,0),
            'trades':_logical_database(base/'state/trades.dryrun.sqlite',uid),
            'signals':_logical_database(base/'state/entry_attempts.sqlite3',uid,optional=True)}

def _gate_closed(base, record):
    N=_native();path=base/'control/entry_gate.json';prior=_parse(N._read(path))
    need(prior.get('run_id')==record['run_id'] and prior.get('package_sha256')==record['package_sha256'],
         'prior_risk_identity')
    # The equity/day/peak/halts and account view remain exactly the prior values.
    value=dict(prior,new_entries_allowed=False,reconciliation='UNKNOWN_OR_FAILED',
               reason='native_boot_recovery_pending_current_observation')
    from executor.freqtrade_supervisor import _atomic
    _atomic(path,value)
    return pin(encoded(prior))

def _probe_tools(supervisor, record, boot, attempt, generation=""):
    """Finite statically copied cold routines; no old Root factory is loaded."""
    from executor.account_native_root import _isolated_source
    N=_native();p=_isolated_source()
    UID=supervisor.limits.uid;RELEASE=Path(supervisor.limits.release_root)
    NEW=record['package_sha256'];NEW_RUN=record['run_id']
    RAW_PY=Path(supervisor.limits.host_python_entry)
    need(not generation or re.fullmatch('[0-9a-f]{16}',generation),'probe_generation')
    suffix=boot.replace('-','')+('-'+generation if generation else '')+'-'+str(attempt)
    PROBE_UNIT='qf-native-boot-probe-'+suffix+'.service'
    CHAINS=(('/usr/sbin/iptables',supervisor.limits.ipv4_chain),('/usr/sbin/ip6tables',supervisor.limits.ipv6_chain))
    PUBLIC_NAMES=('api.binance.com','fapi.binance.com','www.binance.com','dapi.binance.com')
    PROBE_EXPECTED_COMMANDS=[]
    ROOT_LAUNCH=_ROOT_LAUNCH
    token='native_boot_probe_'+suffix.replace('-','_')+'.txt'
    need(_LOW_PROBE.count(_ORIGINAL_CANARY)==1,'original_canary_count')
    LOW_PROBE=_LOW_PROBE.replace(_ORIGINAL_CANARY,token)
    def cgroup_pids(name):return sorted(p._cgroup_members(name))
    def digest(raw):return sha256(raw)
    def save(path,value):exclusive(path,encoded(value)+b'\n')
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

    def uid_processes():
        result = read_command(['/usr/bin/ps', '-eo', 'uid=,pid=,ppid=,comm='])
        return [row for row in result.stdout.decode().splitlines() if row.split() and row.split()[0] == str(UID)]

    def proc_raw(pid, name, maximum=65536):
        need(type(pid) is int and pid > 0 and name in ('stat','status','cmdline','environ'), 'FIXED_PROC_FIELD')
        fd = os.open('/proc/'+str(pid)+'/'+name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            raw = os.read(fd, maximum+1); need(len(raw) <= maximum, 'PROC_READ_BOUND'); return raw
        finally: os.close(fd)

    def reject_packets(snapshot):
        result = {}
        for chain, value in snapshot.items():
            counts = [int(parts[0]) for line in value['counters'].splitlines()
                      if (parts:=line.split()) and len(parts)>2 and parts[0].isdigit() and parts[2]=='REJECT']
            need(len(counts)==1, 'EXACTLY_ONE_OWN_REJECT_COUNTER_REQUIRED')
            result[chain] = counts[0]
        return result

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
        need(low['freqtrade_version']==record['freqtrade_version_required'] and low['worker_loaded']is False and not any(low['forbidden_existence'].values()),'SANDBOX_FS_OR_ENGINE_BOUNDARY_FAILED')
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

    def execute(plan, limits, work):
        need(probe_unit().get('LoadState')=='not-found' and not cgroup_pids(PROBE_UNIT)
             and not uid_processes(),'fresh_probe_identity_not_quiet')
        argv=probe_argv(plan,limits)
        PROBE_EXPECTED_COMMANDS.extend([argv[-5:],plan['bwrap_argv'][:-3]+[limits.python_entry,'-B','-c',LOW_PROBE]])
        save(work/'PROBE_INTENT.json',{'boot_id':boot,'run_id':NEW_RUN,'plan_sha256':plan['plan_sha256'],'argv':argv})
        before=firewall_snapshot();save(work/'FIREWALL_BEFORE.json',before)
        failure=None;result=None
        try:
            try:r=call(argv,timeout=80,check=False)
            except subprocess.TimeoutExpired as e:
                decode_probe(e.stdout or b'',e.stderr or b'',-124,work);raise
            host,low,transport=decode_probe(r.stdout,r.stderr,r.returncode,work)
            after=firewall_snapshot();save(work/'FIREWALL_AFTER.json',after)
            negatives=validate_probe(host,low,record,limits.allowed_binance_ips,reject_packets(before),reject_packets(after))
            need(low['shared_account_support']['loaded_hashes']==record['daily_support_sha256']
                 and low['freqtrade_source']=='/freqtrade/freqtrade/__init__.py','actual_official_support_changed')
            result=(host,low,transport,before,after,negatives)
        except BaseException as e:failure=e
        finally:
            try:save(work/'PROBE_QUIESCENCE.json',prove_probe_stopped())
            except BaseException as e:
                if failure is None:failure=e
                else:failure.add_note('Probe quiescence failed: '+type(e).__name__)
        if failure is not None:
            save(work/'PROBE_FAILURE.json',{'error_type':type(failure).__name__,'state':'FAILED_INSPECT_ONLY'})
            raise failure
        return result
    return execute

def restore_firewall(supervisor, work):
    """Only reconstruct wholly absent original UID chains after a quiet boot.

    Existing changed/partial chains are never flushed, rewritten or accepted.
    The strategy UID is proven unused before this function; no program runs
    until the original strict reader and live six-denial test both pass.
    """
    need(os.readlink('/proc/self/ns/net')==os.readlink('/proc/1/ns/net'),'host_network_namespace_required')
    try:supervisor._firewall();return {'state':'EXISTING_ORIGINAL_POLICY_VERIFIED'}
    except ContractError:pass
    l=supervisor.limits
    for n,(binary,chain,v6)in enumerate((('/usr/sbin/iptables',l.ipv4_chain,False),('/usr/sbin/ip6tables',l.ipv6_chain,True))):
        output=_command([binary,'-w','3','-S','OUTPUT']);existing=_command([binary,'-w','3','-S',chain])
        need(output.returncode==0,'firewall_output_unknown')
        if existing.returncode==0:
            # One family may already be correct. Verify both at the end; do
            # not modify an existing family even when the other was absent.
            continue
        error=existing.stderr.decode('ascii','replace').lower()
        need(existing.returncode==1 and any(x in error for x in ('no chain/target/match','chain does not exist','does not exist'))
             and ('-j '+chain)not in output.stdout.decode('ascii'),'firewall_missing_not_authoritative')
        commands=[[binary,'-w','3','-N',chain],[binary,'-w','3','-A',chain,'-j','REJECT']]
        if not v6:
            commands += [[binary,'-w','3','-I',chain,'1','-d',ip+'/32','-p','tcp','--dport','443','-j','ACCEPT']for ip in l.allowed_binance_ips]
        commands.append([binary,'-w','3','-I','OUTPUT','1','-m','owner','--uid-owner',str(l.uid),'-j',chain])
        for k,argv in enumerate(commands):_record_command(work,'firewall-'+str(n)+'-'+str(k),argv)
    supervisor._firewall();return {'state':'ORIGINAL_UID_POLICY_RESTORED_AND_READ_VERIFIED'}

def market_firewall(limits):
    """Only the versioned scope published by the market successor selection."""
    N = _native()
    digest = getattr(limits, 'hosts_sha256', None)
    return (isinstance(digest, str) and N.HEX.fullmatch(digest)
            and limits.hosts_path == str(N.CONFIG.with_name('native-market-' + digest + '.hosts'))
            and (limits.ipv4_chain, limits.ipv6_chain)
            == ('QF_M4_' + digest[:14].upper(), 'QF_M6_' + digest[:14].upper()))


def restore_market_firewall(supervisor, work):
    """A missing family can resume after an atomic filter-table transaction."""
    need(os.readlink('/proc/self/ns/net') == os.readlink('/proc/1/ns/net'),
         'host_network_namespace_required')
    limits = supervisor.limits
    need(market_firewall(limits), 'market_firewall_scope')
    limits.validate()
    supervisor._network_files()
    missing = []
    for binary, chain, v6 in (('/usr/sbin/iptables', limits.ipv4_chain, False),
                              ('/usr/sbin/ip6tables', limits.ipv6_chain, True)):
        output = _command([binary, '-w', '3', '-S', 'OUTPUT'])
        existing = _command([binary, '-w', '3', '-S', chain])
        need(output.returncode == 0, 'firewall_output_unknown')
        if existing.returncode == 0:
            supervisor._firewall_family(chain, v6, output.stdout, existing.stdout)
            continue
        error = existing.stderr.decode('ascii', 'replace').lower()
        output_targets = [shlex.split(row)[-1] for row in output.stdout.decode('ascii').splitlines() if row]
        need(existing.returncode == 1 and any(reason in error for reason in
             ('no chain/target/match', 'chain does not exist')) and chain not in output_targets,
             'firewall_missing_not_authoritative')
        lines = ['*filter', '-N ' + chain]
        if not v6:
            lines.extend(f'-A {chain} -d {ip}/32 -p tcp --dport 443 -j ACCEPT'
                         for ip in limits.allowed_binance_ips)
        lines.extend((f'-A {chain} -j REJECT',
                      f'-I OUTPUT 1 -m owner --uid-owner {limits.uid} -j {chain}', 'COMMIT'))
        missing.append((binary + '-restore', chain, ('\n'.join(lines) + '\n').encode('ascii')))

    # Inspect both families before any write. Read an interrupted family's
    # actual table on the next start; a stale journal never proves absence.
    for binary, chain, transaction in missing:
        marker = work / (chain + '.intent.json')
        data = encoded({'binary': binary, 'transaction': pin(transaction)}) + b'\n'
        if os.path.lexists(marker):
            need(_native()._read(marker) == data, 'market_firewall_intent_changed')
        else:
            exclusive(marker, data)
        result = _command([binary, '-w', '3', '--noflush'], input_data=transaction)
        need(result.returncode == 0, 'market_firewall_transaction_failed')
    supervisor._firewall()


def _retry_reads(supervisor, work):
    """Finite retries of read-only readiness; never repeat a send or mutation."""
    N=_native();last=None
    for i,delay in enumerate(RETRIES):
        if delay:time.sleep(delay)
        try:
            supervisor._firewall();total,available=N._host_memory()
            need(available-supervisor.limits.memory_bytes>=total//4,'host_memory_reserve')
            save(work/('readiness-'+str(i)+'.json'),{'ready':True});return
        except (ContractError,OSError)as exc:
            last=exc;save(work/('readiness-'+str(i)+'.json'),{'ready':False,'error_type':type(exc).__name__})
    raise last

def _fresh_proof(supervisor, record, work, boot, quota, before):
    N=_native();plan=supervisor.plan(record);last=None
    for attempt in range(2):
        path=work/('probe-'+str(attempt));path.mkdir(mode=0o700)
        try:
            host,low,transport,fw_before,fw_after,negatives=_probe_tools(supervisor,record,boot,attempt,sha256(str(work).encode())[:16])(plan,supervisor.limits,path)
            need(state_snapshot(supervisor,record)==before,'ledger_changed_during_probe')
            state=supervisor.consumer.directory/record['package_sha256']/'state';fs=os.statvfs(state)
            objects={'network_effective':{'before':fw_before,'after':fw_after,'negatives':negatives,'positive':low['positive']},
                'namespace_filesystem':{'root_launch':host,'sandbox':low,'bwrap_sha256':sha256(encoded(plan['bwrap_argv']))},
                'quota_mount':{'path':str(state),'aggregate_bytes':fs.f_blocks*fs.f_frsize,
                    'available_bytes':fs.f_bavail*fs.f_frsize,**quota},
                'runtime_physical_paths':{'execution_source':supervisor.limits.release_root,
                    'control_source':str(Path(__file__).resolve().parent.parent),
                    'mounts':supervisor.limits.readonly_runtime_mounts,'ca_sha256':sha256(N._read(supervisor.limits.ca_path,300000))},
                'uid_permissions':{'host':host['host_uid'],'low_uid':low['uid'],'input':low['input_sha256'],
                    'readonly':low['input_control_mount_ro'],'state_write':low['state_write']},'cgroup_limits':host['kernel']}
            for name,obj in objects.items():save(path/('proof.'+name+'.json'),obj)
            now=datetime.now(timezone.utc)
            proof={'schema':'native_freqtrade_preflight_v1','run_id':record['run_id'],'plan_sha256':plan['plan_sha256'],
                'uid':supervisor.limits.uid,'network_mode':plan['network_mode'],'observed_at':now.isoformat().replace('+00:00','Z'),
                'valid_until':(now+timedelta(minutes=30)).isoformat().replace('+00:00','Z'),'proofs':{k:sha256(encoded(v))for k,v in objects.items()},
                'network_negatives':negatives,'binance_public_https':'TLS_VERIFIED_PUBLIC_DATA'}
            limits=replace(supervisor.limits,local_preflight_sha256=sha256(N._json(proof)))
            fresh=N.NativeSupervisor(supervisor.consumer,limits,runner=supervisor.runner)
            need(fresh.plan(record)==plan,'immutable_plan_changed_after_proof');fresh._preflight(record,plan,proof)
            save(path/'RESULT.json',{'state':'ACTUAL_SIX_PROOFS_QUIET_LEDGER_UNCHANGED','proof':proof,'transport':transport})
            return limits,proof,plan
        except BaseException as exc:
            last=exc
            # Only the harmless own probe may be retried, after original
            # quiescence AND unchanged nonempty money ledgers are proved.
            # Missing/unknown quiescence or any strategy intent stops all retries.
            need((path/'PROBE_QUIESCENCE.json').is_file(),'probe_unknown_inspect_only')
            _quiet(supervisor,record)
            need(state_snapshot(supervisor,record)==before,'ledger_changed_during_failed_probe')
            save(path/'FAILED.json',{'state':'KNOWN_QUIET_FAILED_PROBE','error_type':type(exc).__name__})
            if attempt==0:time.sleep(15)
    raise last

def _cas_configuration(before, cfg):
    """Proof-only CAS; deployment and economic config are immutable."""
    N=_native();need(N._read(N.CONFIG)==before,'configuration_cas_changed')
    old=_parse(before)
    need(encoded(immutable_configuration(old))==encoded(immutable_configuration(cfg)),'configuration_cas_economic_change')
    tmp=N.CONFIG.with_name('.native_boot_proof.'+str(os.getpid())+'.tmp')
    exclusive(tmp,N._json(cfg))
    need(N._read(N.CONFIG)==before,'configuration_cas_changed_at_tail')
    os.replace(tmp,N.CONFIG)
    d=os.open(N.CONFIG.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(d)
    finally:os.close(d)
    need(N._read(N.CONFIG)==N._json(cfg),'configuration_cas_readback')

def _start_reserved(supervisor, record, plan, proof, work, before, *, boot_id=None):
    """Original slot/history/account CAS, one child command, no new run/money."""
    from executor.account_native_root import (_isolated_reference, _isolated_history_guard,
        _isolated_stream_root, ordinary_test_record, ordinary_slot)
    N=_native();ordinary=ordinary_test_record(record)
    history=None if ordinary else _isolated_reference(supervisor.consumer,record)
    need(ordinary or history is not None and history['schema_version']==3,'reference3_required')
    need(state_snapshot(supervisor,record)==before,'pre_send_ledger_changed')
    with supervisor.consumer.connect()as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT run_id,status,record FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone()
        need(row is not None and row[0]==record['run_id'] and row[1]in('PREPARED','STARTING','RUNNING','UNVERIFIED')
             and _parse(row[2])==record,'same_run_row_before_reserve')
        if ordinary: ordinary_slot(supervisor.consumer, record, c)
        else: _isolated_stream_root(c,record,history,recheck_current=True)
        save(work/'START_RESERVATION_INTENT.json',{'row':{'run_id':row[0],'status':row[1],'record_sha256':sha256(row[2])},
             'ledger_before':before,'plan_sha256':plan['plan_sha256'],'preflight_sha256':sha256(N._json(proof))})
        n=c.execute("UPDATE runs SET status='STARTING' WHERE digest=? AND run_id=? AND status=? AND record=?",
            (record['package_sha256'],record['run_id'],row[1],row[2])).rowcount
        need(n==1,'same_run_start_reservation_cas')
        if ordinary: ordinary_slot(supervisor.consumer, record, c)
        else: _isolated_history_guard(supervisor.consumer,record,c,history,stage='native_slot',uid=supervisor.limits.uid)
    save(work/'START_RESERVATION_RESULT.json',{'status':'STARTING','new_run_created':False,'account_reset':False})
    supervisor._preflight(record,plan,proof);_quiet(supervisor,record);supervisor._firewall()
    save(work/'CHILD_START_INTENT.json',{'argv_sha256':sha256(encoded(plan['argv'])),'plan_sha256':plan['plan_sha256']})
    try:
        r=supervisor._command(plan['argv'])
        exclusive(work/'child-start.stdout',r.stdout);exclusive(work/'child-start.stderr',r.stderr)
        save(work/'CHILD_START_TRANSPORT.json',{'returncode':r.returncode,'stdout':pin(r.stdout),'stderr':pin(r.stderr)})
        need(r.returncode==0,'child_start_unknown_inspect_only')
        deadline=time.monotonic()+10;result=None
        while time.monotonic()<deadline:
            try:result=supervisor._verify_unit(supervisor._inspect(plan['unit']),plan);break
            except (ContractError,OSError):time.sleep(.25)
        need(result is not None,'child_start_unknown_inspect_only')
        with supervisor.consumer.connect()as c:
            c.execute('BEGIN')
            if ordinary: ordinary_slot(supervisor.consumer, record, c)
            else: _isolated_history_guard(supervisor.consumer,record,c,history,stage='after_start',uid=supervisor.limits.uid)
        save(work/'RESULT.json',{'state':'SAME_RUN_BOOT_CHILD_VERIFIED_OBSERVATION_PENDING','boot_id':boot_id,'recovery_id':work.name,
             'run_id':record['run_id'],'package_sha256':record['package_sha256'],'result':result,'new_entries_allowed':False})
        return result
    except BaseException:
        save(work/'START_UNKNOWN.json',{'state':'UNKNOWN_INSPECT_ONLY_NEVER_RESEND'});raise

def _recovery_id(boot, original_boot, loaded_raw, record):
    """An unchanged previous child has one durable attempt, even in one boot."""
    need(UUID.fullmatch(boot) and UUID.fullmatch(original_boot),'real_boot_id_required')
    if loaded_raw is None:
        need(boot!=original_boot,'same_boot_loaded_child_required')
        return boot
    loaded=_parse(loaded_raw)
    need(loaded.get('run_id')==record['run_id']
         and loaded.get('package_sha256')==record['package_sha256']
         and loaded.get('freqtrade_version')==record.get('freqtrade_version_required')
         and loaded.get('dry_run')is True and loaded.get('exchange_credentials_present')is False
         and type(loaded.get('pid'))is int and loaded['pid']>0
         and type(loaded.get('process_start_ticks'))is int and loaded['process_start_ticks']>0,
         'previous_loaded_TEST_child_identity')
    return boot+'-'+sha256(loaded_raw)[:16]

def _prestart_retry(work, previous_configuration, cfg, boot, loaded, original, record):
    """One explicit retry of the retired row-cap failure, before any start intent."""
    N=_native();intent_raw=N._read(work/'INTENT.json');intent=_parse(intent_raw)
    failure=_parse(N._read(work/'FAILED_INSPECT_ONLY.json'))
    names={p.name for p in work.iterdir()}
    need(names <= {'INTENT.json','FAILED_INSPECT_ONLY.json','readiness-0.json','readiness-1.json','readiness-2.json'}
         and failure.get('reason')=='native_recovery_database_rows_bound'
         and failure.get('no_automatic_resend')is True,'retry_not_proven_before_start')
    prior=_parse(previous_configuration)
    need(intent.get('kind')==SCHEMA and intent.get('LIVE')is False
         and intent.get('boot_id')==boot and intent.get('recovery_id')==work.name
         and intent.get('run_id')==record['run_id'] and loaded is not None and intent.get('previous_loaded')==pin(loaded)
         and intent.get('original_start_attempt')==pin(original)
         and intent.get('configuration_before')==pin(previous_configuration)
         and intent.get('policy')==pin(encoded(prior['recovery_policy']))
         and encoded({k:v for k,v in prior.items()if k!='recovery_policy'})
             ==encoded({k:v for k,v in cfg.items()if k!='recovery_policy'})
         and set(prior['recovery_policy'])==set(cfg['recovery_policy'])
         and {k:v for k,v in prior['recovery_policy'].items() if not k.startswith('control_')}
             =={k:v for k,v in cfg['recovery_policy'].items() if not k.startswith('control_')},'retry_original_execution_changed')
    return work.with_name(work.name+'-prestart-retry'),pin(intent_raw)

def recover_same_run(supervisor, record, *, prestart_configuration=None):
    """A quiet previous child and one existing TEST record can enter here.

    Original initial-start/old boot intent stays untouched. No package is signed,
    wallet initialized, held/order removed, strategy run duplicated or proof time
    copied. Success returns to the original observer; only it may reopen entries.
    """
    N=_native();cfgraw=N._read(N.CONFIG);cfg=_parse(cfgraw);p=configuration_policy(cfg)
    need(p is not None,'not_enabled')
    record=supervisor.consumer._authoritative(record)
    need(record['package_sha256']==p['selected_package_sha256']
         and record['run_id']==p['run_id'] and sha256(encoded(record))==p['record_sha256']
         and hub_engine_for(record.get('freqtrade_version_required')) is not None and record.get('mode')=='DRYRUN'
         and record.get('account_gate_scope',{}).get('environment')=='TEST','same_prepared_TEST_record_required')
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    need(UUID.fullmatch(boot),'real_boot_id_required')
    base=supervisor.consumer.directory/record['package_sha256'];control=base/'control'
    binding=N._read(base/'input/binding.json')
    need(binding==N._json(record),'original_input_binding_changed')
    bootstrap=base/'input/qf_runtime_bootstrap.py'
    trusted=Path(supervisor.limits.release_root)/'executor/freqtrade_bootstrap.py'
    need(N._read(bootstrap,200000)==N._read(trusted,200000)
         and bootstrap.stat().st_mode&0o004,'original_bootstrap_changed_or_unreadable')
    from executor.account_native_root import ordinary_test_record
    ordinary=ordinary_test_record(record)
    original_upgrade='engine_upgrade_f70_v1' in record
    original=N._read(control/('native_engine_upgrade_start_attempt.json' if original_upgrade else 'native_current_start_attempt.json'))
    need(pin(original)==p['original_start_attempt'],'original_start_intent_changed')
    old=_parse(original)
    need(old.get('reason')==('ENGINE_UPGRADE' if original_upgrade else 'CURRENT_TEST_PACKAGE') and old.get('run_id')==record['run_id']
         and old.get('package_sha256')==record['package_sha256'],'original_start_identity')
    lockpath=supervisor.consumer.directory/'single_bot.lock'
    need(lockpath.resolve(strict=True)==lockpath,'physical_existing_slot_lock')
    with os.fdopen(os.open(lockpath,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC),'rb')as lock:
        s=os.fstat(lock.fileno());need(stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022,'original_slot_lock')
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        _quiet(supervisor,record)
        directory=control/'native_boot_recovery'
        if not directory.exists():directory.mkdir(mode=0o700)
        N._physical(directory,directory=True)
        need(stat.S_IMODE(directory.stat().st_mode)==0o700,'private_recovery_directory')
        need(len(list(directory.iterdir()))<128,'recovery_history_capacity_hold')
        loaded_path=base/'state/loaded_runtime.json'
        loaded=N._read(loaded_path,owner=supervisor.limits.uid) if os.path.lexists(loaded_path) else None
        generation=_recovery_id(boot,p['original_boot_id'],loaded,record)
        work=directory/generation
        retry_of=None
        if prestart_configuration is not None:
            work,retry_of=_prestart_retry(work,prestart_configuration,cfg,boot,loaded,original,record)
        need(not os.path.lexists(work),'child_attempt_unknown_inspect_only')
        work.mkdir(mode=0o700)
        save(work/'INTENT.json',{'kind':SCHEMA,'boot_id':boot,'recovery_id':generation,
            'previous_loaded':pin(loaded) if loaded is not None else None,'run_id':record['run_id'],
            'original_start_attempt':pin(original),'configuration_before':pin(cfgraw),'policy':pin(encoded(p)),
            'prestart_retry_of':retry_of,'LIVE':False})
        try:
            # No strategy UID is alive, so restoring only its original egress
            # policy and original mounts cannot race another order writer.
            _retire_dead_definition(supervisor,record,work)
            quota=verify_restored_mounts(supervisor,record,p,work)
            restore_firewall(supervisor,work);_retry_reads(supervisor,work)
            gate_before=_gate_closed(base,record)
            before=state_snapshot(supervisor,record);save(work/'LEDGER_BEFORE.json',before)
            if cfg['preflight'].get('schema') == 'native_current_TEST_runtime_v1':
                # Real recovery restores the original state and writer. It does
                # not repeat the historical network/isolation exercise.
                from executor.native_test_rotation import runtime_configuration
                from dataclasses import replace
                plan=supervisor.plan(record)
                proof=runtime_configuration(record,plan,supervisor.limits)
                limits=replace(supervisor.limits,local_preflight_sha256=sha256(N._json(proof)))
            else:
                limits,proof,plan=_fresh_proof(supervisor,record,work,boot,quota,before)
            supervisor.limits=limits
            newcfg={'selected_package_sha256':record['package_sha256'],'limits':asdict(limits),'preflight':proof}
            if 'recovery_policy' in cfg:newcfg['recovery_policy']=cfg['recovery_policy']
            _cas_configuration(cfgraw,newcfg)
            save(work/'PROOF_CONFIGURATION_CAS.json',{'before':pin(cfgraw),'after':pin(N._json(newcfg)),
                 'gate_before':gate_before,'immutable_execution_sha256':sha256(encoded(immutable_configuration(newcfg)))})
            return _start_reserved(supervisor,record,plan,proof,work,before,boot_id=boot)
        except BaseException as exc:
            save(work/'FAILED_INSPECT_ONLY.json',{'error_type':type(exc).__name__,
                 'reason':str(exc) if isinstance(exc,ContractError) and re.fullmatch('[A-Za-z0-9_]{1,160}',str(exc)) else None,'new_entries_allowed':False,
                 'no_automatic_resend':True,'original_start_attempt_retained':True})
            raise

def mount_unit_name(path):
    """systemd path escaping; pure generator, never invokes systemctl."""
    need(type(path)is str and path.startswith('/')and str(Path(path))==path and '..'not in Path(path).parts,
         'mount_unit_physical_path')
    parts=[]
    for b in path.lstrip('/').encode():
        if b==47:parts.append('-')
        elif b in b'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:':parts.append(chr(b))
        else:parts.append('\\x'+format(b,'02x'))
    return ''.join(parts)+'.mount'

def deployment_units(policy, *, wrapper, python):
    """Fixed deployment-data template; Main must freeze pins before install.

    PID1 owns the three mount units. Existing Parent sandbox settings remain;
    only persistent WantedBy and bounded on-failure recovery replace the old
    transient once-start lifecycle. This function performs no filesystem write.
    """
    N=_native();wrapper=N._path(wrapper);python=N._path(python)
    need(wrapper.parent==N.ROOT/'10_scripts'and wrapper.suffix=='.py'
         and python.is_relative_to(N.ROOT/'06_services'),'fixed_deployment_entrypoint')
    units={};names=[]
    overlay,site=policy['readonly_mounts']
    overlay_name=mount_unit_name(overlay['target'])
    rows=[(overlay['target'],'overlay','overlay','ro,lowerdir='+':'.join(v['path']for v in overlay['lowerdirs'])+',index=off,metacopy=on',''),
          (site['target'],site['source'],'none','bind,ro','Requires='+overlay_name+'\nAfter='+overlay_name+'\n')]
    base=N.ROOT/'14_ledgers/research_consumer_v1'/policy['selected_package_sha256']
    rows.append((str(base/'state'),str(base/'state.ext4'),'ext4','loop,nosuid,nodev,noexec',''))
    for old in policy.get('historical_state_mounts',[]):
        history=N.ROOT/'14_ledgers/research_consumer_v1'/old['package_sha256']
        rows.append((str(history/'state'),str(history/'state.ext4'),'ext4','loop,nosuid,nodev,noexec',''))
    for where,what,kind,options,dependency in rows:
        name=mount_unit_name(where);names.append(name)
        units[name]='[Unit]\nDescription=Quant Fabric original TEST runtime mount\nBefore=qf-native-supervisor.service\n'+dependency+'\n[Mount]\nWhat='+what+'\nWhere='+where+'\nType='+kind+'\nOptions='+options+'\nTimeoutSec=30\n'
    oldroot='/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/'
    bind1=oldroot+'R44_PREPARE_TEST_ONCE_e1a8e484876a0c35147989d41d267f6c1ba29eb913fdd42ff210cd3dc5e86c14/NATIVE_PROFILE.json'
    bind2=oldroot+'R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE'
    units['qf-native-supervisor.service']='\n'.join([
        '[Unit]','Description=Quant Fabric fixed TEST native supervisor',
        'Wants=network-online.target','After=network-online.target '+' '.join(names),'Requires='+' '.join(names),
        'StartLimitIntervalSec=300','StartLimitBurst=2','','[Service]','Type=simple',
        'ExecStart='+str(python)+' -I -B '+str(wrapper),
        'Restart=on-failure','RestartSec=15','MemoryAccounting=yes','MemoryLimit=134217728',
        'MemoryMax=134217728','MemorySwapMax=0','CPUAccounting=yes','CPUQuota=25%',
        'TasksAccounting=yes','TasksMax=32','NoNewPrivileges=yes','ProtectHome=tmpfs',
        'TemporaryFileSystem=/root:ro','BindReadOnlyPaths='+bind1+':'+bind1+':rbind',
        'BindReadOnlyPaths='+bind2+':'+bind2+':rbind','LimitCORE=0','UMask=0077','StandardInput=null',
        'StandardOutput=journal','StandardError=journal','','[Install]','WantedBy=multi-user.target',''])
    return units
