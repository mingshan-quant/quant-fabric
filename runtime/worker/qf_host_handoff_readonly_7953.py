"""Fixed old7953 archive/control observation; no control or scheduler mutation."""
import base64
from datetime import datetime,timezone
import json
import os
from pathlib import Path,PureWindowsPath
import re
import stat
import subprocess
import time
import qf_host_handoff as h
import qf_system_executable_custody as system_executable

CONTRACT='worker_host_handoff_readonly_7953_v1'
NONCE='7d267ce78a4d9647c5f959b920b53ea0'
OLD_TASK='qf-host-handoff-'+NONCE+'-prepare'
TASK='qf-host-handoff-'+NONCE+'-readonly7953-r1'
ADMIT_UNTIL=1792018011
OLD_SOURCE='0ccdf126e57bc970ffedab261ce4efd7e3c85fb1cdf04ba97b0b876828268cad'
OLD_PACKAGE='8f404d0b74ba55645c4aa5dae96ea1615a557f078b963c56ec4fd6b00c18bdfa'
FRAME_SHA='f55fde6e8f084bbb1526b8da715e000ad7bff9405978a0289c5fb94597acf2fa'

# No argv, config, task XML or arbitrary PID/path is returned or accepted.
PS=r'''
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
if([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne 'S-1-5-18'){throw 'SYSTEM_required'}
function Hash([string]$s){$h=[Security.Cryptography.SHA256]::Create();try{return ([BitConverter]::ToString($h.ComputeHash([Text.Encoding]::UTF8.GetBytes($s)))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}}
$service=New-Object -ComObject Schedule.Service
$service.Connect();$folder=$service.GetFolder('\');$task=$null
try{$task=$folder.GetTask('QuantFabric HostHandoff local-01 7d267ce78a4d9647c5f959b920b53ea0')}catch{
 $e=$_.Exception;while($e.InnerException){$e=$e.InnerException}
 if($e.HResult -ne -2147024894){throw 'registration_query_unknown'}
}
$reg=@{status='ABSENT';instance_count=0}
if($null -ne $task){$xml=[string]$task.Xml;if([Text.Encoding]::UTF8.GetByteCount($xml) -gt 65536){throw 'task_xml_bound'}
 $n=@($task.GetInstances(0)).Count;if($n -gt 8){throw 'task_instance_bound'}
 $reg=@{status='PRESENT';instance_count=$n;enabled=[bool]$task.Enabled;state=[int]$task.State;definition_sha256=(Hash $xml)}
}
$p=$null;$number=[uint32]__HELPER_PID__
if($number -gt 0){
 $r=@(Get-CimInstance Win32_Process -Filter ('ProcessId='+$number) -Property ProcessId,CreationDate,ExecutablePath -OperationTimeoutSec 3)
 if($r.Count -gt 1){throw 'helper_query_non_unique'}
 if($r.Count -eq 0){$p=@{status='MISSING';pid=$number}}else{
  $owner=Invoke-CimMethod -InputObject $r[0] -MethodName GetOwnerSid -OperationTimeoutSec 3
  if($owner.ReturnValue -ne 0){throw 'helper_owner_unknown'}
  $p=@{status='PRESENT';pid=$number;created_100ns=[string]([datetime]$r[0].CreationDate).ToUniversalTime().ToFileTimeUtc();
    owner_SYSTEM=($owner.Sid -eq 'S-1-5-18');image_path_sha256=(Hash ([string]$r[0].ExecutablePath))}
 }
}
@{registration=$reg;helper=$p}|ConvertTo-Json -Depth 4 -Compress
'''


def code(error):
    value=str(error) if isinstance(error,ValueError) else ''
    return value if value in {'hardlink_path','reparse_path','read_changed','read_bound','duplicate_key',
        'OLD_INTENT_IDENTITY','OLD_PHASE_CHAIN','ARCHIVE_SCOPE','ARCHIVE_NON_UNIQUE','ARCHIVE_SCAN_BOUND',
        'OLD_MODULE_SOURCE','OLD_MODULE_PATH','DIAGNOSTIC_BOUND','BOOKEND_CHANGED'} else 'FIXED_READ_OR_NATIVE_UNKNOWN'


def archive_projection(value,frame_pins,old_release,read):
    h.require(type(value) is dict and set(value)=={'task_id','error','traceback','timestamp'}
        and value['task_id']==OLD_TASK and type(value['traceback']) is str
        and len(value['traceback'])<=131072,'ARCHIVE_SCOPE')
    frames=[];hints=[];unqualified=0
    entries=[line for line in value['traceback'].splitlines() if re.match(r'^\s*File(?:\s|$)',line)]
    h.require(0<len(entries)<=32,'ARCHIVE_SCOPE')
    checked={}
    for entry in entries:
        match=re.fullmatch(r'\s*File "([^"\r\n]{1,1024})", line ([0-9]{1,6}), in ([A-Za-z_][A-Za-z_0-9]*)\s*',entry)
        if match is None:
            unqualified+=1;continue
        raw_path,number,function=match.groups()
        filename=PureWindowsPath(raw_path).name;pin=frame_pins['modules'].get(filename)
        if pin is None:unqualified+=1;continue
        expected=old_release/filename
        if PureWindowsPath(raw_path)!=PureWindowsPath(str(expected)):
            unqualified+=1;continue
        if filename not in checked:
            source=read(expected,1048576);h.require(h.sha(source)==pin['source_sha256'],'OLD_MODULE_SOURCE')
            checked[filename]=source.decode().splitlines()
        line=int(number)
        if not any(f['name']==function and f['start']<=line<=f['end'] for f in pin['functions']):
            unqualified+=1;continue
        h.require(0<line<=len(checked[filename]),'ARCHIVE_SCOPE')
        source_line_sha=h.sha(checked[filename][line-1].strip().encode())
        frames.append(dict(module=filename,function=function,line=line,source_sha256=pin['source_sha256'],source_line_sha256=source_line_sha))
        hint=pin['hints'].get(str(line))
        if hint and source_line_sha==hint['line_sha256']:hints.append(hint['kind'])
    guard=value['error'] if value['error'] in ('hardlink_path','reparse_path') else 'OTHER_NOT_EXPORTED'
    tail=[f['function'] for f in frames if f['module']=='qf_host_handoff.py']
    causal=(guard=='hardlink_path' and hints==['FIRST_SECURE','SYSTEM_POWERSHELL_PLAIN']
        and tail==['prepare','ps','plain','require'] and unqualified==0)
    return dict(status='ARCHIVED_TEXT_SOURCE_VALIDATED_NOT_PRODUCER_ATTESTED',task_matches=True,
        guard_code=guard,frames=frames,unqualified_frame_count=unqualified,
        failing_object_role='FIXED_SYSTEM_POWERSHELL' if causal else 'UNKNOWN',
        failure_phase='FIRST_SECURE_BEFORE_CHILD' if causal else 'UNKNOWN',
        this_prepare_helper_control_effect='NOT_REACHED_FIRST_SECURE_CHILD' if causal else 'UNKNOWN',
        preexisting_control_objects_or_other_writers='UNKNOWN_REQUIRES_STATE_OBSERVATION',raw_traceback_or_paths_exported=False)


def powershell_projection(evidence):
    out={key:evidence.get(key) for key in ('signature','acl_policy','content_read','handles_closed')
        if type(evidence.get(key)) in (str,bool)}
    for key in ('sha256','acl_sha256'):
        value=evidence.get(key)
        if type(value) is str and re.fullmatch('[0-9a-f]{64}',value):out[key]=value
    identity=evidence.get('held_file_identity')
    if identity is None:
        acl=evidence.get('acl_failure') or evidence.get('acl_observation') or {}
        if acl.get('object_role')=='FIXED_EXECUTABLE':identity=acl.get('identity')
    if type(identity) in (list,tuple) and len(identity)==7 and all(type(identity[i]) is int for i in range(5)):
        out.update(volume_serial=format(identity[0],'08x'),file_index=format(identity[1],'08x')+format(identity[2],'08x'),
            bytes=identity[3],link_count=identity[4])
    acl=evidence.get('acl_failure') or evidence.get('acl_observation') or {}
    if acl.get('object_role') in ('FIXED_EXECUTABLE','EXECUTABLE_ANCESTOR','SHARED_ANCESTOR','CATALOG_FILE','CATALOG_ANCESTOR'):
        out['acl_object_role']=acl['object_role']
        if type(acl.get('owner_sid')) is str and re.fullmatch('S-[0-9-]{1,160}',acl['owner_sid']):out['owner_sid']=acl['owner_sid']
    out['qualification']='EXISTING_CUSTODY_OBSERVATION_ONLY_NOT_HANDOFF'
    return out


def observe(worker,task_id,params):
    try:
        h.package()
        binding=h._custody_module_identity()
        h.require(system_executable is h.system_executable,'custody_loaded_module_path')
        result=_observe(worker,task_id,params)
        result['custody_dependency']=binding
        return result
    except Exception as error:
        return dict(schema='fixed_old7953_readonly_observation_v1',status='UNKNOWN',
            phase='ENTRY_OR_FINAL_BOUND',code=code(error),old_task_id=OLD_TASK,old_intent_id=NONCE,
            old_admit_until=ADMIT_UNTIL,owned_helper_control_mutations=0,owned_scheduler_mutations=0,
            ordinary_worker_claim_result_protocol_unchanged=True,cleanup_performed=False,
            new_prepare_authorized=False,automatic_retry=False,original7953_reexecuted=False)


def _observe(worker,task_id,params):
    h.require(os.name=='nt' and worker.node_id=='local-01' and Path(worker.work_dir)==h.WORK,'fixed_native_local01')
    h.require(task_id==TASK and set(params)=={'worker_lifecycle_maintenance','read_only','no_model_call','live_forbidden','deploy_forbidden'}
        and params['worker_lifecycle_maintenance']==CONTRACT
        and all(params[k] is True for k in ('read_only','no_model_call','live_forbidden','deploy_forbidden')),'fixed_readonly_7953_contract')
    h.current_claim(worker,task_id)
    deadline=time.monotonic()+30;used=0;bookends={}
    def read(path,maximum=65536):
        nonlocal used
        h.require(time.monotonic()<deadline,'DIAGNOSTIC_BOUND');raw=h.read(path,maximum);used+=len(raw)
        h.require(used<=3*1048576 and time.monotonic()<deadline,'DIAGNOSTIC_BOUND');return raw
    def fact(path):
        h.plain(path)
        try:info=path.lstat()
        except FileNotFoundError:
            bookends[path]=None
            return dict(status='ABSENT_IN_FIXED_SCOPE')
        h.require(stat.S_ISREG(info.st_mode),'read_bound');raw=read(path)
        bookends[path]=raw
        return dict(status='PRESENT_READ',sha256=h.sha(raw),bytes=len(raw),value=h.decode(raw))
    def public_fact(value):return {key:value[key] for key in ('status','sha256','bytes') if key in value}
    report=dict(schema='fixed_old7953_readonly_observation_v1',old_task_id=OLD_TASK,old_intent_id=NONCE,
        old_admit_until=ADMIT_UNTIL,observed_utc=datetime.now(timezone.utc).isoformat(),archive={},control={},
        PowerShell={},registration={},helper={},owned_helper_control_mutations=0,owned_scheduler_mutations=0,
        ordinary_worker_claim_result_protocol_unchanged=True,OS_internal_audit_or_cache_effects='NOT_MEASURED',
        cleanup_performed=False,automatic_retry=False,new_prepare_authorized=False,original7953_reexecuted=False)
    try:
        directory=Path(worker.immunity.error_archive_dir)
        h.require(directory==h.WORK/'error_archive','ARCHIVE_SCOPE');h.plain(directory)
        pattern=re.compile(r'error_[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}-[0-9]{2}-[0-9]{2}_'+re.escape(OLD_TASK)+r'\.json')
        matches=[];count=0;before=directory.stat()
        with os.scandir(directory) as entries:
            for entry in entries:
                count+=1;h.require(count<=512 and time.monotonic()<deadline,'ARCHIVE_SCAN_BOUND')
                if pattern.fullmatch(entry.name):matches.append(directory/entry.name)
        h.require(len(matches)==1,'ARCHIVE_NON_UNIQUE')
        raw=read(matches[0],262144)
        frames=read(Path(__file__).parent/'HOST_7953_FRAME_PINS.json',16384);h.require(h.sha(frames)==FRAME_SHA,'OLD_MODULE_SOURCE')
        projected=archive_projection(h.decode(raw),h.decode(frames),h.WORK/'worker_releases/V1.1.23.192',read)
        after=directory.stat();h.require((before.st_dev,before.st_ino,before.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_mtime_ns),'BOOKEND_CHANGED')
        report['archive']=dict(projected,sha256=h.sha(raw),bytes=len(raw))
    except Exception as error:report['archive']=dict(status='UNKNOWN',code=code(error))
    helper_pid=0;helper_created=None
    try:
        root=h.CONTROL/NONCE
        active=fact(h.CONTROL/'active.json');intent=fact(root/'intent.json')
        report['control']['active']=public_fact(active);report['control']['intent']=public_fact(intent)
        if active.get('value') is not None:
            value=active['value'];h.require(set(value)=={'intent_id','intent_sha256'},'OLD_INTENT_IDENTITY')
            report['control']['active']['matches_old_nonce']=value['intent_id']==NONCE
        if intent.get('value') is not None:
            value=h.core().validate_intent(intent['value'])
            h.require(value['intent_id']==NONCE and value['admit_until']==ADMIT_UNTIL
                and value['source_hash']==OLD_SOURCE and value['package_hash']==OLD_PACKAGE,'OLD_INTENT_IDENTITY')
            digest=h.core().digest(value)
            report['control']['intent']['fixed_old_identity_matches']=True
            report['control']['active']['matches_old_intent_hash']=active.get('value',{}).get('intent_sha256')==digest
            previous=None;state=None;gap=False
            for n in range(1,49):
                row=fact(root/('phase-%02d.json'%n))
                if row['status']=='ABSENT_IN_FIXED_SCOPE':gap=True;continue
                envelope=row['value'];state=envelope['state']
                h.require(not gap and envelope['previous_sha256']==previous and state['seq']==n
                    and state['intent_sha256']==digest,'OLD_PHASE_CHAIN');previous=row['sha256']
            if state:
                h.require(all(state.get(k) is None or type(state[k]) is bool for k in ('scheduler_owned','start_attempted')),'OLD_PHASE_CHAIN')
            report['control']['phase']=dict(status='SOURCE_CHAIN_CHECKED_NOT_CONTROL_AUTHORITY' if state else 'NO_PHASE_RECORD',
                phase=state['phase'] if state and state['phase'] in h.core().TERMINAL|h.core().CLAIM_BLOCKING|{'PREPARED','READY','WAIT_CANARY'} else 'UNKNOWN',
                scheduler_owned=state.get('scheduler_owned') if state else None,
                start_attempted=state.get('start_attempted') if state else None)
            heartbeat=fact(root/'heartbeat.json');report['control']['heartbeat']=public_fact(heartbeat)
            if heartbeat.get('value') is not None:
                beat=heartbeat['value'];native=beat['native']
                h.require(beat['intent_sha256']==digest and native['intent_sha256']==digest
                    and native['helper_sha256']=='f3dfe46df424661f646090f094d077e67bd2cf17cfe6abc67d3a946eea625903'
                    and type(native['helper_pid']) is int and 0<native['helper_pid']<=0xffffffff,'OLD_INTENT_IDENTITY')
                h.require(type(native.get('helper_created')) is str and re.fullmatch('[0-9]{1,20}',native['helper_created']),'OLD_INTENT_IDENTITY')
                helper_pid=native['helper_pid'];helper_created=native['helper_created']
        for name in ('prep_ack','prep_settled','canary_request','canary_ack','canary_settled'):
            report['control'][name]=public_fact(fact(root/(name+'.json')))
        report['control']['marker']=public_fact(fact(h.MARKER))
        report['control']['marker_staged']=public_fact(fact(root/'marker.staged'))
    except Exception as error:report['control']['status']='UNKNOWN';report['control']['code']=code(error)
    custody=None
    try:
        h._custody_module_identity()
        custody=system_executable.PowerShellCustody(system_executable.PATH,deadline)
        with custody:
            script=PS.replace('__HELPER_PID__',str(helper_pid));remaining=deadline-time.monotonic()
            h.require(remaining>0,'DIAGNOSTIC_BOUND')
            result=subprocess.run([system_executable.PATH,'-NoProfile','-NonInteractive','-EncodedCommand',
                base64.b64encode(script.encode('utf-16le')).decode('ascii')],stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=min(10,remaining),check=False,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            h._custody_module_identity()
            h.require(result.returncode==0 and len(result.stdout)<=8192,'DIAGNOSTIC_BOUND')
            value=h.decode(result.stdout.decode('utf-8-sig').encode())
            h.require(set(value)=={'registration','helper'},'DIAGNOSTIC_BOUND')
            reg=value['registration'];h.require(reg['status'] in ('ABSENT','PRESENT') and type(reg['instance_count']) is int
                and 0<=reg['instance_count']<=8,'DIAGNOSTIC_BOUND')
            h.require((reg['status']=='ABSENT' and set(reg)=={'status','instance_count'} and reg['instance_count']==0)
                or (reg['status']=='PRESENT' and set(reg)=={'status','instance_count','enabled','state','definition_sha256'}
                and type(reg['enabled']) is bool and type(reg['state']) is int and 0<=reg['state']<=4
                and type(reg['definition_sha256']) is str and re.fullmatch('[0-9a-f]{64}',reg['definition_sha256'])),'DIAGNOSTIC_BOUND')
            report['registration']={k:reg[k] for k in ('status','instance_count','enabled','state','definition_sha256') if k in reg}
            peer=value['helper']
            if peer is None:report['helper']=dict(status='NO_BOUND_PID_NOT_PROCESS_ABSENCE_PROOF')
            else:
                h.require(peer.get('pid')==helper_pid and peer.get('status') in ('MISSING','PRESENT'),'DIAGNOSTIC_BOUND')
                h.require(type(peer['pid']) is int and helper_pid>0 and
                    ((peer['status']=='MISSING' and set(peer)=={'status','pid'}) or
                    (peer['status']=='PRESENT' and set(peer)=={'status','pid','created_100ns','owner_SYSTEM','image_path_sha256'}
                    and type(peer['created_100ns']) is str and re.fullmatch('[0-9]{1,20}',peer['created_100ns'])
                    and type(peer['owner_SYSTEM']) is bool and type(peer['image_path_sha256']) is str
                    and re.fullmatch('[0-9a-f]{64}',peer['image_path_sha256']))),'DIAGNOSTIC_BOUND')
                report['helper']={k:peer[k] for k in ('status','pid','created_100ns','owner_SYSTEM','image_path_sha256') if k in peer}
                report['helper']['creation_matches_old_heartbeat']=peer.get('created_100ns')==helper_created
    except Exception as error:
        report['registration']=dict(status='UNKNOWN',code=code(error));report['helper']=dict(status='UNKNOWN')
    finally:report['PowerShell']=powershell_projection(getattr(custody,'evidence',{}))
    try:
        for path,raw in bookends.items():
            h.require(time.monotonic()<deadline,'DIAGNOSTIC_BOUND')
            if raw is None:
                try:path.lstat()
                except FileNotFoundError:
                    h.require(time.monotonic()<deadline,'DIAGNOSTIC_BOUND')
                    continue
                h.require(False,'BOOKEND_CHANGED')
            h.require(read(path)==raw,'BOOKEND_CHANGED')
        h.require(time.monotonic()<deadline,'DIAGNOSTIC_BOUND')
        report['control']['read_bookends']='UNCHANGED_FOR_PRESENT_AND_ABSENT_FIXED_FILES_NOT_GLOBAL_LOCK'
    except Exception:report['control']['read_bookends']='CHANGED_OR_UNKNOWN';report['new_prepare_authorized']=False
    report['status']=('OBSERVATION_COMPLETE_NOT_HANDOFF_QUALIFICATION'
        if report['archive'].get('status')=='ARCHIVED_TEXT_SOURCE_VALIDATED_NOT_PRODUCER_ATTESTED'
        and report['control'].get('status')!='UNKNOWN'
        and report['control'].get('read_bookends')=='UNCHANGED_FOR_PRESENT_AND_ABSENT_FIXED_FILES_NOT_GLOBAL_LOCK'
        and report['registration'].get('status') in ('ABSENT','PRESENT')
        and report['PowerShell'].get('handles_closed') is True else 'PARTIAL_UNKNOWN')
    encoded=h.enc(report)
    h.require(len(encoded)<=32768 and time.monotonic()<deadline,'DIAGNOSTIC_BOUND')
    return report
