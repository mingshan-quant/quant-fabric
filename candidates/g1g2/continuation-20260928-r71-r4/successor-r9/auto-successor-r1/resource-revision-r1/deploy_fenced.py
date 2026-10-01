"""Hold the original four fences across reconciliation and unchanged rollout."""
from contextlib import ExitStack, redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import types

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE = BASE / 'resource-revision-r1'
OUT = BASE / 'finite-migration-r8/review-r8'
LOCKS = (Path('/run/lock/quant-fabric-research-observer.lock'),
    ROOT/'14_ledgers/.research_development_supply.lock',
    ROOT/'14_ledgers/.research_program_admission.lock',
    ROOT/'09_configs/research_settlement_receiver_state/.lock')
MANIFEST_PIN = '99ad84633f8cdb61d894365bb5dfd0cf46c27010f46ec0f3c82bb8c2bc4a72f3'
BINDING_PIN = '571742b9649cd5be7338066489ec3a94669416d2c4959cea7e94cb48d1d0e605'

def raw(path):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>1048576:
        raise ValueError('bounded_physical_file:'+str(path))
    return path.read_bytes()

def digest(path):
    return hashlib.sha256(raw(path)).hexdigest()

def freeze(path,value):
    data=(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    with path.open('xb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())

def acquire():
    deadline=time.monotonic()+45
    while True:
        stack=ExitStack()
        try:
            held={}
            for path in LOCKS:
                if path.resolve()!=path:
                    raise ValueError('physical_fence_path')
                stream=stack.enter_context(path.open('a'))
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                stat=os.fstat(stream.fileno())
                held[path]=(stat.st_dev,stat.st_ino,stream)
            return stack,held
        except BlockingIOError:
            stack.close()
            if time.monotonic()>=deadline:
                raise TimeoutError('original_four_fences_busy_no_deployment')
            time.sleep(0.25)
        except BaseException:
            stack.close();raise

def make_reentrant(held):
    def reentrant(fd,operation):
        number=fd if isinstance(fd,int) else fd.fileno()
        path=Path(os.readlink('/proc/self/fd/'+str(number)))
        stat=os.fstat(number)
        if path in held and operation==(fcntl.LOCK_EX|fcntl.LOCK_NB):
            device,inode,stream=held[path]
            if stream.closed:
                raise ValueError('original_fence_descriptor_closed')
            live=os.fstat(stream.fileno())
            current=path.stat()
            expected=(device,inode)
            if any(expected!=(item.st_dev,item.st_ino) for item in (stat,live,current)):
                raise ValueError('original_fence_inode_changed')
            return
        return fcntl.flock(number,operation)
    return reentrant


def main():
    if (OUT/'deployment.json').exists():
        raise ValueError('existing_deployment_observe_only')
    if digest(OUT/'manifest.json')!=MANIFEST_PIN or digest(HERE/'eligibility-binding.json')!=BINDING_PIN:
        raise ValueError('qualified_identity')
    manifest=json.loads(raw(OUT/'manifest.json'))
    original=BASE/'finite-migration-r8/deploy_accepted.py'
    pin=next(row['sha256'] for row in manifest['files'] if row['path']==str(original.relative_to(ROOT)))
    code=raw(original)
    if hashlib.sha256(code).hexdigest()!=pin:
        raise ValueError('original_deployer_changed')
    stack,held=acquire()
    with stack:
        registry=json.loads(raw(ROOT/'09_configs/research_programs_v1.json'))
        pointer=registry['development_supply']
        scope=json.loads(raw(OUT/'consumer_migration_scope.json'))
        if 'consumer_migration' in pointer or {key:pointer[key] for key in ('path','sha256')}!=scope['policy']:
            raise ValueError('active_pointer_changed_do_not_retire_staging')
        baseline=json.loads(raw(OUT/'preimage/source_pins.json'))
        for name,pin in baseline.items():
            path=ROOT/'10_scripts'/name
            if (path.exists() and digest(path)!=pin) or (not path.exists() and pin is not None):
                raise ValueError('production_preimage_changed')
        frozen=json.loads(raw(OUT/'launcher-plan.json'))
        for name,pin in frozen['before_sha256'].items():
            path=Path(name)
            if (path.exists() and digest(path)!=pin) or (not path.exists() and pin is not None):
                raise ValueError('launcher_preimage_changed')
        generation=json.loads(raw(BASE/'finite-migration-r8/receiver-compat/GENERATION.json'))
        if digest(ROOT/'09_configs/research_settlement_receiver.json')!=generation['config_before_sha256']:
            raise ValueError('receiver_preimage_changed')
        staging=OUT/'accepted-consumer-migration.json'
        expected={'schema_version':'research_supply_consumer_migration_v1','scope':scope,
            'acceptance':{'path':str((HERE/'eligibility-binding.json').relative_to(ROOT)),'sha256':BINDING_PIN}}
        if json.loads(raw(staging))!=expected:
            raise ValueError('unknown_staging_do_not_retire')
        archived=HERE/('unpublished-lock-contention-'+digest(staging)+'.json')
        if archived.exists():
            raise ValueError('prior_recovery_exists_no_repeated_deployment')
        staging.rename(archived)
        freeze(HERE/'unpublished-staging-custody.json',{'at_utc':datetime.now(timezone.utc).isoformat(),
            'original':str(staging),'preserved':str(archived),'sha256':digest(archived),
            'reason':'First unchanged rollout stopped at original nonblocking fence before active writes',
            'active_pointer_has_no_migration':True,'production_preimages_unchanged':True,
            'held_fences':[str(path) for path in held],'evidence_deleted':False})
        spec=importlib.util.spec_from_loader('qualified_original_r8_deployer',loader=None)
        module=importlib.util.module_from_spec(spec);module.__file__=str(original)
        exec(compile(code,str(original),'exec'),module.__dict__)
        module.fcntl=types.SimpleNamespace(flock=make_reentrant(held),LOCK_EX=fcntl.LOCK_EX,LOCK_NB=fcntl.LOCK_NB)
        sys.argv=[str(original),'--acceptance',str(HERE/'eligibility-binding.json'),'--acceptance-sha256',BINDING_PIN]
        with (HERE/'deployment-fenced.stdout').open('x') as stdout, (HERE/'deployment-fenced.stderr').open('x') as stderr:
            with redirect_stdout(stdout),redirect_stderr(stderr):
                module.main()
        deployment=json.loads(raw(OUT/'deployment.json'))
        freeze(HERE/'deployment-orchestration-receipt.json',{'at_utc':datetime.now(timezone.utc).isoformat(),
            'status':deployment['status'],'original_deployer_sha256':hashlib.sha256(code).hexdigest(),
            'adapter_sha256':digest(Path(__file__).resolve()),'held_fences':[str(path) for path in held],
            'redundant_lock_acquisition_only':True,'locks_disabled':False,'database_restored':False,
            'deployment_sha256':digest(OUT/'deployment.json'),'original_failed_staging_preserved':str(archived)})
        print(json.dumps({'status':deployment['status'],'deployment_sha256':digest(OUT/'deployment.json'),
            'original_failed_staging_preserved':str(archived)}))

if __name__=='__main__':
    main()
