"""Custody of the selected TEST packages in the existing, locked Mini Host."""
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
PAPER_TRIALS = '/paper-trials/native_frozen_rounds'
PAPER_FT11_IMAGE = 'sha256:0aca0d03bcddab1a767b3e1afb859f8ea27be6b588bdad614997b6dbc99b0f4a'
NETWORK = 'bridge'
PYTHON = '/usr/local/bin/python3.14'
PYTHONPATH = CODE+'/core/producer:'+CODE+':/freqtrade:/home/ftuser/.local/lib/python3.14/site-packages'
CAPS = ['CHOWN','DAC_OVERRIDE','FOWNER','SETUID','SETGID']
SHA = r'[0-9a-f]{64}'


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def expiry_at(view):
    value = datetime.fromisoformat(view['expires_at'].replace('Z','+00:00'))
    need(value.tzinfo is not None, 'paper_expiry')
    return value


def selection_view(root, config_sha, active_checkpoint=None, lane=None):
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
    config = json.loads(config)
    engine = config.get('paper_engine','2026.10')
    if engine not in ('2026.10','2026.11'):
        raise ValueError('paper_selection_engine')
    if lane not in (None, 'development') or lane == 'development' and active_checkpoint != '':
        raise ValueError('paper_selection_lane')
    development = 'development_paper_shadow' in config
    standalone = development and set(config) == {'development_paper_shadow','development_sample_sha256','paper_engine'}
    pin = config.get('development_sample_sha256')
    if development and (config['development_paper_shadow'] is not True or engine != '2026.11'
            or type(pin) is not str or not re.fullmatch('[a-f0-9]{64}',pin)
            or not (standalone or 'generated_return_selection' in config)):
        raise ValueError('paper_development_selection')
    if lane == 'development' and (not development or standalone):
        return {'development_disabled':True}
    if standalone or lane == 'development':
        if standalone and active_checkpoint is not None:
            raise ValueError('paper_development_selection')
        name = 'research-01-dev-'+pin
        try:
            request = json.loads(read(root/'freeze/forward_signing'/(name+'.json'),40000))
        except FileNotFoundError:
            return None
        prepared = read(root/'freeze/development'/(pin+'.json'),50000)
        original = json.loads(prepared)
        unsigned = request['unsigned_manifest']
        if (digest(prepared) != pin or original['schema'] != 'qf.native.development-package.v1'
                or set(request) != {'unsigned_manifest','shadow_arm'}
                or set(unsigned) != {'schema_version','producer_id','package_version','strategy_class',
                                     'test','generated_at','expires_at','files'}
                or unsigned['test'] is not True or unsigned['schema_version'] != 1
                or unsigned['producer_id'] != 'research-01' or unsigned['package_version'] != 'development-'+pin
                or unsigned['strategy_class'] != original['strategy_class']
                or {k:v['sha256'] for k,v in unsigned['files'].items()} != original['files']):
            raise ValueError('paper_development_unsigned_identity')
        raw = json.dumps(unsigned,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        return dict(selection_id=pin, package_id=name, checkpoint_id=pin, prepared_sha256=pin,
                    origin_trial_record_id=original['freeze_sha256'], package_sha256=digest(raw),
                    expires_at=unsigned['expires_at'], paper_engine=engine, development=True)
    generated = config.get('generated_return_selection')
    selected = config.get('paper_shadow')
    if generated is not None:
        if (engine != '2026.11' or selected is not None or 'paper_shadow_rollover' in config
                or not isinstance(generated,dict) or generated.get('family') != 'GENERATED_PAST_RETURN_1H'):
            raise ValueError('paper_return_selection')
        selected = {'selection_id':generated.get('prereg_sha256')}
    if (not isinstance(selected,dict) or set(selected) != {'selection_id'}
            or not isinstance(selected['selection_id'],str) or not re.fullmatch('[0-9a-f]{64}',selected['selection_id'])):
        raise ValueError('paper_fixed_selection_required')
    selector = selected['selection_id']
    rollover = config.get('paper_shadow_rollover',False)
    if type(rollover) is not bool or (active_checkpoint is not None
            and (not (rollover or generated is not None) or not re.fullmatch('[0-9a-f]{64}',active_checkpoint))):
        raise ValueError('paper_rollover_binding')
    def risk_request():
        risk = config.get('eligibility_inputs', {})
        if not generated or risk.get('paper_log_source') != 'ROOT_ORIGINAL_CONTAINER_V1':
            return None
        try:
            state = json.loads(read(root/'state/continuation.json',524288))
        except FileNotFoundError:
            return None
        report = state.get('native_transport',{}).get('forward_prepare',{})
        if report.get('missing') != ['return_prepare_current_paper_observation_missing']:
            return None
        first = risk['paper_bound_originals']['start']
        path = Path('/registered-return')/(first['sha256']+'.json')
        if first != {'path':str(path),'sha256':first['sha256']} or not re.fullmatch('[a-f0-9]{64}',first['sha256']):
            raise ValueError('paper_risk_start_ref')
        raw = read(path,50000)
        start = json.loads(raw)
        if (digest(raw) != first['sha256'] or not re.fullmatch('[a-f0-9]{64}',start['container'])
                or start['returncode'] != 0 or start['config'] != generated['paper_root']+'/config.json'):
            raise ValueError('paper_risk_start_binding')
        return {'risk_log_request':selector,'container':start['container'],'config':start['config']}

    try:
        directory = root/'state/native_paper_selections'
        item = json.loads(read(directory/(selector+'.json'),4096))
        if active_checkpoint is not None and item.get('checkpoint_id') != active_checkpoint:
            item = json.loads(read(directory/(selector+'.'+active_checkpoint+'.json'),4096))
        if (set(item) != {'selection_id','package_id','checkpoint_id','prepared_sha256','origin_trial_record_id'}
                or item['selection_id'] != selector
                or active_checkpoint is not None and item['checkpoint_id'] != active_checkpoint):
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
        leaf = ('return-'+checkpoint) if generated is not None else (origin+'-'+checkpoint)
        directory = root/'freeze/forward'/leaf
        prepared = read(directory/'PREPARED.json',524288)
        if digest(prepared) != item['prepared_sha256']:
            raise ValueError('paper_prepared_changed')
        extras = {}
        if generated is not None:
            kw = json.loads(prepared)['publish_kwargs']
            meta = kw['outbox_metadata']
            dep_ref = meta['deployment_ref']
            dep = read(directory/'deployment.json',524288)
            if (unsigned['strategy_class'] != 'QFFrozenReturnCostProbe'
                    or kw['package_id'] != name or (meta['origin_trial_record_id'],meta['checkpoint_id']) != (origin,checkpoint)
                    or dep_ref['path'] != 'freeze/forward/'+leaf+'/deployment.json' or digest(dep) != dep_ref['sha256']):
                raise ValueError('paper_return_deployment')
            deployment = json.loads(dep)
            replay = deployment['generated_return_replay_ref']
            expected = 'freeze/forward/generated_return_inputs/'+replay['sha256']+'.json'
            if (deployment['freqtrade_version'] != engine or deployment['prereg_ref']['sha256'] != selector
                    or not re.fullmatch('[0-9a-f]{64}',replay['sha256']) or replay['path'] != expected):
                raise ValueError('paper_return_replay')
            body = read(root/expected,1000000)
            if digest(body) != replay['sha256'] or len(body) != replay['bytes']:
                raise ValueError('paper_return_replay')
            extras['generated_return_replay_sha256'] = replay['sha256']
            predecessor = deployment.get('registered_predecessor')
            if isinstance(predecessor, dict) and predecessor.get('handoff') == 'ACTIVE_CONFIRMED_V1':
                if (set(predecessor) != {'handoff','checkpoint_id','prepared_sha256','manifest_sha256',
                                         'receipt_sha256','expires_at','not_before'}
                        or not all(isinstance(predecessor[k], str) and re.fullmatch('[a-f0-9]{64}', predecessor[k])
                                   for k in ('checkpoint_id','prepared_sha256','manifest_sha256','receipt_sha256'))):
                    raise ValueError('paper_active_predecessor_identity')
                extras['active_handoff_predecessor'] = predecessor
        raw = json.dumps(unsigned,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        view = dict(item,package_sha256=digest(raw),expires_at=unsigned['expires_at'],**extras,
                    **({'rollover':True} if rollover else {}),
                    **({'paper_engine':engine} if engine != '2026.10' else {}))
        if generated:
            sample = risk_request()
            if sample is not None:
                return dict(sample, selected=view)
        return view
    except FileNotFoundError:
        # A freshly selected successor may still need its original risk log before
        # the first unsigned request exists. A malformed selected input fails above.
        return risk_request()


def install_original_log(selector):
    """The isolated Host writer can replace only this fixed registration's public sample."""
    import os,re,stat,sys,tempfile
    from pathlib import Path
    folder = Path('/output')
    info = folder.stat()
    if not re.fullmatch('[a-f0-9]{64}',selector) or not stat.S_ISDIR(info.st_mode) or info.st_uid or info.st_mode & 0o022:
        raise ValueError('paper_risk_output_owner')
    raw = sys.stdin.buffer.read(1_000_001)
    if not 0 < len(raw) <= 1_000_000:
        raise ValueError('paper_risk_output_size')
    fd,name=tempfile.mkstemp(dir=folder)
    path=Path(name)
    try:
        with os.fdopen(fd,'wb') as output:
            output.write(raw)
            output.flush()
            os.fchmod(output.fileno(),0o444)
            os.fsync(output.fileno())
        os.replace(path,folder/('return-log-'+selector+'.gz'))
        fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:path.unlink(missing_ok=True)
    return 'PAPER_ORIGINAL_LOG_REPLACED'


def terminal_view(parent, package, prepared, expiry, version='2026.10'):
    import json,os,re,stat
    from datetime import datetime
    from hashlib import sha256
    from pathlib import Path
    if not all(re.fullmatch('[a-f0-9]{64}',p) for p in (package,prepared)) or version not in ('2026.10','2026.11'):
        raise ValueError('paper_terminal_identity')
    run = 'paper-'+package[:32]
    if version == '2026.11':
        scope = json.dumps(['MINI_UNSIGNED_PAPER_TEST_V1',version,package],separators=(',',':')).encode()
        run = 'paper-'+sha256(scope).hexdigest()[:32]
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
                   != (1,'EXPIRED_FLAT',run,package,prepared)
                or not re.fullmatch('[a-f0-9]{64}',proof['snapshot_sha256'])
                or datetime.fromisoformat(proof['observed_at'].replace('Z','+00:00'))
                   < datetime.fromisoformat(expiry.replace('Z','+00:00'))):
            raise ValueError('paper_terminal_proof_changed')
        return proof
    except FileNotFoundError:
        return None


def expired_unresolved_view(parent, package, prepared, expiry, version='2026.10'):
    """Read the original keyless paper process for custody retirement only."""
    from contextlib import closing
    from datetime import datetime, timezone
    from hashlib import sha256
    from pathlib import Path
    from types import SimpleNamespace
    import json
    import re
    import sqlite3
    import sys

    # The Host has verified this running container's exact pinned code mount.
    sys.path[:0] = ['/runtime/code', '/runtime/code/core/producer']
    from executor.account_native_client import encoded, h, paper_run_id, read_fixed, read_fixed_bytes
    from executor.freqtrade_supervisor import collect_native
    from producer.nr_paper_custody import _registry_readonly
    from producer.nr_paper_runtime import _loaded_worker, _selected_worker
    from producer.nr_paper_process import _time

    if (not all(re.fullmatch('[a-f0-9]{64}', value) for value in (package, prepared))
            or version not in ('2026.10','2026.11')):
        raise ValueError('paper_retirement_identity')
    root = Path(parent)/package
    base = root/package
    run = paper_run_id(package,version)
    binding = read_fixed(base/'input/binding.json', 0, limit=32000)
    staged = read_fixed(base/'input/staged.json', 0)
    scope = binding['account_gate_scope']
    if ((binding['run_id'], binding['package_sha256'], binding['mode']) != (run,package,'DRYRUN')
            or binding.get('freqtrade_version_required','2026.10') != version
            or scope['environment'] != 'TEST' or scope['live_enabled'] is not False
            or (staged['run_id'],staged['package_sha256'],staged['prepared_sha256']) != (run,package,prepared)
            or _time(binding['expires_at']) != _time(expiry) or _time(staged['expires_at']) != _time(expiry)
            or h(staged) != binding['paper_stage_sha256']):
        raise ValueError('paper_retirement_binding')
    key = encoded([scope[field] for field in ('environment','exchange','account_id')])
    gate = base/'control/entry_gate.json'
    original = read_fixed_bytes(gate, 0, limit=50000)
    report = json.loads(original)
    account = report['account_gate']
    observed, until = _time(report['observed_at']), _time(report['valid_until'])
    if ((report['package_sha256'],report['run_id']) != (package,run)
            or report['new_entries_allowed'] is not False or report['reconciliation'] != 'PASS'
            or account['live_enabled'] is not False or account['scope'] != key or account['scope_run_ids'] != [run]
            or not _time(expiry) <= observed <= datetime.now(timezone.utc) < until
            or not 0 < (until-observed).total_seconds() <= 15):
        return None

    consumer = SimpleNamespace(directory=root, db=root/'consumer.sqlite3')
    loaded = _loaded_worker(consumer,binding,report['paper_process']['pid'])
    if (report['paper_process'] != {'pid':loaded['pid'],'start_ticks':loaded['process_start_ticks']}
            or read_fixed(base/'control/worker_selected.json',0) != _selected_worker(binding,loaded)):
        return None
    snapshot = collect_native(base/'state',binding)
    if snapshot['snapshot_sha256'] != report['snapshot_sha256'] or snapshot['trades'] or snapshot['orders']:
        return None

    with closing(_registry_readonly(consumer)) as ledger:
        ledger.execute('BEGIN')
        row = ledger.execute('SELECT body FROM account_gate_scope WHERE scope=?',(key,)).fetchone()
        if row is None:
            return None
        observation = json.loads(row[0])['observation']
        if (observation['reconciled'] is not True or observation['unknown_orders'] != 0
                or any(observation[field] != account[field] for field in ('observed_at','source_sha256'))):
            return None
        unresolved = ledger.execute("""SELECT intent_id,body,state,reason,receipt FROM account_gate_intents
            WHERE scope=? AND state NOT IN ('NO_CREATE','REJECTED','EXPIRED') LIMIT 5001""",(key,)).fetchall()
        # A settled row may still owe the original exporter an evidenced close.
        if not 0 < len(unresolved) <= 5000:
            return None
        attempts = base/'state/entry_attempts.sqlite3'
        if attempts.resolve() != attempts or not attempts.is_file() or attempts.stat().st_nlink != 1:
            return None
        with closing(sqlite3.connect(attempts.as_uri()+'?mode=ro',uri=True,timeout=1)) as worker:
            worker.execute('PRAGMA query_only=ON')
            worker.execute('BEGIN')
            for intent,body,state,reason,receipt in unresolved:
                if (state,reason) != ('UNKNOWN','UNKNOWN_ORDER_RESERVATION_HELD'):
                    return None
                request = json.loads(body)
                retained = json.loads(receipt)
                if ((request['intent_id'],request['scope'],request['run_id'],request['package_sha256'])
                    != (intent,key,run,package) or retained['intent_id'] != intent
                    or retained['source'] != 'ORIGINAL_ENTRY_EXPOSURE' or not retained['order_id']):
                    return None
                worker_row = worker.execute('SELECT phase,order_id FROM account_native_requests WHERE client_id=?',
                                            (request['client_order_id'],)).fetchone()
                terminal = worker.execute('SELECT 1 FROM account_native_cancel_terminal WHERE client_id=?',
                                          (request['client_order_id'],)).fetchone()
                if worker_row != ('ORDER_RETURNED', retained['order_id']) or terminal is not None:
                    return None
    if read_fixed_bytes(gate,0,limit=50000) != original or datetime.now(timezone.utc) >= until:
        return None
    return dict(state='EXPIRED_EMPTY_ORIGINAL_UNKNOWN',run_id=run,package_sha256=package,
                prepared_sha256=prepared,observed_at=report['observed_at'],valid_until=report['valid_until'],
                snapshot_sha256=snapshot['snapshot_sha256'],gate_sha256=sha256(original).hexdigest(),
                unresolved_count=len(unresolved),unresolved_sha256=h(sorted(unresolved)))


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
    def __init__(self, *, config,forward_sha,parent,image,call,inspect,state,persist,module_bytes,
                 development_spec=None):
        self.spec,self.forward,self.parent,self.image = config,forward_sha,parent,image
        self.call,self.inspect,self.state,self.persist = call,inspect,state,persist
        self.config_sha = hashlib.sha256(json.dumps([forward_sha,config],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.next_read = 0
        self.reader = program(module_bytes,'selection_view')
        self.log_writer = program(module_bytes,'install_original_log')
        self.next_log_read = 0
        self.development_enabled = True
        self.terminal = program(module_bytes,'terminal_view')
        self.retirement_reader = program(module_bytes,'expired_unresolved_view')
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
        trials = mounts.get('/paper-trials')
        self.paper_trials = None
        if trials is not None:
            need(trials['Type']=='volume' and trials.get('ReadOnly') is True
                 and not trials.get('VolumeOptions',{}).get('Subpath')
                 and trials['Source'] not in {self.data,self.papers,mounts[ROOT]['Source']},
                 'paper_parent_experiment_mount')
            self.paper_trials = trials['Source']
        need(config['code_volume'] not in {self.data,self.papers,self.paper_trials,mounts[ROOT]['Source']}
             and config['policy_volume'] not in {self.data,self.papers,self.paper_trials},'paper_separate_code_policy')
        if development_spec is not None:
            used = {self.data,self.papers,self.paper_trials,mounts[ROOT]['Source'],
                    config['code_volume'],config['policy_volume']}
            need(type(development_spec) is dict and set(development_spec)==set(config)
                 and all(isinstance(development_spec[k],str) for k in development_spec)
                 and all(re.fullmatch(SHA,development_spec[k]) for k in ('code_sha256','policy_sha256'))
                 and re.fullmatch('[0-9a-f]{40}',development_spec['source_commit'])
                 and not {development_spec['code_volume'],development_spec['policy_volume']}.intersection(used)
                 and development_spec['code_volume'] != development_spec['policy_volume'],
                 'paper_separate_development_spec')
            self.static_mounts(development_spec)
        self.development_spec = development_spec
        self.development_config_sha = hashlib.sha256(json.dumps([self.config_sha,development_spec],
            sort_keys=True,separators=(',',':')).encode()).hexdigest()

    def spec_for(self, view):
        if view.get('development') and self.development_spec is not None:
            return self.development_spec
        return self.spec

    def static_mounts(self, spec):
        return [volume(spec['code_volume'],CODE),volume(spec['policy_volume'],'/input/policy.json','policy.json')]

    def paper_storage(self, view):
        version = view.get('paper_engine','2026.10')
        if version == '2026.10':
            return PAPERS, self.papers, []
        need(version == '2026.11' and self.image == PAPER_FT11_IMAGE and self.paper_trials is not None,
             'paper_parent_experiment_mount')
        return PAPER_TRIALS, self.paper_trials, [version]

    def save(self, slot, **changes):
        previous = self.state.get(slot, {})
        now = dict(previous, **changes)
        if now != previous:
            self.persist(dict(self.state, **{slot: now}))
            self.state[slot] = now
        return now

    def tick(self):
        if time.monotonic() < self.next_read:
            return
        self.next_read = time.monotonic()+15
        self.observe()

    def observe_slot(self, slot, predecessor=None):
        try:
            view = None
            if predecessor:
                view = self.selected_view()
                if view is None or view['checkpoint_id'] == predecessor['checkpoint_id']:
                    return
                need(all(view[k] == predecessor[k] for k in ('selection_id','origin_trial_record_id'))
                     and view['package_sha256'] != predecessor['package_sha256'],
                     'paper_following_registration_changed')
                if predecessor.get('generated_return_replay_sha256'):
                    binding = view.get('active_handoff_predecessor')
                    if binding is None:
                        return
                    need(view.get('paper_engine') == predecessor.get('paper_engine') == '2026.11'
                         and view.get('generated_return_replay_sha256') == predecessor['generated_return_replay_sha256']
                         and binding.get('handoff') == 'ACTIVE_CONFIRMED_V1'
                         and binding.get('checkpoint_id') == predecessor['checkpoint_id']
                         and binding.get('prepared_sha256') == predecessor['prepared_sha256']
                         and binding.get('manifest_sha256') == predecessor['package_sha256']
                         and expiry_at(binding) == expiry_at(predecessor),
                         'paper_active_predecessor_changed')
                    if expiry_at(view) <= datetime.now(timezone.utc):
                        return
                else:
                    need(view.get('rollover'), 'paper_following_registration_changed')
                    previous = self.state.get(slot, {}).get('view') or predecessor
                    if expiry_at(view) <= max(expiry_at(predecessor), expiry_at(previous)):
                        return
            self.reconcile(slot, view)
        except (ValueError,OSError,KeyError,TypeError,IndexError,AttributeError,OverflowError,subprocess.TimeoutExpired) as exc:
            try:
                self.save(slot, observation='UNKNOWN_INSPECT_ORIGINAL',
                          reason=str(exc)[:160] if isinstance(exc,ValueError) else type(exc).__name__)
            except OSError:
                # No durable intent means no creation/start; the original Host stays attached.
                return

    def selected_view(self, checkpoint=None, *, development=False):
        active = ['', 'development'] if development else [checkpoint] if checkpoint is not None else []
        view = json.loads(self.checked(['exec','--user','1000:1000',self.parent['Id'],PYTHON,'-I','-B','-c',
                                        self.reader,ROOT,self.forward,*active]))
        if isinstance(view,dict) and 'risk_log_request' in view:
            if time.monotonic() >= self.next_log_read:
                self.next_log_read = time.monotonic()+30
                self.refresh_original_log(view)
            return view.get('selected')
        return view

    def refresh_original_log(self, request):
        import gzip
        selector,cid,config = (request[k] for k in ('risk_log_request','container','config'))
        need(self.image == PAPER_FT11_IMAGE and self.paper_trials and re.fullmatch(SHA,selector)
             and re.fullmatch(SHA,cid) and re.fullmatch(r'/papers/return1h-[a-f0-9]{64}/config\.json',config),
             'paper_risk_fixed_source')
        folder=Path(config).parent
        raw_folder=str(folder)
        argv=[PYTHON,'-B','-m','freqtrade','trade','--dry-run','--config',config]
        cover=lambda target:target==raw_folder or target.startswith(raw_folder+'/') or raw_folder.startswith(target.rstrip('/')+'/')
        need([m['Target'] for m in self.parent['HostConfig']['Mounts'] if cover(m['Target'])]==['/papers'],
             'paper_risk_signer_database_mount')
        wanted={raw_folder:(folder.name,False),raw_folder+'/strategies':(folder.name+'/strategies',True)}
        def identity():
            data = self.inspect(cid)
            mappings={m['Target']:(m.get('VolumeOptions',{}).get('Subpath'),m.get('ReadOnly',False))
                      for m in data['HostConfig']['Mounts'] if cover(m['Target']) and m['Type']=='volume' and m['Source']==self.papers}
            mounted={m['Destination']:(m['Type'],m.get('Name'),m['RW']) for m in data['Mounts'] if cover(m['Destination'])}
            need(mappings==wanted and mounted=={dest:('volume',self.papers,not pair[1]) for dest,pair in wanted.items()},
                 'paper_risk_original_database_mount')
            state = data['State']
            semantics = data['HostConfig']['LogConfig']
            limit = semantics['Config'].get('max-size','')
            count = semantics['Config'].get('max-file','1')
            size = re.fullmatch(r'([1-9][0-9]{0,8})([km]?)',limit)
            need(semantics['Type']=='json-file' and semantics['Config'].get('mode','blocking')=='blocking'
                 and size and re.fullmatch(r'[1-9][0-9]?',count)
                 and int(size[1])*{'':1,'k':1024,'m':1024**2}[size[2]]*int(count) <= 64*1024**2,
                 'paper_risk_unbounded_log')
            need(data['Id']==cid and data['Image']==self.image and state['Running'] is True and data['RestartCount']==0
                 and [data['Path'],*data['Args']]==argv,
                 'paper_risk_original_container')
            return dict(id=cid,image=data['Image'],running=True,restarts=0,created=data['Created'],
                        started=state['StartedAt'],log=semantics)
        before = identity()
        pid=self.checked(['exec','--user','1000:1000',cid,PYTHON,'-I','-B','-c',
                          'import pathlib,sys;sys.stdout.buffer.write(pathlib.Path("/proc/1/cmdline").read_bytes())'],timeout=8)
        need(pid.rstrip(b'\0').decode().split('\0')==argv,'paper_risk_original_process')
        cutoff = datetime.now(timezone.utc).isoformat()
        result=self.call(['logs','--timestamps','--until',cutoff,cid],timeout=12,combined=True)
        raw=result.stdout
        need(result.returncode==0 and 0<len(raw)<=64*1024**2 and identity()==before,'paper_risk_log_read')
        lines=raw.splitlines()
        timestamp=lambda line:line.split(b' ',1)[0].decode('ascii')
        obs=dict(container=before,first=timestamp(lines[0]),last=timestamp(lines[-1]),line_count=len(lines),
                 raw_size=len(raw),sha256=hashlib.sha256(raw).hexdigest(),checked_until=cutoff)
        header=json.dumps(obs,sort_keys=True,separators=(',',':')).encode()
        packet=gzip.compress(header+b'\n'+raw,mtime=0)
        need(len(packet)<=1_000_000,'paper_risk_output_size')
        args=['run','--rm','--pull','never','--platform','linux/arm64','--network','none','--read-only',
              '--user','0:0','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','64m','--pids-limit','16',
              *mount_args([volume(self.paper_trials,'/output','native_frozen_rounds',False)]),
              '--entrypoint',PYTHON,'-i',self.image,'-I','-B','-c',self.log_writer,selector]
        out=self.call(args,input=packet,timeout=12)
        need(out.returncode==0 and json.loads(out.stdout)=='PAPER_ORIGINAL_LOG_REPLACED','paper_risk_sample_not_persisted')

    def observe(self):
        self.observe_primary()
        if self.development_enabled:
            self.observe_slot('native_paper_development')

    def observe_primary(self):
        primary, following = 'native_paper', 'native_paper_following'
        next_run = self.state.get(following, {})
        if next_run.get('view') and self.state.get(primary, {}).get('phase') == 'FINISHED':
            # Preserve the already-created successor and its start intent when
            # the predecessor finishes, including across a Host restart.
            update = dict(self.state, **{primary: next_run})
            del update[following]
            try:
                self.persist(update)
            except OSError:
                return
            self.state[primary] = self.state.pop(following)
            next_run = {}
        self.observe_slot(primary)
        old = self.state.get(primary, {})
        if next_run.get('view') and next_run.get('phase') != 'FINISHED':
            # An existing successor retains custody even if the primary or
            # the current selector temporarily cannot be read.
            self.observe_slot(following)
            return
        original = old.get('view') or {}
        if (old.get('observation') != 'EXACT_CUSTODY_RUNNING'
                or not (original.get('rollover') or original.get('generated_return_replay_sha256'))):
            return
        self.observe_slot(following, predecessor=original)

    def checked(self,args,timeout=20):
        result = self.call(args,timeout=timeout)
        need(result.returncode==0,'paper_'+args[0]+'_unconfirmed')
        return result.stdout

    def expiry_proof(self, view):
        study, _, version = self.paper_storage(view)
        return json.loads(self.checked(['exec','--user','1000:1000',self.parent['Id'],PYTHON,'-I','-B','-c',
            self.terminal,study,view['package_sha256'],view['prepared_sha256'],view['expires_at'],*version]))

    def retire_expired_unresolved(self, slot, view, cid, local, status, expired):
        pending = local.get('phase') == 'RETIRE_UNRESOLVED_INTENT'
        started = status.get('StartedAt')
        if pending:
            need(started == local['retirement_started_at'],'paper_retirement_container_changed')
            if not status['Running']:
                # Only the stopped custody process is retired. Its order and
                # comparison remain UNKNOWN and its paper directory is kept.
                need(status['Status']=='exited' and status['ExitCode']==0,'paper_retirement_exit_unconfirmed')
                terminal = self.expiry_proof(view)
                if terminal is not None:
                    self.save(slot, phase='FINISHED',forward_sha=self.forward,observation='ORIGINAL_EXPIRED_FLAT_PROOF',
                              terminal=terminal,reason=None)
                else:
                    self.save(slot, phase='FINISHED',forward_sha=self.forward,
                              observation='ORIGINAL_EXPIRED_UNRESOLVED_RETAINED',reason=None)
                return True
        if not expired or status['Status']!='running' or not status['Running']:
            return pending
        study, _, version = self.paper_storage(view)
        proof = json.loads(self.checked(['exec','--user','0:0',cid,PYTHON,'-I','-B','-c',
            self.retirement_reader,study,view['package_sha256'],view['prepared_sha256'],view['expires_at'],*version]))
        if proof is None:
            return pending
        need((proof['state'],proof['package_sha256'],proof['prepared_sha256']) ==
             ('EXPIRED_EMPTY_ORIGINAL_UNKNOWN',view['package_sha256'],view['prepared_sha256']),
             'paper_retirement_probe_identity')
        valid_until = datetime.fromisoformat(proof['valid_until'].replace('Z','+00:00'))
        need(started and datetime.now(timezone.utc) < valid_until,'paper_retirement_probe_expired')
        self.save(slot, phase='RETIRE_UNRESOLVED_INTENT',retirement=proof,retirement_started_at=started,
                  observation='STOP_SAME_EXPIRED_UNRESOLVED_PAPER',reason=None)
        # Fsync can cross the proof deadline. Reobserve the same container next tick.
        if datetime.now(timezone.utc) >= valid_until:
            return True
        result = self.call(['stop','--time','45',cid],timeout=55)
        if result.returncode:
            self.save(slot, observation='STOP_RETURNED_ERROR_AWAIT_INSPECT')
        return True

    def reconcile(self, slot, view=None):
        local = self.state.get(slot,{})
        original = local.get('view') or {}
        finished = local.get('phase') == 'FINISHED'
        registered = bool(original.get('generated_return_replay_sha256'))
        if finished and local.get('forward_sha') == self.forward and not (original.get('rollover') or registered):
            return
        # While the prior runner is owned, read its immutable selection even
        # if the publisher is preparing a later checkpoint.
        if view is None:
            active = original['checkpoint_id'] if (original.get('rollover') or registered) and not finished else None
            if slot == 'native_paper_development':
                view = self.selected_view(development=True)
                if view == {'development_disabled':True}:
                    need(not original, 'paper_development_original_needs_inspection')
                    self.development_enabled = False
                    return
                if view is not None:
                    need(view.get('development') is True and self.development_spec is not None,
                         'paper_development_spec_required')
            else:
                view = self.selected_view(active)
        if view is None:
            reason = 'HOLD_ORIGINAL_PAPER_INPUT_MISSING' if local.get('view') else 'WAIT_SELECTED_UNSIGNED_ORIGINAL'
            self.save(slot, observation=reason)
            return
        expiry = expiry_at(view)
        if finished:
            if original == view or ((view.get('rollover') or registered) and expiry <= datetime.now(timezone.utc)):
                return
            local = {}
            self.persist(dict(self.state, **{slot: local}))
            self.state[slot] = local
        config_sha = self.development_config_sha if slot == 'native_paper_development' else self.config_sha
        need(not local.get('view') or local.get('config_sha')==config_sha,'paper_custody_policy_changed')
        package = view['package_sha256']
        need(re.fullmatch(SHA,package) and (not local.get('view') or local['view']==view),'paper_original_view_changed')
        name, paper_volume, rows, cmd, labels = self.child_contract(view)
        ids = self.checked(['ps','-a','--no-trunc','--filter','name=^/'+name+'$','--format','{{.ID}}']).decode().splitlines()
        need(len(ids)<=1 and all(re.fullmatch(SHA,cid) for cid in ids),'paper_named_container_unknown')
        cid = local.get('container_id')
        need(cid is None or ids==[cid],'paper_original_container_missing')
        if not ids:
            if expiry<=datetime.now(timezone.utc):
                if view.get('rollover') or view.get('generated_return_replay_sha256'):
                    self.save(slot, view=view,phase='FINISHED',forward_sha=self.forward,
                              observation='EXPIRED_NO_NEW_BOOK',reason=None)
                else:
                    self.save(slot, observation='EXPIRED_NO_NEW_BOOK')
                return
            self.save(slot, view=view,config_sha=config_sha,phase='CREATE_INTENT')
            self.prepare_directory(view,paper_volume)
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
        expired = datetime.now(timezone.utc)>=expiry
        if self.retire_expired_unresolved(slot,view,cid,local,status,expired):
            return
        if status['Status']=='running' and status['Running']:
            self.save(slot, view=view,container_id=cid,phase='RUNNING',observation='EXACT_CUSTODY_RUNNING',reason=None)
            return
        need(not any(status.get(k) for k in ('Paused','Restarting','Dead','Running')),'paper_container_transition')
        need(status['Status'] in ('created','exited'),'paper_container_not_restartable')
        started = status.get('StartedAt')
        daemon_error = status.get('Error') or ''
        error_sha = hashlib.sha256(daemon_error.encode()).hexdigest()
        if phase in ('START_INTENT','HOLD_UNKNOWN_START') and local.get('prior_started_at')==started:
            if daemon_error and (local.get('start_command_failed') or error_sha!=local.get('prior_daemon_error_sha256')):
                self.save(slot, phase='START_REJECTED',observation='ORIGINAL_DAEMON_START_REFUSED',reason=None)
            else:
                self.save(slot, phase='HOLD_UNKNOWN_START' if expired else phase,
                          observation='WAIT_ORIGINAL_START_OUTCOME',reason=None)
            return
        if status['Status']=='created' and expired:
            self.save(slot, view=view,container_id=cid,phase='FINISHED',forward_sha=self.forward,
                      observation='EXPIRED_BEFORE_FIRST_START',reason=None)
            return
        if status['Status']=='exited' and status['ExitCode']==0 and expired:
            terminal = self.expiry_proof(view)
            if terminal is not None:
                self.save(slot, phase='FINISHED',forward_sha=self.forward,observation='ORIGINAL_EXPIRED_FLAT_PROOF',
                          terminal=terminal,reason=None)
                return
            if local.get('expiry_recovery'):
                self.save(slot, phase='EXITED_ZERO_REVIEW',observation='EXIT_ZERO_REQUIRES_BOOK_READBACK',reason=None)
                return
        # The pinned custody program exits 0 before expiry only for an orderly
        # stop. An observed running instance stopped this way is not a failure.
        tries=0 if phase=='RUNNING' and status['ExitCode']==0 and not expired else local.get('start_attempts',0)
        need(tries<4,'paper_same_container_restart_budget')
        if ids:
            self.prepare_directory(view,paper_volume)
        self.save(slot, view=view,container_id=cid,phase='START_INTENT',prior_started_at=started,
                  prior_daemon_error_sha256=error_sha,start_command_failed=False,start_attempts=tries+1,
                  expiry_recovery=expired,observation='START_SAME_CONTAINER',reason=None)
        # Preparing and fsyncing an intent can cross the deadline.
        if status['Status']=='created' and datetime.now(timezone.utc)>=expiry:
            self.save(slot, phase='FINISHED',forward_sha=self.forward,observation='EXPIRED_BEFORE_FIRST_START')
            return
        result = self.call(['start',cid],timeout=20)
        if result.returncode:
            # Read the same Docker identity before allowing a bounded retry.
            self.save(slot, start_command_failed=True,observation='START_RETURNED_ERROR_AWAIT_INSPECT')

    def child_contract(self, view):
        package = view['package_sha256']
        need(re.fullmatch(SHA, package), 'paper_original_view_changed')
        study, paper_volume, _ = self.paper_storage(view)
        replay = view.get('generated_return_replay_sha256')
        if replay is not None:
            need(view.get('paper_engine') == '2026.11' and re.fullmatch(SHA, replay), 'paper_return_replay')
        checkpoint = view['checkpoint_id']
        development = view.get('development') is True
        if development:
            need(view.get('paper_engine') == '2026.11' and replay is None and re.fullmatch(SHA,checkpoint)
                 and view['selection_id'] == view['prepared_sha256'] == checkpoint
                 and view['package_id'] == 'research-01-dev-'+checkpoint,
                 'paper_development_view_changed')
            prepared = '/input/freeze/development/'+checkpoint+'.json'
            specific = [volume(self.data, '/input/freeze/development', 'runtime/freeze/development')]
        else:
            leaf = 'return-' + checkpoint if replay is not None else view['origin_trial_record_id'] + '-' + checkpoint
            fee_cache = ('candidate_execution_commission' if view.get('active_handoff_predecessor')
                         else 'paper_execution_commission')
            prepared = '/input/prepared/PREPARED.json'
            specific = [volume(self.data, '/input/prepared', 'runtime/freeze/forward/'+leaf),
                        volume(self.data, '/tariff', 'runtime/state/'+fee_cache)]
        spec = self.spec_for(view)
        rows = self.static_mounts(spec) + [
            volume(self.data, '/input/request.json', 'runtime/freeze/forward_signing/' + view['package_id'] + '.json'),
            *specific,
            volume(paper_volume, study + '/' + package, 'native_frozen_rounds/' + package, False),
        ]
        cmd = ['-B', '-m', 'producer.nr_paper_custody', '--request', '/input/request.json',
               '--prepared', prepared, '--paper-policy', '/input/policy.json',
               '--prepared-sha256', view['prepared_sha256'], '--paper-policy-sha256', self.spec['policy_sha256'],
               '--source-commit', spec['source_commit']]
        if replay is not None:
            rows.append(volume(self.data, '/input/generated-return-replay.json',
                               'runtime/freeze/forward/generated_return_inputs/' + replay + '.json'))
            cmd += ['--generated-return-replay', '/input/generated-return-replay.json']
        if development:
            cmd += ['--development']
        labels = {'com.quant-fabric.paper.manifest': package,
                  'com.quant-fabric.paper.selection': view['selection_id'],
                  'com.quant-fabric.paper.code': spec['code_sha256']}
        return 'qf-mini-nr-paper-' + package, paper_volume, rows, cmd, labels

    def verify_running_child(self, view, cid):
        """Read the running identity without creating, starting or saving a child."""
        name, _, rows, cmd, labels = self.child_contract(view)
        obj = self.inspect(cid)
        self.verify(obj, cid, name, rows, cmd, labels)
        status = obj['State']
        need(status['Status'] == 'running' and status['Running'] is True
             and type(status['Pid']) is int and status['Pid'] > 0
             and not any(status.get(k) for k in ('Paused', 'Restarting', 'Dead')),
             'paper_custody_child_not_running')
        return cid, status['StartedAt'], status['Pid']

    def prepare_directory(self,view,paper_volume):
        spec = self.spec_for(view)
        mounts=self.static_mounts(spec)+[volume(paper_volume,'/output','native_frozen_rounds',False)]
        result=self.call(['run','--rm','--pull','never','--platform','linux/arm64','--network','none',
            '--read-only','--user','0:0','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--memory','64m','--cpus','0.25','--pids-limit','16','--cap-add','DAC_OVERRIDE','--entrypoint',PYTHON,
            *mount_args(mounts),self.image,'-I','-B','-c',self.preparer,view['package_sha256'],
            spec['code_sha256'],spec['policy_sha256']],timeout=20)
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
