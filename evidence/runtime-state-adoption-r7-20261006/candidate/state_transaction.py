"""Specific state-closure/config CAS extension to the frozen adoption-r4 I/O.

Review/test candidate only: no automatic install/main. Integrator retains original
two locks and real adoption decision. Old marker/d86 journal are never written.
"""
from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import types

# Fixed adjacent reviewed constructor, not a cached/sys.path-selected tool.
_prepare_path=Path(__file__).parent/'prepare_images.py'
if _prepare_path.resolve(strict=True)!=_prepare_path:raise ValueError('state_install:PREPARE_TOOL_PATH')
_prepare_raw=_prepare_path.read_bytes()
if len(_prepare_raw)>65536 or hashlib.sha256(_prepare_raw).hexdigest()!='4323dbaf1b22b0fa1ab64316e9e6db0077f10f73bab93d705ca89adf48cbb427':raise ValueError('state_install:PREPARE_TOOL_SOURCE_PIN')
prepare_images=types.ModuleType('_fixed_state_image_constructor');prepare_images.__file__=str(_prepare_path)
exec(compile(_prepare_raw,str(_prepare_path),'exec'),prepare_images.__dict__)

PREFIX='10_scripts/github_delivery_state_r5'
REPORT='04_reports/github_delivery_receiver_install'
FILE_TARGETS={
 '10_scripts/hub_github_delivery.py','10_scripts/hub_cognitive_observer.py','09_configs/github-delivery/receiver.json',
 REPORT+'/receipt.json',*[PREFIX+'/parent/'+n for n in ('state_gateway.py','state_feedback.py','reader_process.py')],
 *[PREFIX+'/reader/'+n for n in ('runtime_visibility.py','canonical_headers.py','readonly_sources.py','state_consumer.py')],
 *[PREFIX+'/'+n for n in ('trusted_parent.py','parent_launch.py','child_entry.py','os_guard.py','release.json')]}
DIR_TARGETS={PREFIX,PREFIX+'/parent',PREFIX+'/reader'}
BASE={
 '10_scripts/hub_github_delivery.py':(30464,'bcfecafc6cf8d87d4cd5ee8979f4c383b18b86fb84263be5bc64e8317d676f7f',0o600),
 '09_configs/github-delivery/receiver.json':(666,'97ed2f6af2243a89fbde4cd208f256bea94342d1779859567a197c6635875c37',0o600),
 REPORT+'/receipt.json':(815,'e052855d77734f05196f860fe6dd85100b22349a063dfaba717bd1a17270aa82',0o600),
 '10_scripts/hub_cognitive_observer.py':(39226,'6bdd6f5d22b6c1d0720de7165fe8470c74a8bea6aa31daffbc99cee0cb9d5c19',0o755)}
PRIOR='d86b6685a397f02404d0bebf5c1537b97b6e19121321f23dfd8f7b3ac134b704'
PRIOR_JOURNAL_SHA='40313ea98e7f382ea53d3a393846348a2b2f80056e45159003c4cccdc1aaa0e9'
MARKER='11_packages/github-delivery/published/7fa4a7f26b189fd6116a961d6ef105072864d29569ef0b655b81d4349e1cb6df.json'
MARKER_BYTES=b'{\n  "feedback_commit": "01ade16e2c0dbc35ea394fbd54357f66ad989ccc"\n}\n'
SCHEMA='quant-fabric/github-receiver-install-transaction/4'
INSTALLER_SHA='8431632167d76421e438ce298fabe3d528f04c90803824a838c02037e342321a'
ADOPT_SHA='31bfb875d0bb5fe5d2a6fed464893b2b5fbcf75f2b609b64f58c3f231afa5383'

def require(ok,reason):
    if not ok:raise ValueError('state_install:'+reason)

def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()

def no_links(p):require(not any(x.is_symlink() for x in (p,*p.parents)),'SYMLINK_PATH')

def file_snapshot(p):
    """One bounded byte/metadata observation; reject mutation during the read.
    Advisory locks do not exclude a hostile writer between check and rename.
    """
    no_links(p)
    if not p.exists():return None,None
    s=p.stat();require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size<=65536,'TARGET_KIND_OR_BOUND')
    require(s.st_uid==os.geteuid(),'CURRENT_OWNER_REQUIRED')
    body=p.read_bytes();no_links(p);end=p.stat()
    fields=('st_dev','st_ino','st_mode','st_uid','st_gid','st_nlink','st_size','st_mtime_ns','st_ctime_ns')
    require(all(getattr(s,k)==getattr(end,k) for k in fields) and len(body)==s.st_size,'SNAPSHOT_CHANGED')
    require(len(body)<=65536,'TARGET_BOUND')
    return {'sha256':sha(body),'mode':stat.S_IMODE(s.st_mode),'size_bytes':len(body)},body

def file_state(p):return file_snapshot(p)[0]

def modules(installer_path,adopt_path):
    result=[]
    for name,path,pin in (('_fixed_state_installer',Path(installer_path),INSTALLER_SHA),
                          ('_fixed_state_locks',Path(adopt_path),ADOPT_SHA)):
        no_links(path);raw=path.read_bytes();require(sha(raw)==pin,'FIXED_R4_HELPER_PIN')
        spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
        exec(compile(raw,str(path),'exec'),m.__dict__);result.append(m)
    return tuple(result)

def history_shield(root):
    path=root/REPORT/('transaction-'+PRIOR+'.json');raw=path.read_bytes()
    require(sha(raw)==PRIOR_JOURNAL_SHA,'FRESH_D86_JOURNAL_MISMATCH')
    doc=json.loads(raw);require(doc.get('schema')=='quant-fabric/github-receiver-install-transaction/3' and
        doc.get('status')=='COMMITTED' and doc.get('transaction')==PRIOR,'D86_NOT_COMMITTED')
    marker=root/MARKER;state=file_state(marker);require(state is not None and marker.read_bytes()==MARKER_BYTES,'LEGACY_MARKER_NOT_CANONICAL')
    s=marker.stat();return {'journal_sha256':sha(raw),'marker_sha256':state['sha256'],
                          'marker_metadata':[getattr(s,'st_'+k) for k in ('dev','ino','mode','uid','gid','size','mtime_ns','ctime_ns')]}

def current_base(root):
    require(root.is_absolute() and root.resolve(strict=True)==root,'ROOT_BINDING');raw={}
    for name,(size,pin,mode) in BASE.items():
        state,body=file_snapshot(root/name);require(state=={'sha256':pin,'size_bytes':size,'mode':mode},'CURRENT_BASE_CAS:'+name)
        raw[name]=body
    binding=json.loads(raw[REPORT+'/receipt.json'])
    require(binding.get('transaction')==PRIOR and binding.get('receiver_sha256')==BASE['10_scripts/hub_github_delivery.py'][1]
        and binding.get('config_sha256')==BASE['09_configs/github-delivery/receiver.json'][1]
        and binding.get('observer_sha256')==BASE['10_scripts/hub_cognitive_observer.py'][1],'CURRENT_BINDING_INCOHERENT')
    history_shield(root);return raw

def verify_config(old_raw,new_raw):
    old,new=map(json.loads,(old_raw,new_raw));extra={'readonly_state','readonly_parent','readonly_launch'}
    require(not (extra&set(old)) and set(new)==set(old)|extra,'CONFIG_ADDITIVE_ONLY')
    require({k:v for k,v in new.items() if k not in extra}==old,'PRIVATE_CONFIG_OR_CUSTODY_FIELD_CHANGED')
    require(new.get('schema')=='quant-fabric/hub-github-receiver-config/1' and new.get('enabled') is True and
            new.get('production_execution') is False,'CONFIG_SCOPE')
    require(type(new['readonly_state']) is dict and set(new['readonly_state'])==
            {'schema','root','source_dir','python','python_sha256','modules'},'CHILD_BINDING_SHAPE')
    require(type(new['readonly_parent']) is dict and type(new['readonly_launch']) is dict,'NEW_CONTRACT_OBJECTS')
    return new

def backup(report,body,io):
    p=report/('preimage-'+sha(body)+'.bin');no_links(p)
    if p.exists():require(p.read_bytes()==body,'OLD_BACKUP_CONFLICT')
    else:io.atomic(p,body)

def persist(path,journal,io):io.atomic(path,encoded(journal))

def sync_directory(path):
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

def valid_state(value):
    return value is None or (type(value) is dict and set(value)=={'sha256','mode','size_bytes'} and
        type(value['sha256']) is str and len(value['sha256'])==64 and
        all(c in '0123456789abcdef' for c in value['sha256']) and
        type(value['mode']) is int and value['mode'] in (0o600,0o755) and
        type(value['size_bytes']) is int and 0<=value['size_bytes']<=65536)

def validate_journal(root,path,j):
    require(type(j) is dict and type(j.get('transaction')) is str and len(j['transaction'])==64 and
        all(c in '0123456789abcdef' for c in j['transaction']),'TRANSACTION_ID')
    require(path.parent==root/REPORT and path.name=='transaction-'+j['transaction']+'.json','JOURNAL_PATH')
    no_links(path);require(j.get('schema')==SCHEMA and j.get('production_execution') is False,'SCHEMA4_ONLY')
    require(j.get('kind') in ('FORWARD','INVERSE'),'FIXED_TRANSITION_KIND')
    require(j.get('status') in ('PREPARED','ROLLBACK_PREPARED','COMMITTED','ROLLED_BACK','RECOVERED_ROLLBACK'),'JOURNAL_STATE_HELD')
    require(j.get('predecessor_transaction')==PRIOR and j.get('predecessor_journal_sha256')==PRIOR_JOURNAL_SHA,'HISTORY_BINDING')
    rows=j['targets'];require(type(rows) is list and len(rows)==len(FILE_TARGETS) and
        all(type(r) is dict and set(r)=={'path','before','after'} for r in rows) and
        {r['path'] for r in rows}==FILE_TARGETS,'EXACT_FIXED_TARGETS')
    for row in rows:
        require(valid_state(row['before']) and valid_state(row['after']),'FILE_STATE_SHAPE')
        if row['path'] in BASE:require(row['before'] is not None and row['after'] is not None,'CORE_TARGET_REQUIRED')
        else:require((row['before'] is None)==(j['kind']=='FORWARD') and
                     (row['after'] is None)==(j['kind']=='INVERSE'),'CLOSURE_TRANSITION')
    require(type(j.get('new_directories')) is list and len(j['new_directories'])==len(DIR_TARGETS) and
        set(j['new_directories'])==DIR_TARGETS,'EXACT_FIXED_DIRECTORIES')
    if j['status']=='ROLLBACK_PREPARED':require(j.get('rollback_from') in ('PREPARED','COMMITTED'),'ROLLBACK_TRANSITION')

def verify_actual(root,j):
    validate_journal(root,root/REPORT/('transaction-'+j['transaction']+'.json'),j)
    old_status=j['status'];backups={}
    for row in j['targets']:
        path=root/row['path'];state=file_state(path);old=row['before'];new=row['after']
        require(state in (old,new),'UNKNOWN_FILE_OR_MODE:'+row['path'])
        if old_status=='COMMITTED':require(state==new,'COMMITTED_COMBINATION_DRIFT_HELD')
        if old_status in ('ROLLED_BACK','RECOVERED_ROLLBACK'):require(state==old,'ROLLED_BACK_COMBINATION_DRIFT_HELD')
        if old is not None:
            backup_path=root/REPORT/('preimage-'+old['sha256']+'.bin');no_links(backup_path)
            require(file_state(backup_path) is not None,'PREIMAGE_KIND_OR_OWNER')
            body=backup_path.read_bytes();require(sha(body)==old['sha256'] and len(body)==old['size_bytes'],'PREIMAGE_DRIFT')
            backups[row['path']]=body
    for name in DIR_TARGETS:
        p=root/name;no_links(p)
        if p.exists():require(p.is_dir() and stat.S_IMODE(p.stat().st_mode)==0o700 and p.stat().st_uid==os.geteuid(),'DIRECTORY_MODE_OR_OWNER')
        if old_status=='COMMITTED':require(p.exists()==(j['kind']=='FORWARD'),'COMMITTED_DIRECTORY_COMBINATION')
        if old_status in ('ROLLED_BACK','RECOVERED_ROLLBACK'):require(p.exists()==(j['kind']=='INVERSE'),'ROLLED_BACK_DIRECTORY_COMBINATION')
    # No unrecognized file can be deleted or silently incorporated in recovery.
    for base in DIR_TARGETS:
        d=root/base
        if d.exists():
            for child in d.iterdir():require(str(child.relative_to(root)) in FILE_TARGETS|DIR_TARGETS,'UNRECOGNIZED_CLOSURE_ENTRY')
    require(history_shield(root)==j['history_shield'],'LEGACY_HISTORY_OR_MARKER_DRIFT')
    return backups

def rollback(root,path,j,io):
    backups=verify_actual(root,j)
    j.setdefault('rollback_from',j['status']);j['status']='ROLLBACK_PREPARED'
    # A failed durability ACK causes NO target writes; explicit recover re-ACKs.
    persist(path,j,io)
    if j['kind']=='INVERSE':
        for name in sorted(DIR_TARGETS,key=len):
            d=root/name
            if not d.exists():d.mkdir(mode=0o700);sync_directory(d.parent)
    for row in reversed(j['targets']):
        p=root/row['path'];state=file_state(p)
        require(state in (row['before'],row['after']),'ROLLBACK_CAS_DRIFT')
        if state==row['before']:continue
        if row['before'] is None:
            p.unlink()
            fd=os.open(p.parent,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        else:io.atomic(p,backups[row['path']],row['before']['mode'])
    if j['kind']=='FORWARD':
        for name in sorted(DIR_TARGETS,key=len,reverse=True):
            d=root/name
            if d.exists():
                d.rmdir();sync_directory(d.parent)
    j['status']='RECOVERED_ROLLBACK';persist(path,j,io);verify_actual(root,j)
    return {'status':'RECOVERED_ROLLBACK','transaction':j['transaction'],'production_execution':False}

def install(root,images,expected_image_pins,io,locks,*,outer):
    """Only these fixed candidate targets. images/config are private integrator
    bytes; reviewed exact new pins required. No automatic production call.
    """
    root=Path(root)
    require(set(images)==FILE_TARGETS and set(expected_image_pins)==FILE_TARGETS- {REPORT+'/receipt.json'},'CLOSED_NEW_IMAGE_SET')
    require(all(type(b) is bytes and len(b)<=65536 for b in images.values()),'NEW_IMAGE_BOUND')
    for name,pin in expected_image_pins.items():require(sha(images[name])==pin,'NEW_INPUT_PIN:'+name)
    with locks.both_locks(root,outer) as inner:
        before=current_base(root);shield=history_shield(root)
        for name in DIR_TARGETS:require(not (root/name).exists(),'NEW_NAMESPACE_MUST_BE_ABSENT')
        for pending in (root/REPORT).glob('transaction-*.json'):
            no_links(pending);require(pending.stat().st_size<=65536,'JOURNAL_BOUND')
            require(json.loads(pending.read_bytes()).get('status') not in ('PREPARED','ROLLBACK_PREPARED','UNKNOWN'),'PENDING_RECOVERY')
        verify_config(before['09_configs/github-delivery/receiver.json'],images['09_configs/github-delivery/receiver.json'])
        prepare_images.validate(root,images)
        transaction=sha(encoded(expected_image_pins)+os.urandom(16));path=root/REPORT/('transaction-'+transaction+'.json')
        receipt={'schema':'quant-fabric/github-receiver-install/2','transaction':transaction,
            'predecessor_transaction':PRIOR,'receiver_sha256':sha(images['10_scripts/hub_github_delivery.py']),
            'config_sha256':sha(images['09_configs/github-delivery/receiver.json']),
            'observer_sha256':sha(images['10_scripts/hub_cognitive_observer.py']),
            'release_sha256':sha(images[PREFIX+'/release.json']),'scheduler_added':False,
            'production_execution':False,'independent_acceptance':False,'installed_at_utc':datetime.now(timezone.utc).isoformat()}
        images=dict(images);images[REPORT+'/receipt.json']=encoded(receipt)
        # Private closure first, original critical receiver/config/observer next,
        # binding LAST. The same two original locks protect the entire transition.
        order=sorted(FILE_TARGETS-set(BASE))+['10_scripts/hub_github_delivery.py','09_configs/github-delivery/receiver.json',
            '10_scripts/hub_cognitive_observer.py',REPORT+'/receipt.json']
        rows=[]
        for name in order:
            # Journal and backup use ONLY the verified snapshot, never a new
            # sample that could silently authorize an unknown later writer.
            old=None
            if name in BASE:
                size,pin,mode=BASE[name];body=before[name]
                require(len(body)==size and sha(body)==pin,'VERIFIED_BASE_BYTES:'+name)
                old={'sha256':pin,'size_bytes':size,'mode':mode}
            require(file_state(root/name)==old,'VERIFIED_BASE_CHANGED:'+name)
            if old:backup(root/REPORT,before[name],io)
            mode=old['mode'] if old else 0o600
            rows.append({'path':name,'before':old,'after':{'sha256':sha(images[name]),'size_bytes':len(images[name]),'mode':mode}})
        # Recheck the whole snapshot before PREPARED or runtime target writes;
        # the original per-target check remains immediately before each replace.
        for row in rows:require(file_state(root/row['path'])==row['before'],'VERIFIED_BASE_CHANGED:'+row['path'])
        require(history_shield(root)==shield,'LEGACY_HISTORY_OR_MARKER_DRIFT')
        j={'schema':SCHEMA,'status':'PREPARED','transaction':transaction,'predecessor_transaction':PRIOR,
           'predecessor_journal_sha256':PRIOR_JOURNAL_SHA,'kind':'FORWARD','targets':rows,'new_directories':sorted(DIR_TARGETS),
           'history_shield':shield,'production_execution':False}
        # tuples serialized to lists; the shield uses the same JSON-normalized form.
        j=json.loads(encoded(j));persist(path,j,io)
        try:
            for name in sorted(DIR_TARGETS,key=len):
                d=root/name;no_links(d);d.mkdir(mode=0o700)
                fd=os.open(d.parent,os.O_RDONLY)
                try:os.fsync(fd)
                finally:os.close(fd)
            for row in rows:
                require(file_state(root/row['path'])==row['before'],'FORWARD_CAS_CHANGED')
                io.atomic(root/row['path'],images[row['path']],row['after']['mode'])
            j['status']='COMMITTED';persist(path,j,io);verify_actual(root,j)
        except Exception:
            # UNKNOWN state/drift stays HELD; never compensate unknown writes.
            verify_actual(root,j)
            rollback(root,path,j,io)
            raise
        return {'status':'COMMITTED','installation':receipt,'transaction_path':str(path),'production_execution':False}

def recover(root,path,io,locks,*,outer):
    root,path=map(Path,(root,path))
    with locks.both_locks(root,outer):
        no_links(path);require(path.stat().st_size<=65536,'JOURNAL_BOUND');j=json.loads(path.read_bytes());validate_journal(root,path,j)
        verify_actual(root,j)
        if j['status'] in ('COMMITTED','ROLLED_BACK','RECOVERED_ROLLBACK'):
            return {'status':'NO_PENDING_INSTALL_RECOVERY','verified_state':j['status'],'production_execution':False}
        return rollback(root,path,j,io)


def inverse(root,forward_path,io,locks,*,outer):
    """New CAS transaction; NEVER treat a committed forward as pending recovery.
    Retains both original locks, history/marker, forward journal and preimages.
    New binding points to this inverse COMMITTED journal, not old d86.
    """
    root,forward_path=map(Path,(root,forward_path))
    with locks.both_locks(root,outer):
        no_links(forward_path);require(forward_path.stat().st_size<=65536,'JOURNAL_BOUND')
        forward=json.loads(forward_path.read_bytes());validate_journal(root,forward_path,forward)
        require(forward['kind']=='FORWARD' and forward['status']=='COMMITTED','INVERSE_REQUIRES_COMMITTED_FORWARD')
        originals=verify_actual(root,forward)
        for pending in (root/REPORT).glob('transaction-*.json'):
            no_links(pending);require(pending.stat().st_size<=65536,'JOURNAL_BOUND')
            require(json.loads(pending.read_bytes()).get('status') not in ('PREPARED','ROLLBACK_PREPARED','UNKNOWN'),'PENDING_RECOVERY')
        transaction=sha(forward_path.read_bytes()+os.urandom(16));path=root/REPORT/('transaction-'+transaction+'.json')
        binding=json.loads(originals[REPORT+'/receipt.json'])
        binding.update(transaction=transaction,predecessor_transaction=forward['transaction'],
            inverse_of=forward['transaction'],production_execution=False,independent_acceptance=False)
        originals[REPORT+'/receipt.json']=encoded(binding)
        order=['10_scripts/hub_github_delivery.py','09_configs/github-delivery/receiver.json',
               '10_scripts/hub_cognitive_observer.py']+sorted(FILE_TARGETS-set(BASE))+[REPORT+'/receipt.json']
        by_path={r['path']:r for r in forward['targets']};rows=[]
        for name in order:
            current=file_state(root/name);require(current==by_path[name]['after'],'INVERSE_CAS_CHANGED')
            backup(root/REPORT,(root/name).read_bytes(),io)
            target=by_path[name]['before']
            if name==REPORT+'/receipt.json':target={'sha256':sha(originals[name]),'size_bytes':len(originals[name]),'mode':current['mode']}
            rows.append({'path':name,'before':current,'after':target})
        j={'schema':SCHEMA,'kind':'INVERSE','status':'PREPARED','transaction':transaction,'inverse_of':forward['transaction'],
            'predecessor_transaction':PRIOR,'predecessor_journal_sha256':PRIOR_JOURNAL_SHA,'targets':rows,
            'new_directories':sorted(DIR_TARGETS),'history_shield':history_shield(root),'production_execution':False}
        persist(path,j,io)
        try:
            for row in rows:
                p=root/row['path'];require(file_state(p)==row['before'],'INVERSE_CAS_CHANGED')
                if row['after'] is None:p.unlink();sync_directory(p.parent)
                else:io.atomic(p,originals[row['path']],row['after']['mode'])
            for name in sorted(DIR_TARGETS,key=len,reverse=True):
                d=root/name;d.rmdir();sync_directory(d.parent)
            j['status']='COMMITTED';persist(path,j,io);verify_actual(root,j)
        except Exception:
            verify_actual(root,j);rollback(root,path,j,io);raise
        return {'status':'COMMITTED','kind':'INVERSE','transaction_path':str(path),'production_execution':False}
