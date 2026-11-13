"""One-time Owner invocation, not an autonomous Main activation command.

--precheck reads exactly the same Mini/Hub sources and originals without signing,
pausing, deployment or financial adoption. No args is the final Owner operation.
"""
from pathlib import Path
import hashlib,json,os,runpy,select,shlex,subprocess,sys,time
OUT=Path(__file__).resolve().parent
PINS={'R187_MINI_OWNER_SWITCH_DRAFT.py': '3a20ea8eda2a5b54f2da1028d1776bc61fdd8792c565f42a8a1ea52e7a6c96d0', 'R187_ORIGINAL_FORWARD_RECEIPT_READ.py': '9c510879f8bd5c8b811a207088d7a1b6fbee7a8f4f5f1264b9c3289c8b49473a'}
HUB_DRIVER_SHA256='f2824659d5bb70b70dcada62227d97a4b6e84bd729d5e6293311d4f893cad634'
SOURCE='df6a8593828941eb58a8693c9ca04b83b562b893'
WORK='/var/lib/quant-fabric-r51-engineering/candidates/r187-owner-coordinated-df6a8593'
OLD_RUN='live-8dca95d18e72df5902097e1eaaa79ef8'
MODEL_CONFIG_SHA256='0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71'
REMOTE=WORK+'/R187_OWNER_HUB_COORDINATE.py'
SSH=['/usr/bin/ssh','-F','/Users/macmini/.config/quant-fabric/ssh_config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','qf-hub-root']
sha=lambda b:hashlib.sha256(b).hexdigest()

def original(name):
    p=OUT/name;raw=p.read_bytes()
    if sha(raw)!=PINS[name]:raise RuntimeError('FIXED_LOCAL_SOURCE_CHANGED:'+name)
    return runpy.run_path(str(p),run_name='r187_owner_import')

def remote_argv(mode):
    if len(HUB_DRIVER_SHA256)!=64:raise RuntimeError('ROOT_DRIVER_UNBOUND_NOT_READY')
    if mode not in ('--precheck','--adopt'):raise RuntimeError('FIXED_MODE_ONLY')
    code='import pathlib,hashlib,runpy,sys;p='+repr(REMOTE)+';assert hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()=='+repr(HUB_DRIVER_SHA256)+';sys.argv=[p,'+repr(mode)+'];runpy.run_path(p,run_name="__main__")'
    return SSH+['/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(code)]

def record(name,body):
    p=OUT/name;raw=(json.dumps(body,ensure_ascii=False,sort_keys=True)+chr(10)).encode()
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(OUT,os.O_RDONLY);os.fsync(fd);os.close(fd)

def precheck():
    mini=original('R187_MINI_OWNER_SWITCH_DRAFT.py');pub=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    m=mini['mini_preflight']()
    if m['state']!='READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED':raise RuntimeError('MINI_READONLY_PREFLIGHT_BLOCKED:'+m['state'])
    r=subprocess.run(remote_argv('--precheck'),capture_output=True,timeout=60)
    if r.returncode:raise RuntimeError('HUB_READONLY_PRECHECK_FAILED:'+r.stderr.decode('utf-8','replace'))
    h=json.loads(r.stdout)
    if h['state']!='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION':raise RuntimeError('HUB_PREFLIGHT_STATE')
    model_raw=(OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
    if sha(model_raw)!=MODEL_CONFIG_SHA256:raise RuntimeError('FIXED_MODEL_CONFIG_CHANGED')
    model=json.loads(model_raw)['qf_freqai'];policy=h['target_policy']
    if (policy['algorithm']!='FORECAST_HORIZON_EXPOSURE_V1' or
        policy['horizon_minutes']!=model['trade_horizon'] or
        policy['prediction_column']!=f"&-return_{model['trade_horizon']}m"):
        raise RuntimeError('MODEL_AND_TARGET_POLICY_MISMATCH')
    m['target_model_sha256']=MODEL_CONFIG_SHA256
    before=pub['read_original_forward_rows'](m['old_container_id'],[])
    return {'state':'SAME_ENVIRONMENT_BOTH_NODES_READONLY_PREFLIGHT_PASSED','mini':m,'hub':h,
        'target_policy':policy,'model_config_sha256':MODEL_CONFIG_SHA256,'forward_outbox_before':before}

def adopt():
    if (OUT/'OWNER_R187_COORDINATED_INTENT.json').exists():raise RuntimeError('PRIOR_OWNER_INTENT_INSPECT_NO_REPLAY')
    check=precheck();record('OWNER_R187_COORDINATED_INTENT.json',check)
    mini=original('R187_MINI_OWNER_SWITCH_DRAFT.py');pub=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    frames=OUT/'OWNER_R187_COORDINATED_PHASES.jsonl'
    def emit(line):
        raw=(line+chr(10)).encode()
        fd=os.open(frames,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'ab')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    phase='HUB_HOLD_REQUESTED';process=None
    try:
        with (OUT/'OWNER_R187_HUB_COORDINATE.stderr').open('xb')as errorlog:
            process=subprocess.Popen(remote_argv('--adopt'),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=errorlog)
            # The original hold may use stop=120s and API=180s; do not cut
            # the engineering session off before those bounded steps finish.
            raw=bytearray();until=time.monotonic()+600
            while not raw.endswith(bytes([10])):
                remaining=until-time.monotonic()
                if remaining<=0:raise RuntimeError('HUB_HOLD_OUTPUT_UNKNOWN_INSPECT')
                readable,_,_=select.select([process.stdout],[],[],remaining)
                if not readable:raise RuntimeError('HUB_HOLD_OUTPUT_UNKNOWN_INSPECT')
                chunk=os.read(process.stdout.fileno(),min(4096,200001-len(raw)))
                if not chunk:raise RuntimeError('HUB_HOLD_EOF_INSPECT')
                raw.extend(chunk)
                if len(raw)>200000:raise RuntimeError('HUB_HOLD_OUTPUT_BOUND')
            raw=bytes(raw)
            if not raw.endswith(bytes([10]))or len(raw)>200000:raise RuntimeError('HUB_HOLD_OUTPUT_BOUND')
            hold=json.loads(raw)
            if (hold['state']!='HUB_HELD_READY_FOR_MINI' or hold['source_commit']!=SOURCE or hold['old_run_id']!=OLD_RUN
                or not all(hold[k]is True for k in ['parent_stopped','child_managing','entries_closed','start_fence_armed','api_candidate_loaded'])):
                raise RuntimeError('HUB_HOLD_NOT_CONFIRMED_INSPECT')
            phase='HUB_HOLD_CONFIRMED';emit(raw.decode().rstrip())
            result=mini['mini_switch'](check['mini'],hub_paused_original=raw,confirmed_hub_pause_sha256=sha(raw),emit=emit)
            phase='MINI_SWITCHED_WAIT_ORIGINAL_RECEIPT'
            before=[r['digest']for r in check['forward_outbox_before']['rows']]
            receipt=pub['wait_original_unique_receipt'](result['new_container_id'],before)
            record('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json',receipt)
            packet={k:receipt[k]for k in ['digest','receipt_id','archive_sha256','expires_at']}
            process.stdin.write((json.dumps(packet)+chr(10)).encode());process.stdin.flush();process.stdin.close();process.stdin=None
            phase='EXACT_PACKAGE_HUB_PREPARE_COMMIT_REQUESTED'
            answer,_=process.communicate(timeout=900)
            emit(answer.decode('utf-8','replace').rstrip())
            if process.returncode:raise RuntimeError('HUB_FINAL_RESULT_UNKNOWN_INSPECT')
            loaded=json.loads(answer)
            if loaded['state']!='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM':raise RuntimeError('NEW_LOAD_NOT_CONFIRMED')
            record('OWNER_R187_COORDINATED_RESULT.json',loaded);print(json.dumps(loaded,ensure_ascii=False))
    except BaseException as error:
        emit(json.dumps({'state':'UNKNOWN_INSPECT_NO_REPLAY','last_phase':phase,'error':type(error).__name__+':'+str(error)},ensure_ascii=False))
        if process is not None and process.poll()is None:
            # Close the one engineering session; the original durable Hub fence
            # handles interruption. Never restart R150 or undo account state here.
            process.terminate()
        raise

if __name__=='__main__':
    if sys.argv[1:]==['--precheck']:print(json.dumps(precheck(),ensure_ascii=False))
    elif not sys.argv[1:]:adopt()
    else:raise SystemExit('Use --precheck for readonly; no args is the explicit Owner adoption.')
