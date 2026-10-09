"""Fixed call/return seam for the existing mapped program controller.

One synchronous child, no daemon, task dispatch, fallback or receipt-only success.
OS process/network/filesystem protection is supplied by Main's qualified launcher.
"""
import hashlib
import importlib.util
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import time

ROOT=Path('/opt/quant-fabric')
DEST=ROOT/'04_reports/freqtrade-upgrade-capacity-20261007/cost-program-seam-r1'
CHILD_SHA='8182146b73769a705beff6192520ecfb4f1cee17912ff18fde946219fc57277d'


def need(ok,why):
    if not ok:raise ValueError('cost_program_bridge:'+why)


def load_child():
    path=DEST/'cost_program_child.py'
    need(path.resolve(strict=True)==path,'child_path')
    raw=path.read_bytes();need(hashlib.sha256(raw).hexdigest()==CHILD_SHA,'child_pin')
    spec=importlib.util.spec_from_file_location('fixed_cost_program_protocol',path)
    module=importlib.util.module_from_spec(spec);exec(compile(raw,str(path),'exec'),module.__dict__)
    return module


def execute(program_id,timeout):
    # Fixed script, exact argument shape, no shell/module selector/task-supplied argv.
    # The trusted script emits <=16KiB and never dumps original reports or secrets.
    command=[sys.executable,'-I','-B',str(DEST/'cost_program_child.py'),'--program-results',program_id]
    p=subprocess.Popen(command,cwd=DEST,env={'LANG':'C.UTF-8','LC_ALL':'C.UTF-8'},
        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False)
    try:
        output,error=p.communicate(timeout=timeout)
        need(p.returncode==0 and len(output)<=16384 and len(error)==0,'actual_child_return')
        return output
    except BaseException as first:
        try:
            cleanup(p)
        except BaseException as secondary:
            first.secondary_cleanup_type=type(secondary).__name__
        raise


def cleanup(p):
        if p.poll() is None:
            p.terminate()
            try:p.communicate(timeout=3)
            except BaseException:
                if p.poll() is None:p.kill()
                p.wait(timeout=3)


def program_results(program,tasks,root,*,deadline_monotonic=None):
    need(Path(root)==ROOT and Path(root).resolve(strict=True)==ROOT,'fixed_root')
    need(type(program) is dict and type(tasks) is list and len(tasks)<=1000,'original_program_rows')
    need(program.get('execution_task_type')!='research_paired_calibration','paired_route_unchanged')
    protocol=load_child()
    selector=program.get('program_id');need(type(selector) is str,'program_selector')
    timeout=15 if deadline_monotonic is None else min(15,deadline_monotonic-time.monotonic())
    need(timeout>0,'remaining_deadline')
    pin_state=lambda p:(p.stat().st_dev,p.stat().st_ino,p.stat().st_mtime_ns,p.stat().st_ctime_ns,p.stat().st_size)
    child_state=pin_state(DEST/'cost_program_child.py')
    output=execute(selector,timeout) # Consume the actual return; COMPLETE on disk alone never suffices.
    need(pin_state(DEST/'cost_program_child.py')==child_state,'child_source_changed')
    returned=protocol.decode(output)
    need(set(returned)=={'schema','state','program_id','report_path','report_sha256','report_size_bytes',
        'financial_status','dispatch','formal_acceptance'} and returned['schema']=='qf_cost_program_child_return_v1'
        and returned['state']=='DURABLY_RECEIVED_NOT_ACCEPTED' and returned['program_id']==selector
        and returned['financial_status']=='HELD' and returned['dispatch'] is False
        and returned['formal_acceptance'] is False,'return_contract')
    rel=PurePosixPath(returned['report_path'])
    need(not rel.is_absolute() and len(rel.parts)==4 and rel.parts[:2]==('14_ledgers','cost_program_received_v1')
        and len(rel.parts[2])==64 and all(c in '0123456789abcdef' for c in rel.parts[2])
        and rel.parts[3]=='report.json' and str(rel)==returned['report_path'],'receipt_path')
    found=protocol.inspect(ROOT/rel.parent);need(found['state']=='COMMITTED','receipt_unknown_or_partial')
    need(found['sha256']==returned['report_sha256'] and type(returned['report_size_bytes']) is int
        and found['size_bytes']==returned['report_size_bytes'],'actual_return_receipt_binding')
    report=found['report']
    need(report.get('schema')=='qf_cost_program_received_v1' and report.get('program_id')==selector
        and report.get('program_sha256')==protocol.sha(protocol.encoded(program).rstrip(b'\n'))
        and report.get('task_rows_sha256')==protocol.sha(protocol.encoded(tasks).rstrip(b'\n')),'parent_child_snapshot')
    need(report.get('financial_status')=='HELD' and all(report.get(k) is False
        for k in ('formal_acceptance','economic_promotion','runtime_authorization','dispatch')),'no_authority')
    pointer=ROOT/'09_configs/research_programs_v1.json'
    need(protocol.sha(protocol.read(pointer))==report['pointer_sha256'],'pointer_changed_after_return')
    protocol.validate_result(program,tasks,report['runtime_profile'],report['outcomes'],report['references'])
    receipts={}
    for trial,reference in report['references'].items():
        # Bounded state projection; the complete report is retained in the fsynced original snapshot.
        receipts[trial]={k:v for k,v in reference.items() if k!='report'}
        receipts[trial]['durable_cost_report']={'schema':'qf_cost_program_report_reference_v1',
            'path':str(ROOT/rel),'sha256':found['sha256'],'size_bytes':found['size_bytes'],
            'trial_id':trial,'result_id':reference['result_id'],'financial_status':'HELD',
            'scope':'DERIVED_RECOMPUTE_NOT_ACCEPTANCE'}
    final=protocol.inspect(ROOT/rel.parent)
    need(final['state']=='COMMITTED' and final['sha256']==returned['report_sha256']
        and final['size_bytes']==returned['report_size_bytes']
        and protocol.sha(protocol.read(pointer))==report['pointer_sha256'],'late_receipt_or_pointer_changed')
    return report['outcomes'],receipts
