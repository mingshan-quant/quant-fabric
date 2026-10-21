"""Root-only fixed dead212 -> 213 guard; no heartbeat, ledger or task writer."""
from pathlib import Path
from datetime import datetime,timezone
import fcntl,hashlib,importlib.util,json,os,re,stat

ROOT=Path('/opt/quant-fabric')
APPROVAL_DIR=ROOT/'04_reports/r19-fixed-dead212-corrective213-publication-20261021-r1'
APPROVAL=APPROVAL_DIR/'approval.json'
CLAIM_LOCK=ROOT/'14_ledgers/task_claim.lock'
API=ROOT/'06_services/cloud-hub-api/main.py'
API_PIN={'bytes':235954,'sha256':'57e4be7f844a98661708aa3bd7411c5ec3e07670adbe376e05c963656275b413'}
API_PID=1893227
API_START_TICKS=117256066
READER=ROOT/'11_packages/research_supply/run-source-c9b3a1822dff5308250eb03b136a61333b343b452628a73297b0f425eb8c3110/runtime/qf_current_reader_r8_r2.py'
READER_PIN={'bytes':40244,'sha256':'3b60282a951c8846ce9ffae680972a91056c44f25ca7dbdd6edb5e9386605e24'}
ORIGINAL197_SOURCE_PIN={'bytes': 9199, 'sha256': 'cbf4b5af4d3600a7aeeaf3c263e5ced34fd3759847c07e0dffc392a6938bb3f1'}
OLD_TUPLE={'worker_version':'1.1.23.212',
 'package_hash':'9d8bbff7645ad10d7af551913e6c833c535a5acfce7ac3e7f32c80fd6eb1d584',
 'source_hash':'5992b2caf40c5298e1ad2f020529d4bc1ebbd70771c45f28bc39b47e94c8dd04',
 'manifest_sha256':'535a404f716c672072af17a64ccd237b8eda98d219daf482f5dc0afcd3295cd8',
 'manifest_identity_hash':'4e0518ccf2cb82cf9fd018c255c64fa81b780e0117932b91922e407c0dd02747'}
NEW_TUPLE={'worker_version':'1.1.23.213',
 'package_hash':'426293c741dab66a5615186ad222075edc4fae9882553a1a9939ccf2519263b8',
 'source_hash':'1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae',
 'manifest_sha256':'a45897e718b064b0f4f3e4fc62e331e6d602c95e946c216008685f3fc7a10e2d',
 'manifest_identity_hash':'8f76ab6eb4250c420ba95d9677004177db115ef90c6fefee87f18e2d61ba6ce5'}
FAILURE_REVIEW_PIN={'bytes':2773,'sha256':'f2be182bf34034ab405f2ce9b4580f25211db746e891ab65d9e39ef4dbf17b70'}
OLD_BINDING={'task_id':'worker-self-update-local-01-001-197','node_id':'local-01',
 'claim_id':'bd423ec81f934216980d777e7574ff81','previous_worker_generation':'321eea4225f14d6fbb79ccde2b7c5971',
 'source_result_id':'result:84be60c8202fd6514b85647d3bc3e41009e6b0ff73fcd705103dc5acb03e14b2',
 'target_worker_version':'1.1.23.212','target_package_hash':OLD_TUPLE['package_hash'],
 'target_source_hash':OLD_TUPLE['source_hash'],'target_manifest_identity_hash':OLD_TUPLE['manifest_identity_hash'],
 'activation_nonce_sha256':'4c6570beb72570ee6c791fb0c6afbaf54d3364662699907f7e710932639c8f5c'}


def need(ok,reason):
    if not ok:raise ValueError('fixed_corrective213:'+reason)


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def strict_equal(a,b):
    return encoded(a)==encoded(b)


def whole(path,pin=None,cap=1048576,secret_protected=False):
    path=Path(path).absolute()
    need(path.resolve(strict=True)==path and not any(p.is_symlink()for p in(path,*path.parents)), 'FILE_ALIAS')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        before=os.fstat(fd)
        need(stat.S_ISREG(before.st_mode)and before.st_uid==0 and before.st_nlink==1
             and not before.st_mode&0o022 and 0<=before.st_size<=cap,'ROOT_REGULAR_BOUND')
        if secret_protected:need(stat.S_IMODE(before.st_mode)==0o600,'APPROVAL_FILE_0600')
        body=b''
        while len(body)<=cap:
            part=os.read(fd,min(65536,cap+1-len(body)))
            if not part:break
            body+=part
        shape=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        need(shape(before)==shape(os.fstat(fd))==shape(path.lstat())and len(body)==before.st_size,'FILE_CHANGED')
        if pin is not None:
            need(type(pin)is dict and set(pin)=={'bytes','sha256'}and type(pin['bytes'])is int
                 and len(body)==pin['bytes']and hashlib.sha256(body).hexdigest()==pin['sha256'],'WHOLE_PIN')
        return body
    finally:os.close(fd)


def reference(ref,basename,cap=1048576):
    need(type(ref)is dict and set(ref)=={'path','bytes','sha256'}
         and ref['path']==str(APPROVAL_DIR/basename),'FIXED_REFERENCE')
    pin={k:ref[k]for k in('bytes','sha256')}
    return whole(APPROVAL_DIR/basename,pin,cap)


def original_module(base):
    path=base/'original197_binding_readonly.Source.py'
    need(ORIGINAL197_SOURCE_PIN is not None,'ORIGINAL197_SOURCE_UNBOUND')
    whole(path,ORIGINAL197_SOURCE_PIN)
    spec=importlib.util.spec_from_file_location('original197_readonly_for_corrective213',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def api_control():
    """Only one public environment key is interpreted; no environment is emitted."""
    whole(API,API_PIN)
    directory=Path('/proc')/str(API_PID)
    def control():
        raw=(directory/'stat').read_text()
        head,tail=raw.rsplit(')',1);fields=tail.split()
        need(int(head.split(' ',1)[0])==API_PID and fields[0]!='Z'
             and int(fields[19])==API_START_TICKS,'ACTUAL_TLS_PID_CHANGED')
        with (directory/'environ').open('rb')as stream:
            environ=stream.read(1024**2+1)
        need(len(environ)<=1024**2,'PROCESS_ENV_BOUND')
        values=[v.split(b'=',1)[1]for v in environ.split(b'\0')
                if v.startswith(b'CLOUD_HUB_READ_LEGACY_TASKS=')]
        need(len(values)<=1 and (not values or values[0]in{b'0',b'1'}),'LEGACY_SELECTOR_KEY_UNKNOWN')
        return bool(values and values[0]==b'1')
    first=control();second=control()
    need(first is False and second is False,'ACTUAL_API_READER_MODE_DRIFT')
    return False


def task_clearance(include_legacy):
    need(include_legacy is False,'ACTUAL_API_READ_LEGACY_FALSE')
    whole(READER,READER_PIN)
    spec=importlib.util.spec_from_file_location('original_current_reader_for_corrective213',READER)
    reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
    need(type(reader.MAX_LEDGER_SCAN_SECONDS)is float and reader.MAX_LEDGER_SCAN_SECONDS==2.0,
         'ORIGINAL_READER_TWO_SECOND_BUDGET_REQUIRED')
    original_seconds=reader.MAX_LEDGER_SCAN_SECONDS
    try:
        reader.MAX_LEDGER_SCAN_SECONDS=10.0
        states,evidence=reader.inventory_current_dispatch_snapshot_evidence(ROOT,include_legacy=include_legacy)
    finally:
        reader.MAX_LEDGER_SCAN_SECONDS=original_seconds
    need(type(states)is dict and type(evidence)is dict
         and evidence.get('schema')=='bounded_API_current_dispatch_lifecycle_component_r8_r2'
         and evidence.get('original_last_record_selection')is True
         and evidence.get('dispatch_fields_backfilled')is False,'ORIGINAL_EOF_SELECTOR_REQUIRED')
    raw=evidence['original_dispatch_view']['states']
    need(type(raw)is dict,'ORIGINAL_DISPATCH_STATES')
    for task_id,row in raw.items():
        need(type(row)is dict and row.get('task_id')==task_id,'DISPATCH_ROW_ID')
        status=row.get('status')
        local=any(row.get(k)=='local-01'for k in('target_node','claimed_by','params_target_node'))
        if status in {'claimed','running'}:
            owners=[row.get(k)for k in('target_node','claimed_by','params_target_node')]
            need(all(v is None or type(v)is str for v in owners),'ACTIVE_OWNER_UNKNOWN')
            need(any(type(v)is str and v for v in owners),'ACTIVE_OWNER_ABSENT')
            need(not local,'LOCAL01_CLAIMED_OR_RUNNING_NOT_IDLE')
        if local:
            need(row.get('status_present')is True and type(status)is str and status,'LOCAL_STATUS_UNKNOWN')
    return hashlib.sha256(encoded(evidence).encode()).hexdigest()


def approval(module,expected_sha=None):
    directory=APPROVAL_DIR.lstat()
    need(APPROVAL_DIR.resolve(strict=True)==APPROVAL_DIR and stat.S_ISDIR(directory.st_mode)
         and directory.st_uid==0 and stat.S_IMODE(directory.st_mode)==0o700,'APPROVAL_DIR_ROOT0700')
    raw=whole(APPROVAL,cap=16384,secret_protected=True);digest=hashlib.sha256(raw).hexdigest()
    need(expected_sha is None or digest==expected_sha,'APPROVAL_CHANGED')
    a=json.loads(raw)
    need(a.get('schema')=='Main_fixed_dead212_corrective213_publication_approval_v1'
         and a.get('node_id')=='local-01'and a.get('case_id')=='dead212-to213-20261021-r1'
         and a.get('Root_Main_package_publication_only')is True
         and a.get('worker_heartbeat_asserted')is False
         and a.get('resource_research_money_or_activation_GO')is False,'FIXED_MAIN_AUTHORITY')
    need(strict_equal(a.get('original_tuple'),OLD_TUPLE)and strict_equal(a.get('replacement_tuple'),NEW_TUPLE),
         'EXACT212_213_TUPLES')
    need(a.get('publisher_sha256')==hashlib.sha256(whole(Path(module.__file__))).hexdigest()
         and a.get('guard_sha256')==hashlib.sha256(whole(Path(__file__))).hexdigest(),'EXACT_REVIEWED_SOURCE')
    need(a.get('api_source_sha256')==API_PIN['sha256']and a.get('api_pid')==API_PID
         and type(a.get('api_pid'))is int and type(a.get('api_start_ticks'))is int
         and a['api_start_ticks']==API_START_TICKS and a.get('read_legacy_tasks')is False,'API_CONTROL_BINDING')
    start=datetime.fromisoformat(a['not_before_utc'].replace('Z','+00:00'))
    end=datetime.fromisoformat(a['expires_utc'].replace('Z','+00:00'))
    need(start.tzinfo is not None and end.tzinfo is not None and 0<(end-start).total_seconds()<=1800,
         'FINITE_APPROVAL_WINDOW')
    receipt=module.BASE/'publication.json'
    if not os.path.lexists(receipt):
        now=datetime.now(timezone.utc);need(start<=now<=end,'APPROVAL_START_WINDOW')
    else:
        record=json.loads(whole(receipt,cap=65536))
        need(record.get('corrective_approval_sha256')==digest and record.get('phase')in module.PHASES,
             'ORIGINAL_DURABLE_TRANSACTION_ONLY')
    prior=json.loads(reference(a['original212_publication_receipt_ref'],'original212-publication.json',65536))
    need(prior.get('phase')==module.FINAL and prior.get('scope')=='fixed212_original169_package_publication_only_r1'
         and all(prior.get(k)==v for k,v in{'package_sha256':OLD_TUPLE['package_hash'],
          'manifest_sha256':OLD_TUPLE['manifest_sha256'],'source_hash':OLD_TUPLE['source_hash'],
          'manifest_identity_hash':OLD_TUPLE['manifest_identity_hash']}.items()),'ORIGINAL212_PUBLICATION_RECEIPT')
    raw_failure=reference(a['constructor_independent_ref'],'constructor-independent.json',65536)
    need(len(raw_failure)==FAILURE_REVIEW_PIN['bytes']
         and hashlib.sha256(raw_failure).hexdigest()==FAILURE_REVIEW_PIN['sha256'],'ACTUAL_CTOR_SOURCE_REVIEW')
    # Main attests the actual original Git/CI/tag receipt after reviewing it;
    # this Root-local approval is not a fabricated GitHub or Hermes response.
    reference(a['replacement213_git_ci_tag_ref'],'replacement213-git-ci-tag.json',262144)
    git=a['replacement213_git_ci_tag']
    need(type(git)is dict and set(git)=={'merged_main_sha','tag_name','tag_target_sha','ci_conclusion',
         'source_hash','package_sha256','manifest_sha256'}and
         type(git['merged_main_sha'])is str and re.fullmatch('[0-9a-f]{40}',git['merged_main_sha'])
         and git['tag_target_sha']==git['merged_main_sha']and type(git['tag_name'])is str
         and re.fullmatch('[A-Za-z0-9][A-Za-z0-9._/-]{1,127}',git['tag_name'])
         and git['ci_conclusion']=='success'and git['source_hash']==NEW_TUPLE['source_hash']
         and git['package_sha256']==NEW_TUPLE['package_hash']and git['manifest_sha256']==NEW_TUPLE['manifest_sha256'],
         'ACTUAL_FINAL213_CI_MERGE_TAG_REQUIRED')
    return a,digest


def canonical197(base):
    original=original_module(base);connection=original.connect_readonly()
    try:state=original.snapshot(connection)
    finally:connection.close()
    original.task_latest_result=lambda task_id,task=None:state['result']if task_id==original.TASK197 else{}
    binding=original.self_update_activation_binding(state['task'])
    need(type(binding)is dict and set(binding)==set(OLD_BINDING)|{'source_result_details_hash'}
         and all(binding.get(k)==v for k,v in OLD_BINDING.items()),'ORIGINAL197_ACCEPTED_FULL_BINDING')
    timestamp=state['task'].get('activation_result_received_at')
    need(type(timestamp)is str and datetime.fromisoformat(timestamp.replace('Z','+00:00')).tzinfo is not None,
         'ORIGINAL_RECEIPT_TIME_UNKNOWN')
    return binding,timestamp


def accepted197(base,expected):
    binding,timestamp=canonical197(base)
    need(strict_equal(binding,expected),'APPROVAL_ACCEPTED197_BINDING')
    return binding,timestamp


def run(module,arguments):
    need(os.geteuid()==0,'ROOT_ONLY_FIXED_CASE')
    directory=module.BASE.lstat()
    need(module.BASE.resolve(strict=True)==module.BASE and stat.S_ISDIR(directory.st_mode)
         and directory.st_uid==0 and stat.S_IMODE(directory.st_mode)==0o700,'PUBLISHER_DIR_ROOT0700')
    need(CLAIM_LOCK.resolve(strict=True)==CLAIM_LOCK,'ORIGINAL_CLAIM_LOCK_ALIAS')
    # Corrective-only use of the existing claim lock. Normal publisher's two
    # locks and transaction body are unchanged. No task or lock is created.
    with CLAIM_LOCK.open('rb')as handle:
        fcntl.flock(handle,fcntl.LOCK_SH|fcntl.LOCK_NB)
        a,digest=approval(module)
        baseline,stamp=accepted197(module.BASE,a['accepted197_binding'])
        original_fresh,original_review=module.fresh,module.review_binding
        def corrective_fresh(expected_generation=None):
            current,current_sha=approval(module,digest)
            binding,oldstamp=accepted197(module.BASE,current['accepted197_binding'])
            need(expected_generation is None or expected_generation==binding['previous_worker_generation'],
                 'HISTORICAL197_GENERATION_CHANGED')
            api_control();task_clearance(False)
            # These are historical receipt fields, explicitly labelled by the
            # immutable transaction binding below; no fresh HB is synthesized.
            return {'runtime_instance_id':binding['previous_worker_generation'],'timestamp':oldstamp}
        def corrective_review(review_sha256):
            value=original_review(review_sha256)
            approval(module,digest)
            return dict(value,corrective_approval_sha256=digest,
                corrective_basis='Root_Main_approved_actual212_Source_failure_no_fresh_HB',
                baseline_fields_kind='HISTORICAL197_ACCEPTED_RECEIPT_NOT_HEARTBEAT',
                worker_fresh_heartbeat_asserted=False)
        module.fresh,module.review_binding=corrective_fresh,corrective_review
        try:return module.main(arguments)
        finally:module.fresh,module.review_binding=original_fresh,original_review


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Fixed public read-only preparation; no approval or publication.')
    parser.add_argument('--preflight',action='store_true',required=True)
    parser.parse_args()
    need(os.geteuid()==0,'ROOT_ONLY_PUBLIC_RO')
    binding,stamp=canonical197(Path(__file__).absolute().parent)
    mode=api_control();selector=task_clearance(mode)
    print(json.dumps({'schema':'fixed_dead212_corrective213_public_preflight_v1',
      'read_only_not_approval':True,'original197_accepted_binding':binding,'historical_receipt_timestamp':stamp,
      'api_source_sha256':API_PIN['sha256'],'api_pid':API_PID,'api_start_ticks':API_START_TICKS,
      'read_legacy_tasks':mode,'canonical_EOF_selector_sha256':selector,
      'public_preflight_not_a_future_writer_fence':True,'Root_ledger_or_package_write':False},sort_keys=True))
