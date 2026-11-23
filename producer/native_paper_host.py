"""Custody of one selected TEST package in the existing, locked Mini Host."""
from datetime import datetime, timezone
import hashlib
import ast
import json
from pathlib import Path
import re
import subprocess
import time


ROOT = '/qf/runtime'
CODE = '/runtime/code'
PAPERS = '/papers/native_frozen_rounds'
NETWORK = 'bridge'
PYTHON = '/usr/local/bin/python3.14'
PYTHONPATH = CODE+'/core/producer:'+CODE+':/freqtrade:/home/ftuser/.local/lib/python3.14/site-packages'
CAPS = ['CHOWN','DAC_OVERRIDE','FOWNER','SETUID','SETGID']
SHA = r'[0-9a-f]{64}'


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def selection_view(root, config_sha):
    """This fixed reader runs as the original signer's UID, with no key access."""
    import hashlib,json,os,re,stat
    from pathlib import Path
    root = Path(root)
    def read(path,maximum):
        if path != path.resolve():
            raise ValueError('paper_selection_path')
        with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= maximum or st.st_nlink != 1:
                raise ValueError('paper_selection_original')
            data = stream.read(maximum+1)
        if len(data) != st.st_size:
            raise ValueError('paper_selection_original_changed')
        return data
    digest = lambda b:hashlib.sha256(b).hexdigest()
    config = read(root/'config/forward_prepare.json',32768)
    if digest(config) != config_sha:
        raise ValueError('paper_forward_config_pin')
    selected = json.loads(config).get('paper_shadow')
    if not isinstance(selected,dict) or set(selected) != {'selection_id'} or not re.fullmatch('[0-9a-f]{64}',selected['selection_id']):
        raise ValueError('paper_fixed_selection_required')
    selector = selected['selection_id']
    try:
        item = json.loads(read(root/'state/native_paper_selections'/(selector+'.json'),4096))
        if (set(item) != {'selection_id','package_id','checkpoint_id','prepared_sha256','origin_trial_record_id'}
                or item['selection_id'] != selector):
            raise ValueError('paper_selection_changed')
        name, origin, checkpoint = item['package_id'],item['origin_trial_record_id'],item['checkpoint_id']
        if (not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,179}',name)
                or not all(re.fullmatch('[a-f0-9]{64}',value) for value in (origin,checkpoint,item['prepared_sha256']))):
            raise ValueError('paper_selection_identity')
        request = json.loads(read(root/'freeze/forward_signing'/(name+'.json'),40000))
        if set(request) != {'unsigned_manifest','shadow_arm'}:
            raise ValueError('paper_unsigned_request')
        unsigned = request['unsigned_manifest']
        if (set(unsigned) != {'schema_version','producer_id','package_version','strategy_class','test','generated_at','expires_at','files'}
                or unsigned['test'] is not True or name != unsigned['producer_id']+'-forward-'+checkpoint[:32]):
            raise ValueError('paper_unsigned_identity')
        if digest(read(root/'freeze/forward'/(origin+'-'+checkpoint)/'PREPARED.json',524288)) != item['prepared_sha256']:
            raise ValueError('paper_prepared_changed')
        raw = json.dumps(unsigned,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        return dict(item,package_sha256=digest(raw),expires_at=unsigned['expires_at'])
    except FileNotFoundError:
        return None


def terminal_view(parent, package, prepared, expiry):
    import json,os,re,stat
    from datetime import datetime
    from pathlib import Path
    if not all(re.fullmatch('[a-f0-9]{64}',p) for p in (package,prepared)):
        raise ValueError('paper_terminal_identity')
    parent = Path(parent)
    base = parent/package/package/'control'
    try:
        if base.resolve() != base or not os.statvfs(parent).f_flag & os.ST_RDONLY:
            raise ValueError('paper_terminal_readonly')
        for folder in (parent, parent/package, base.parent, base):
            info = folder.stat()
            if info.st_uid != 0 or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022:
                raise ValueError('paper_terminal_ancestor')
        with os.fdopen(os.open(base/'expiry_flat.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1
                    or info.st_mode & 0o222 or not 0 < info.st_size <= 4096):
                raise ValueError('paper_terminal_original')
            raw = stream.read(4097)
        if len(raw) != info.st_size:
            raise ValueError('paper_terminal_original_changed')
        proof = json.loads(raw)
        if (set(proof) != {'schema_version','state','run_id','package_sha256','prepared_sha256',
                          'observed_at','snapshot_sha256'}
                or type(proof['schema_version']) is not int
                or (proof['schema_version'],proof['state'],proof['run_id'],proof['package_sha256'],proof['prepared_sha256'])
                   != (1,'EXPIRED_FLAT','paper-'+package[:32],package,prepared)
                or not re.fullmatch('[a-f0-9]{64}',proof['snapshot_sha256'])
                or datetime.fromisoformat(proof['observed_at'].replace('Z','+00:00'))
                   < datetime.fromisoformat(expiry.replace('Z','+00:00'))):
            raise ValueError('paper_terminal_proof_changed')
        return proof
    except FileNotFoundError:
        return None


def prepare_output(package,code_sha,policy_sha):
    """Single offline Root helper. The only writable volume is the existing paper base."""
    import hashlib,json,os,re,stat
    from pathlib import Path
    if not re.fullmatch('[0-9a-f]{64}',package):
        raise ValueError('paper_output_key')
    code,policy,base = map(Path,('/runtime/code','/input/policy.json','/output'))
    if not all(os.statvfs(p).f_flag & os.ST_RDONLY for p in (code,policy)):
        raise ValueError('paper_static_inputs_not_readonly')
    rows = []
    for path in sorted(code.rglob('*'),key=lambda p:p.relative_to(code).as_posix()):
        st = path.lstat()
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 2_000_000 or len(rows)>=256:
            raise ValueError('paper_code_file')
        raw = path.read_bytes()
        rows.append(dict(path=path.relative_to(code).as_posix(),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
    digest = hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    st = policy.lstat()
    if (digest != code_sha or not rows or not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=12000
            or hashlib.sha256(policy.read_bytes()).hexdigest()!=policy_sha):
        raise ValueError('paper_frozen_code_or_policy')
    def directory(path):
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise ValueError('paper_output_owner')
    directory(base)
    fd = os.open(base,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        try:
            os.mkdir(package,0o700,dir_fd=fd)
        except FileExistsError:
            pass
        directory(base/package)
        os.fsync(fd)
    finally:
        os.close(fd)
    return 'PAPER_INPUTS_AND_DIRECTORY_VERIFIED'


def program(raw, name):
    # Send only compiled, Host-pinned source; a later file replacement must not
    # change which code is executed inside the existing signer container.
    text = raw.decode()
    tree = ast.parse(text)
    node, = (n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
    return 'import sys,json\n'+ast.get_source_segment(text,node)+'\nprint(json.dumps('+name+'(*sys.argv[1:])))'


def volume(name,target,sub='',ro=True):
    need(isinstance(name,str) and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}',name),'paper_named_volume')
    value = dict(Type='volume',Source=name,Target=target)
    if sub:
        value['VolumeOptions'] = {'Subpath':sub}
    if ro:
        value['ReadOnly'] = True
    return value


def mount_args(rows):
    args = []
    for row in rows:
        spec = 'type=volume,src='+row['Source']+',dst='+row['Target']
        if 'VolumeOptions' in row:
            spec += ',volume-subpath='+row['VolumeOptions']['Subpath']
        if row.get('ReadOnly'):
            spec += ',readonly'
        args += ['--mount',spec+',volume-nocopy']
    return args


class Monitor:
    def __init__(self, *, config,forward_sha,parent,image,call,inspect,state,persist,module_bytes):
        self.spec,self.forward,self.parent,self.image = config,forward_sha,parent,image
        self.call,self.inspect,self.state,self.persist = call,inspect,state,persist
        self.config_sha = hashlib.sha256(json.dumps([forward_sha,config],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.next_read = 0
        self.reader = program(module_bytes,'selection_view')
        self.terminal = program(module_bytes,'terminal_view')
        self.preparer = program(module_bytes,'prepare_output')
        self.image_config = None
        need(set(config)=={'code_volume','policy_volume','code_sha256','policy_sha256','source_commit'}
             and all(re.fullmatch(SHA,v) for v in (forward_sha,config['code_sha256'],config['policy_sha256']))
             and re.fullmatch('[0-9a-f]{40}',config['source_commit']),'paper_fixed_descriptor')
        mounts = {r['Target']:r for r in parent['HostConfig']['Mounts']}
        self.data = mounts[ROOT+'/state']['Source']
        for area in ('state','freeze'):
            row = mounts[ROOT+'/'+area]
            need(row['Type']=='volume' and row['Source']==self.data
                 and row['VolumeOptions']['Subpath']=='runtime/'+area,'paper_parent_data_scope')
        row = mounts['/papers']
        need(row['Type']=='volume' and row.get('ReadOnly') is True and not row.get('VolumeOptions',{}).get('Subpath'),
             'paper_parent_signer_mount')
        self.papers = row['Source']
        need(config['code_volume'] not in {self.data,self.papers,mounts[ROOT]['Source']}
             and config['policy_volume'] not in {self.data,self.papers},'paper_separate_code_policy')
        self.static = [volume(config['code_volume'],CODE),volume(config['policy_volume'],'/input/policy.json','policy.json')]

    def save(self,**changes):
        previous = self.state.get('native_paper',{})
        now = dict(previous,**changes)
        if now != previous:
            self.persist(dict(self.state,native_paper=now))
            self.state['native_paper']=now
        return now

    def tick(self):
        if time.monotonic() < self.next_read:
            return
        self.next_read = time.monotonic()+15
        try:
            self.observe()
        except (ValueError,OSError,KeyError,TypeError,IndexError,AttributeError,OverflowError,subprocess.TimeoutExpired) as exc:
            try:
                self.save(observation='UNKNOWN_INSPECT_ORIGINAL',reason=str(exc)[:160] if isinstance(exc,ValueError) else type(exc).__name__)
            except OSError:
                # No durable intent means no creation/start; the original Host stays attached.
                return

    def checked(self,args,timeout=20):
        result = self.call(args,timeout=timeout)
        need(result.returncode==0,'paper_'+args[0]+'_unconfirmed')
        return result.stdout

    def observe(self):
        local = self.state.get('native_paper',{})
        if local.get('phase') == 'FINISHED' and local.get('forward_sha')==self.forward:
            return
        view = json.loads(self.checked(['exec','--user','1000:1000',self.parent['Id'],PYTHON,'-I','-B','-c',
            self.reader,ROOT,self.forward]))
        if view is None:
            reason = 'HOLD_ORIGINAL_PAPER_INPUT_MISSING' if local.get('view') else 'WAIT_SELECTED_UNSIGNED_ORIGINAL'
            self.save(observation=reason)
            return
        if local.get('phase')=='FINISHED' and local.get('view')!=view:
            local = {}
            self.persist(dict(self.state,native_paper=local))
            self.state['native_paper'] = local
        need(not local.get('view') or local.get('config_sha')==self.config_sha,'paper_custody_policy_changed')
        package = view['package_sha256']
        need(re.fullmatch(SHA,package) and (not local.get('view') or local['view']==view),'paper_original_view_changed')
        expiry = datetime.fromisoformat(view['expires_at'].replace('Z','+00:00'))
        need(expiry.tzinfo is not None,'paper_expiry')
        name = 'qf-mini-nr-paper-'+package
        d = self.spec
        directory = 'runtime/freeze/forward/'+view['origin_trial_record_id']+'-'+view['checkpoint_id']
        rows = self.static+[volume(self.data,'/input/request.json','runtime/freeze/forward_signing/'+view['package_id']+'.json'),
            volume(self.data,'/input/prepared',directory),volume(self.data,'/tariff','runtime/state/paper_execution_commission'),
            volume(self.papers,PAPERS+'/'+package,'native_frozen_rounds/'+package,False)]
        cmd = ['-B','-m','producer.nr_paper_custody','--request','/input/request.json','--prepared','/input/prepared/PREPARED.json',
               '--paper-policy','/input/policy.json','--prepared-sha256',view['prepared_sha256'],
               '--paper-policy-sha256',d['policy_sha256'],'--source-commit',d['source_commit']]
        labels = {'com.quant-fabric.paper.manifest':package,'com.quant-fabric.paper.selection':view['selection_id'],
                  'com.quant-fabric.paper.code':d['code_sha256']}
        ids = self.checked(['ps','-a','--no-trunc','--filter','name=^/'+name+'$','--format','{{.ID}}']).decode().splitlines()
        need(len(ids)<=1 and all(re.fullmatch(SHA,cid) for cid in ids),'paper_named_container_unknown')
        cid = local.get('container_id')
        need(cid is None or ids==[cid],'paper_original_container_missing')
        if not ids:
            if expiry<=datetime.now(timezone.utc):
                self.save(observation='EXPIRED_NO_NEW_BOOK')
                return
            self.save(view=view,config_sha=self.config_sha,phase='CREATE_INTENT')
            self.prepare_directory(package)
            args = ['create','--pull','never','--name',name,'--platform','linux/arm64','--network',NETWORK,
                '--read-only','--user','0:0','--cap-drop','ALL','--security-opt','no-new-privileges',
                '--memory','1g','--memory-swap','1g','--cpus','1','--pids-limit','128','--restart','no','--workdir',CODE,
                '--tmpfs','/tmp:rw,nosuid,nodev,size=128m','--entrypoint',PYTHON,'--env','PYTHONPATH='+PYTHONPATH]
            for cap in CAPS:
                args += ['--cap-add',cap]
            for k,v in labels.items():
                args += ['--label',k+'='+v]
            cid=self.checked(args+mount_args(rows)+[self.image]+cmd).decode().strip()
            need(re.fullmatch(SHA,cid),'paper_create_id')
        else:
            need(local.get('view')==view,'paper_exact_name_without_host_intent')
            cid=ids[0]
        obj=self.inspect(cid)
        self.verify(obj,cid,name,rows,cmd,labels)
        status=obj['State']
        phase=local.get('phase')
        if status['Status']=='running' and status['Running']:
            self.save(view=view,container_id=cid,phase='RUNNING',observation='EXACT_CUSTODY_RUNNING',reason=None)
            return
        need(not any(status.get(k) for k in ('Paused','Restarting','Dead','Running')),'paper_container_transition')
        need(status['Status'] in ('created','exited'),'paper_container_not_restartable')
        started = status.get('StartedAt')
        expired = datetime.now(timezone.utc)>=expiry
        daemon_error = status.get('Error') or ''
        error_sha = hashlib.sha256(daemon_error.encode()).hexdigest()
        if phase in ('START_INTENT','HOLD_UNKNOWN_START') and local.get('prior_started_at')==started:
            if daemon_error and (local.get('start_command_failed') or error_sha!=local.get('prior_daemon_error_sha256')):
                self.save(phase='START_REJECTED',observation='ORIGINAL_DAEMON_START_REFUSED',reason=None)
            else:
                self.save(phase='HOLD_UNKNOWN_START' if expired else phase,
                          observation='WAIT_ORIGINAL_START_OUTCOME',reason=None)
            return
        if status['Status']=='created' and expired:
            self.save(view=view,container_id=cid,phase='FINISHED',forward_sha=self.forward,
                      observation='EXPIRED_BEFORE_FIRST_START',reason=None)
            return
        if status['Status']=='exited' and status['ExitCode']==0 and expired:
            terminal = json.loads(self.checked(['exec','--user','1000:1000',self.parent['Id'],PYTHON,'-I','-B','-c',
                self.terminal,PAPERS,package,view['prepared_sha256'],view['expires_at']]))
            if terminal is not None:
                self.save(phase='FINISHED',forward_sha=self.forward,observation='ORIGINAL_EXPIRED_FLAT_PROOF',
                          terminal=terminal,reason=None)
                return
            if local.get('expiry_recovery'):
                self.save(phase='EXITED_ZERO_REVIEW',observation='EXIT_ZERO_REQUIRES_BOOK_READBACK',reason=None)
                return
        # The pinned custody program exits 0 before expiry only for an orderly
        # stop. An observed running instance stopped this way is not a failure.
        tries=0 if phase=='RUNNING' and status['ExitCode']==0 and not expired else local.get('start_attempts',0)
        need(tries<4,'paper_same_container_restart_budget')
        if ids:
            self.prepare_directory(package)
        self.save(view=view,container_id=cid,phase='START_INTENT',prior_started_at=started,
                  prior_daemon_error_sha256=error_sha,start_command_failed=False,start_attempts=tries+1,
                  expiry_recovery=expired,observation='START_SAME_CONTAINER',reason=None)
        # Preparing and fsyncing an intent can cross the deadline.
        if status['Status']=='created' and datetime.now(timezone.utc)>=expiry:
            self.save(phase='FINISHED',forward_sha=self.forward,observation='EXPIRED_BEFORE_FIRST_START')
            return
        result = self.call(['start',cid],timeout=20)
        if result.returncode:
            # Read the same Docker identity before allowing a bounded retry.
            self.save(start_command_failed=True,observation='START_RETURNED_ERROR_AWAIT_INSPECT')

    def prepare_directory(self,package):
        mounts=self.static+[volume(self.papers,'/output','native_frozen_rounds',False)]
        result=self.call(['run','--rm','--pull','never','--platform','linux/arm64','--network','none',
            '--read-only','--user','0:0','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--memory','64m','--cpus','0.25','--pids-limit','16','--cap-add','DAC_OVERRIDE','--entrypoint',PYTHON,
            *mount_args(mounts),self.image,'-I','-B','-c',self.preparer,package,
            self.spec['code_sha256'],self.spec['policy_sha256']],timeout=20)
        if result.returncode:
            error=result.stderr
            if b'native_frozen_rounds:' in error and b'no such file or directory' in error:
                raise ValueError('paper_base_subpath_missing')
            for reason in ('paper_static_inputs_not_readonly','paper_frozen_code_or_policy','paper_code_file','paper_output_owner'):
                if ('ValueError: '+reason).encode() in error:
                    raise ValueError(reason)
            raise ValueError('paper_directory_preparation_unknown')
        need(json.loads(result.stdout)=='PAPER_INPUTS_AND_DIRECTORY_VERIFIED','paper_directory_unconfirmed')

    def verify(self,obj,cid,name,rows,cmd,labels):
        cfg,host=obj['Config'],obj['HostConfig']
        need(obj['Id']==cid and obj['Name']=='/'+name and obj['Image']==self.image
             and cfg['Image']==self.image and cfg['User']=='0:0' and cfg['Entrypoint']==[PYTHON] and cfg['Cmd']==cmd
             and cfg['WorkingDir']==CODE and not any(cfg.get(k) for k in ('OpenStdin','StdinOnce','AttachStdin','Tty','Volumes','ExposedPorts','Healthcheck','OnBuild','Shell','StopSignal','MacAddress','Domainname')),
             'paper_child_identity')
        if self.image_config is None:
            self.image_config=json.loads(self.checked(['image','inspect',self.image,'--format','{{json .Config}}']))
        defaults=self.image_config
        def env(values):
            pairs=[v.split('=',1) for v in values]
            need(len(dict(pairs))==len(pairs),'paper_duplicate_environment')
            return dict(pairs)
        need(env(cfg['Env'])==dict(env(defaults['Env']),PYTHONPATH=PYTHONPATH)
             and cfg['Labels']==dict(defaults.get('Labels') or {},**labels),'paper_child_configuration')
        need(host['NetworkMode']==NETWORK and host['ReadonlyRootfs'] is True and host['Privileged'] is False
             and host['CapDrop']==['ALL'] and sorted(host['CapAdd'])==sorted('CAP_'+cap for cap in CAPS)
             and host['SecurityOpt']==['no-new-privileges'] and host['Memory']==host['MemorySwap']==1024**3
             and host['NanoCpus']==10**9 and host['PidsLimit']==128 and not host['AutoRemove']
             and host['RestartPolicy']=={'Name':'no','MaximumRetryCount':0}
             and host['IpcMode']=='private' and host['Runtime']=='runc' and not any(host.get(k) for k in ('Binds','VolumesFrom','Devices',
                 'DeviceRequests','PortBindings','PidMode','UTSMode','UsernsMode','Links','ExtraHosts','Dns','DnsOptions','DnsSearch',
                 'GroupAdd','Sysctls','DeviceCgroupRules','PublishAllPorts','Init','CgroupParent')),
             'paper_child_limits')
        wanted = [{**row,'VolumeOptions':dict(row.get('VolumeOptions',{}),NoCopy=True)} for row in rows]
        need(host['Mounts']==wanted and set(host['Tmpfs'])=={'/tmp'} and
             host['Tmpfs']['/tmp']=='rw,nosuid,nodev,size=128m','paper_child_mount_options')
        need(sorted((r['Destination'],r['Type'],r.get('Name'),r['RW']) for r in obj['Mounts'])==
             sorted((r['Target'],'volume',r['Source'],not r.get('ReadOnly')) for r in rows),'paper_child_actual_mounts')
