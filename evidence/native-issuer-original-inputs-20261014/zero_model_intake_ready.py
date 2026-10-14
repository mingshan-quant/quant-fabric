"""Finite HOME/scripts entry for the original Hermes no_agent job.

READY is observation, never authority. Main must verify the original job and
actual Hermes parent before publishing the existing protected intake activation.
exec preserves the script PID/direct parent and replaces its interpreter state.
Only a create-once public observation file is written. No SDK, HOME database,
credential, signer, scheduler or subprocess is opened.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

ROOT = Path('/opt/quant-fabric')
CONFIG = '09_configs/deterministic_issuer_ready.json'
ACTIVATION = '09_configs/deterministic_issuer_intake.json'
OWNER_SHA = '4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'


def need(ok, reason):
    if not ok:raise ValueError('deterministic_ready:'+reason)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def read(path, maximum):
    path=Path(path)
    need(path.is_absolute() and path.resolve(strict=True)==path,'physical_path')
    with path.open('rb') as f:
        before=os.fstat(f.fileno())
        need(stat.S_ISREG(before.st_mode),'regular_file')
        raw=f.read(maximum+1);after=os.fstat(f.fileno())
    need(len(raw)<=maximum and (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)
         ==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)
         and len(raw)==before.st_size,'bounded_stable_file')
    return raw


def protected(path):
    path=Path(path)
    for p in (path,*path.parents):
        s=p.lstat()
        need(not stat.S_ISLNK(s.st_mode) and s.st_uid==0 and s.st_mode&0o022==0,
             'protected_publication')
    return read(path,131072)


def executable_hash(path):
    """Physical executable only: <=128MiB hashed in <=1MiB reads.

    Text/JSON/source readers keep their existing limits. Check the opened object
    and final pathname as well as size/mtime/ctime; replacement or in-place drift
    rejects. This assumes the existing protected immutable installation policy.
    """
    import stat
    path = Path(path)
    need(path.is_absolute() and path.resolve(strict=True) == path, 'executable_physical_path')
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= 128*1024*1024,
          'executable_size_bound')
    def identity(st):
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        need(identity(os.fstat(stream.fileno())) == identity(before), 'executable_open_changed')
        value = hashlib.sha256(); count = 0
        for _ in range(129):
            block = stream.read(1024*1024)
            if not block:
                break
            count += len(block)
            need(count <= before.st_size, 'executable_read_changed')
            value.update(block)
        need(count == before.st_size and identity(os.fstat(stream.fileno())) == identity(before),
              'executable_read_changed')
    need(path.resolve(strict=True) == path and identity(path.lstat()) == identity(before),
          'executable_path_changed')
    return value.hexdigest()


def executable_ref(root, value):
    need(type(value) == dict and set(value) == {'path', 'sha256'}, 'exact_reference')
    rel = Path(value['path'])
    need(not rel.is_absolute() and '..' not in rel.parts, 'relative_reference')
    path = root / rel
    need(executable_hash(path) == value['sha256'], 'reference_changed')
    return path


def ref(root, value, maximum=1048576):
    need(type(value)==dict and set(value)=={'path','sha256'},'exact_reference')
    rel=Path(value['path'])
    need(not rel.is_absolute() and '..' not in rel.parts,'relative_reference')
    path=root/rel;raw=read(path,maximum)
    need(sha(raw)==value['sha256'],'reference_changed')
    return path,raw


def process(pid):
    base=Path('/proc')/str(pid)
    # procfs files report zero st_size, so do not use the regular-file reader.
    def proc(name, maximum):
        with (base/name).open('rb') as f:raw=f.read(maximum+1)
        need(len(raw)<=maximum,'process_bound');return raw
    first=proc('stat',16384).decode().rsplit(')',1)[1].split()
    exe=Path(os.readlink(base/'exe')).resolve(strict=True)
    status=proc('status',65536).decode().splitlines()
    value={'pid':pid,'start_ticks':int(first[19]),
        'uid':next(int(r.split()[1]) for r in status if r.startswith('Uid:')),
        'executable':str(exe),'executable_sha256':executable_hash(exe),
        'cmdline_sha256':sha(proc('cmdline',65536)),
        'cgroup_sha256':sha(proc('cgroup',65536))}
    second=proc('stat',16384).decode().rsplit(')',1)[1].split()
    need(first[1]==second[1] and first[19]==second[19]
         and Path(os.readlink(base/'exe')).resolve(strict=True)==exe
         and sha(proc('cmdline',65536))==value['cmdline_sha256']
         and sha(proc('cgroup',65536))==value['cgroup_sha256'],'parent_changed')
    return value


def configuration(root):
    raw=protected(root/CONFIG);cfg=json.loads(raw)
    need(set(cfg)=={'schema_version','mission','home','script_sha256','owner_source',
                   'bootstrap','source_scope','owner_scope','python','request','wait_seconds'},
         'configuration_fields')
    need(cfg['schema_version'] in {'hermes_no_agent_ready_exec_v1',
         'hermes_no_agent_ready_exec_v2_isolated_sources'} and cfg['mission']==MISSION
         and type(cfg['wait_seconds']) is int and 1<=cfg['wait_seconds']<=120,
         'configuration_contract')
    home=Path(cfg['home']);script=Path(__file__).absolute()
    need(home.is_absolute() and home.resolve(strict=True)==home
         and script==home/'scripts'/'zero_model_intake_ready.py'
         and sha(protected(script))==cfg['script_sha256'],'original_HOME_script')
    _,owner=ref(root,cfg['owner_source'],14122)
    need(len(owner)==14122 and cfg['owner_source']['sha256']==OWNER_SHA,'original_Owner')
    for key in ('bootstrap','source_scope','owner_scope','request'):
        ref(root,cfg[key],1048576)
    executable_ref(root,cfg['python'])
    if cfg['schema_version']=='hermes_no_agent_ready_exec_v1':
        need(cfg['bootstrap']['path']=='10_scripts/research_consumer_bootstrap.py',
             'original_bootstrap')
    else:
        source=json.loads(ref(root,cfg['source_scope'])[1])
        relative=isolated_directory(source)
        need(cfg['bootstrap']['path']==relative+'/research_consumer_bootstrap.py',
             'isolated_bootstrap')
    return cfg,sha(raw)

def isolated_directory(source):
    need(set(source)=={'schema_version','mission','source_directory','replacement_source_pins'}
         and source['schema_version']=='hermes_intake_source_publication_v1'
         and source['mission']==MISSION,'isolated_source_publication')
    pins=source['replacement_source_pins']
    members={'active_root_contract.py','canonical_delivery_registry.py',
        'deterministic_delegation_review.py','deterministic_intake_sources.py',
        'hermes_deterministic_intake.py','hub_canonical_accept.py',
        'research_consumer_bootstrap.py','research_deterministic_grant.py',
        'research_development_supply.py','research_development_supply_contract.py'}
    need(type(pins) is dict and set(pins)==members and
         all(type(p) is str and len(p)==64 and all(c in '0123456789abcdef' for c in p)
             for p in pins.values()),'isolated_source_pins')
    digest=sha(json.dumps(pins,sort_keys=True,separators=(',',':')).encode())
    relative='11_packages/research_supply/issuer-source-'+digest+'/runtime'
    need(source['source_directory']==relative,'isolated_source_directory')
    return relative


def protected_directory(path):
    for p in (path,*path.parents):
        s=p.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and s.st_mode&0o022==0,
             'protected_READY_directory')


def publish_ready(root, cfg, cfgsha, observation):
    # Original cron captures stdout until the script exits. This fixed sink is
    # readable while it waits; it contains observation only, never authority.
    requestsha=cfg['request']['sha256']
    need(type(requestsha) is str and len(requestsha)==64
         and all(c in '0123456789abcdef' for c in requestsha),'request_digest')
    directory=root/'11_packages'/'research_supply'/('intake-ready-'+requestsha+'-'+cfgsha)
    protected_directory(root)
    for p in (root/'11_packages',root/'11_packages'/'research_supply',directory):
        protected_directory(p.parent)
        try:p.mkdir(mode=0o750)
        except FileExistsError:pass
        protected_directory(p)
    raw=(json.dumps(observation,sort_keys=True)+'\n').encode()
    need(len(raw)<=4096,'READY_bound')
    path=directory/'READY.json'
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o640)
    with os.fdopen(fd,'wb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    # Keep this evidence on failure. Occupied request/config does not retry.
    return path


def ready_exec(root=ROOT):
    need(not sys.argv[1:] and os.geteuid()==0,'fixed_native_entry')
    root=Path(root).resolve(strict=True);cfg,cfgsha=configuration(root)
    parent_pid=os.getppid();parent=process(parent_pid)
    need(parent['uid']==0 and os.getppid()==parent_pid,'native_parent')
    deadline=time.monotonic()+cfg['wait_seconds']
    # No argv, HOME content, request body, key or credential is projected.
    observation={'schema_version':'hermes_intake_READY_observation_v1',
        'script_pid':os.getpid(),'parent':parent,'config_sha256':cfgsha,
        'script_sha256':cfg['script_sha256'],'request_sha256':cfg['request']['sha256'],
        'observed_utc':datetime.now(timezone.utc).isoformat(),'wait_seconds':cfg['wait_seconds'],
        'authority':False,'model_calls':0,'provider_calls':0}
    path=publish_ready(root,cfg,cfgsha,observation)
    print(json.dumps(dict(observation,ready_file=str(path.relative_to(root)))),flush=True)
    while time.monotonic()<deadline:
        # Unrelated old activation is not reused. A matching invalid/expired
        # activation fails; absence waits only within the original finite job.
        if (root/ACTIVATION).exists():
            active=json.loads(protected(root/ACTIVATION))
            if active.get('request')==cfg['request']:
                isolated=cfg['schema_version']=='hermes_no_agent_ready_exec_v2_isolated_sources'
                fields={'schema_version','mission','owner_source','active_root_sha256',
                     'entry','python','source_pins','hermes_parent','request','not_before','expires_at'}
                if isolated:fields.add('source_directory')
                need(set(active)==fields
                     and active['schema_version']==('hermes_zero_model_intake_activation_v2_isolated_sources'
                         if isolated else 'hermes_zero_model_intake_activation_v1')
                     and active['mission']==MISSION and active['owner_source']==cfg['owner_source']
                     and active['python']==cfg['python'] and active['hermes_parent']==parent,
                     'actual_original_activation')
                source=json.loads(ref(root,cfg['source_scope'])[1])
                relative=isolated_directory(source) if isolated else '10_scripts'
                if isolated:need(active['source_directory']==relative,'isolated_activation_directory')
                need(source.get('replacement_source_pins')==active['source_pins']
                     and 0<len(active['source_pins'])<=32
                     and active['source_pins'].get('research_consumer_bootstrap.py')==cfg['bootstrap']['sha256']
                     and active['entry']['path']==relative+'/hermes_deterministic_intake.py'
                     and active['source_pins'].get('hermes_deterministic_intake.py')==active['entry']['sha256'],
                     'compiled_source_closure')
                for name,pin in active['source_pins'].items():
                    need(Path(name).name==name and name.endswith('.py'),'source_name')
                    ref(root,{'path':relative+'/'+name,'sha256':pin},524288)
                python=executable_ref(root,cfg['python'])
                bootstrap,_=ref(root,cfg['bootstrap'])
                entry,_=ref(root,active['entry'],524288)
                again,againsha=configuration(root)
                need(again==cfg and againsha==cfgsha and os.getppid()==parent_pid
                     and process(parent_pid)==parent,'READY_identity_changed')
                # Pure final clock read follows fallible source/process reads.
                start=datetime.fromisoformat(active['not_before'])
                end=datetime.fromisoformat(active['expires_at']);now=datetime.now(timezone.utc)
                need(start.tzinfo is not None and end.tzinfo is not None
                     and 0<(end-start).total_seconds()<=3600 and start<=now<end
                     and time.monotonic()<deadline,'activation_expired')
                argv=[str(python),'-I','-B',str(bootstrap),'--root',str(root),
                    '--scope',str(root/cfg['source_scope']['path']),
                    '--scope-sha256',cfg['source_scope']['sha256'],
                    '--owner-scope',str(root/cfg['owner_scope']['path']),
                    '--owner-scope-sha256',cfg['owner_scope']['sha256'],
                    '--entry',str(entry),'--','--root',str(root),
                    '--request-path',cfg['request']['path'],'--request-sha256',cfg['request']['sha256']]
                os.execve(str(python),argv,{'PATH':'/usr/bin:/bin','PYTHONNOUSERSITE':'1',
                                          'PYTHONDONTWRITEBYTECODE':'1'})
                raise RuntimeError('deterministic_ready:exec_returned')
        time.sleep(min(.1,max(0,deadline-time.monotonic())))
    raise ValueError('deterministic_ready:activation_wait_expired_no_retry')


if __name__=='__main__':
    try:ready_exec()
    except Exception:
        # Original cron persists the failed one-shot outcome. Do not leak
        # arbitrary context or represent a script failure as accepted authority.
        print('{"status":"HELD_READY_EXEC","automatic_retry":false}',file=sys.stderr)
        raise SystemExit(2)
