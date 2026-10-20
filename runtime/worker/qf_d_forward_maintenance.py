"""Original Hub -> Worker maintenance receiver and durable startup selection.

Only Main's authenticated package selects fixed source/old binding/head. Task
params select a bounded action, never a checkpoint path, code, budget or engine.
The original config reference and old binding body are NOT rewritten.
"""
from contextlib import contextmanager
from pathlib import Path
import re
import threading

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint, decode, plain
from qf_research_d_owner import read_reference
from qf_research_d_io import WindowsFilesystem, d_path
from qf_research_d_live import OnDemandStorageOwner
from qf_research_d_forward import derive_binding, ForwardResearchDIO
import qf_d_scope_forward as forward

SELECTOR='worker_D_forward_20261010_r2'
INTENT='D-forward-r2/adoption-intent.json'
MODULES=('qf_d_forward_maintenance.py','qf_d_scope_forward.py','qf_research_d_forward.py',
         'qf_d_paged_sampling.py','qf_d_native_pages.py')


def package(worker,task=None,*,optional_intent=False):
    import qf_d_readonly_bootstrap as b
    root=Path(__file__).resolve().parent
    manifest=b.strict_json(b.read(root/'worker_release_manifest.json',256*1024))
    members={r['path']:r for r in manifest['files']}
    c.require(manifest['source_hash']==worker._runtime_source_hash,'forward_installed_source_changed')
    for name in (*MODULES,'local_worker_client.py'):
        row=members[name];raw=b.read(root/name,2*1024*1024)
        c.require(len(raw)==row['size_bytes'] and b.digest(raw)==row['sha256'],
                  'forward_installed_member_changed')
    if task is not None:
        _,_,proof=b.package_materials(worker,task)
        plan=proof['scope_extension']
    else:
        import qf_d_scope_extension as e
        originals={n:b.read(root/n,128*1024) for n in (e.POLICY_MEMBER,e.DESCRIPTOR_MEMBER)}
        plan=e.load(root,members,{'member':e.MEMBER,'sha256':members[e.MEMBER]['sha256']},
                    originals,read=b.read,deadline=None,scope_identity=c.scope_identity)
    if INTENT not in members:
        c.require(optional_intent,'forward_packaged_adoption_intent_missing')
        return plan,None
    raw=b.read(root/INTENT,65536)
    c.require(b.digest(raw)==members[INTENT]['sha256'] and len(raw)==members[INTENT]['size_bytes'],
              'forward_intent_hash_changed')
    intent=b.strict_json(raw)
    c.require(set(intent)=={'schema','old_binding_ref','expected_old_head_sha256',
        'extension_sha256','maintenance_control_allocation_bytes','control_allocation_receipt',
        'exclusion_receipt','research_authority_unchanged'}
        and intent['schema']=='original_D_forward_adoption_intent_r2'
        and intent['extension_sha256']==plan['extension_sha256']
        and intent['research_authority_unchanged'] is True,'forward_fixed_intent_required')
    c.require(intent['old_binding_ref']==worker.config.get('research_d_io_binding_ref'),
              'forward_original_config_reference_changed')
    c.require(re.fullmatch('[0-9a-f]{64}',str(intent['expected_old_head_sha256']))
        and type(intent['maintenance_control_allocation_bytes']) is int
        and 0<intent['maintenance_control_allocation_bytes']<=256*1024*1024,
        'forward_original_head_or_control_allocation_missing')
    for key in ('control_allocation_receipt','exclusion_receipt'):
        receipt=intent[key]
        c.require(set(receipt)=={'reference','sha256'} and isinstance(receipt['reference'],str)
            and 0<len(receipt['reference'])<=256
            and re.fullmatch('[0-9a-f]{64}',str(receipt['sha256']))
            and receipt['sha256']!='0'*64,'forward_actual_Main_receipt_required')
    return plan,intent


def original(worker,scope,fs):
    ref=worker.config.get('research_d_io_binding_ref')
    c.require(ref is not None,'original_native_D_binding_missing_do_not_bootstrap_empty')
    binding=read_reference(ref)
    path=fs.check(d_path(binding['checkpoint_root']))
    c.require(path.is_dir() and (path/'checkpoint.json').is_file(),
              'forward_existing_checkpoint_required')
    # Checkpoint constructor has no effect on this already existing directory.
    cp=Checkpoint(path,scope,lambda:None)
    state,reference,head=forward.head(cp)
    return binding,ref,path,state,head


class ForwardStorageOwner(OnDemandStorageOwner):
    def observation_facts(self):
        # Keep original observation custody and facts production; select the
        # same persisted scoped context as the forward idle sample consumer.
        state,_=self.io.checkpoint.load()
        return self._produce(self.io._idle_context(),state)


def attach(worker,binding,intent,plan,fs):
    derived=derive_binding(binding,plan,intent['old_binding_ref']['sha256'])
    owner=ForwardStorageOwner(worker,derived,fs)
    io=ForwardResearchDIO(worker,derived,c.digest(derived),owner,_filesystem=fs)
    io.forward_intent=intent;owner.io=io
    worker.config['research_d_io_required']=True
    worker._research_d_io=io
    return io


def install_from_node_config(worker,*,_filesystem=None):
    from qf_research_d_live import install_from_node_config as legacy
    if not hasattr(worker,'_research_d_state_lock'):worker._research_d_state_lock=threading.RLock()
    if worker.config.get('research_d_io_binding_ref') is None:return legacy(worker,_filesystem=_filesystem)
    worker.config['research_d_io_required']=True
    try:
        fs=_filesystem or WindowsFilesystem()
        plan,intent=package(worker,optional_intent=True)
        old,ref,path,state,_=original(worker,plan['base_scope'],fs)
        if state['scope_sha256']==plan['base_scope_sha256'] and not (path/'pending.json').exists():
            return legacy(worker,_filesystem=fs)
        c.require(intent is not None,'forward_recovery_package_required')
        return attach(worker,old,intent,plan,fs)
    except Exception:
        worker._research_d_io=None
        worker.logger.warning('D forward binding requires original maintenance reconciliation; unrelated tasks continue')
        return None


def run(worker,task):
    import qf_d_readonly_bootstrap as b
    params=task['params'];action=params.get('action')
    c.require(set(params)<= {'D_forward_maintenance','action','D_readonly_bundle_ref',
        'D_storage_context','boundary_at','read_only','no_model_call','live_forbidden','deploy_forbidden'}
        and params.get('D_forward_maintenance')==SELECTOR
        and action in ('inspect','adopt','recover','sample','boundary','rebaseline')
        and params.get('no_model_call') is True and params.get('live_forbidden') is True
        and params.get('deploy_forbidden') is True,'forward_fixed_maintenance_contract')
    first=b.original_custody(worker,task)
    c.require(getattr(getattr(worker,'_research_d_io',None),'active',None) is None,
              'forward_research_writer_active')
    plan,intent=package(worker,task,optional_intent=action=='inspect')
    fs=WindowsFilesystem()
    if action=='inspect' and worker.config.get('research_d_io_binding_ref') is None:
        report={'binding_present':False,'existing_checkpoint_verified':False,
                'next':'Main must locate/adopt the original native binding; no empty replacement is created'}
    else:
        old,ref,path,state,head=original(worker,plan['base_scope'],fs)
        if action=='inspect':
            report={'binding_present':True,'old_binding_ref':ref,'checkpoint_root':str(path),
                'head_sha256':head,'scope_sha256':state['scope_sha256'],'adopted_at':old['adopted_at'],
                'pending_intent_present':(path/'pending.json').exists(),
                'reservation_statuses':{k:v['status'] for k,v in state['reservations'].items()},
                'reservation_digest':c.digest(state['reservations']),
                'runtime_version':old['runtime']['version'],'scope_roots':old['scope']['persistent_roots']}
        else:
            binding=old if action=='adopt' else derive_binding(old,plan,ref['sha256'])
            owner=OnDemandStorageOwner(worker,binding,fs)
            @contextmanager
            def guard():
                with worker._research_d_state_lock:
                    with owner.guard(task) as boundary:yield boundary
            if action=='adopt':
                report=forward.adopt(path,old['scope'],plan['scope'],owner_guard=guard,
                    extension_sha256=plan['extension_sha256'],old_binding_sha256=ref['sha256'],
                    adopted_at=old['adopted_at'],expected_head_sha256=intent['expected_old_head_sha256'])
                attach(worker,old,intent,plan,fs)
            elif action=='recover':
                report=forward.recover(path,old['scope'],plan['scope'],owner_guard=guard,
                    extension_sha256=plan['extension_sha256'],old_binding_sha256=ref['sha256'],
                    finish_uncommitted=True)
                attach(worker,old,intent,plan,fs)
            elif action=='boundary':
                io=attach(worker,old,intent,plan,fs)
                report=io.observe_original_boundary(task,params['boundary_at'])
            elif action=='rebaseline':
                from qf_d_native_pages import NativePages
                from qf_d_paged_sampling import stage
                io=attach(worker,old,intent,plan,fs);io._task=task
                try:
                    with io._guard():
                        report=stage(io.checkpoint,NativePages(old['temp_root']),
                            params['D_storage_context']['all_writer_fence'],
                            control_allowance=intent['maintenance_control_allocation_bytes'],rebaseline=True)
                finally:io._task=None
            else:
                io=attach(worker,old,intent,plan,fs);io._task=task
                try:
                    with io._guard():report=io._sample()
                finally:io._task=None
    c.require(first==b.original_custody(worker,task),'forward_original_custody_changed')
    result={'status':'success','summary':'D_forward_'+action+'_metadata_only',
        'details':{'action':action,'report':report,'engine_started':False,'admission_issued':False,
            'no_model_no_Provider':True,'config_body_rewritten':False,'new_ledger':False},'evidence_count':0}
    c.require(b.result_fits_submission(worker,task,result),'forward_result_bound')
    return result
