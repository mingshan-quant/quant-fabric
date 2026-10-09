"""Read-only service observation into an own durable window journal; never starts it."""
import argparse,json,os
from pathlib import Path
import maintenance_window as w
def generation_observation(exe,expected_exe):
    match=exe==expected_exe and not exe.endswith(' (deleted)')
    return {'exe':exe,'expected_exe':expected_exe,'interpreter_path_match':match,
            'generation_match':None if match else False,
            'generation_status':'NOT_PROVEN_BY_PATH_ONLY' if match else 'INTERPRETER_GENERATION_MISMATCH',
            'service_namespace_source_verified':False}
def main():
    p=argparse.ArgumentParser();p.add_argument('--journal',type=Path,required=True);a=p.parse_args();path=a.journal.resolve()
    if not path.is_relative_to(w.B/'window-runs') or a.journal.is_symlink():raise RuntimeError('OWN_WINDOW_JOURNAL_ONLY')
    out=json.loads(path.read_text())
    if out.get('entry_sha256')!=w.digest(Path(w.__file__)):raise RuntimeError('ENTRY_IDENTITY_DRIFT')
    if Path('/proc',str(out['entry_pid'])).exists():raise RuntimeError('WINDOW_OWNER_STILL_ACTIVE')
    driver=out.get('driver_journal',{});jp=Path(driver['path'])
    if jp!=w.B/'production-transaction-R2/journal.json' or w.digest(jp)!=driver['sha256']:raise RuntimeError('DRIVER_JOURNAL_CHANGED_RECONCILE_FIRST')
    j=json.loads(jp.read_text());phase=j['phase']
    if phase=='COMMITTED_SERVICE_STILL_STOPPED':
        expected=Path(j['candidate']['source']);expected_exe=j['candidate']['python_resolved']
    elif phase=='RESTORED_SERVICE_STILL_STOPPED':
        expected=Path(j['baseline']['pointer']);expected_exe=str((expected/'venv/bin/python').resolve())
    else:raise RuntimeError('NO_COMMITTED_OR_RESTORED_GENERATION')
    if (w.ROOT/'06_services/hermes/hermes-agent').resolve()!=expected:raise RuntimeError('STARTED_POINTER_GENERATION_DRIFT')
    row=dict(line.split('=',1) for line in w.readcmd(['systemctl','show',w.UNITS[0],'-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestampMonotonic']).splitlines())
    pid=int(row['MainPID'])
    if row['ActiveState']!='active' or pid<=0 or not Path('/proc',str(pid)).exists():raise RuntimeError('SERVICE_NOT_STARTED')
    row.update(generation_observation(os.readlink('/proc/'+str(pid)+'/exe'),expected_exe));row['expected_generation']=str(expected)
    out['service_observation']=row;out['services_started_observed']=True
    out['business_health_verified']=False;out['restart_stability_verified']=False;out['whole_upgrade_accepted']=False
    event='SERVICE_STARTED_OBSERVED_GENERATION_MISMATCH' if row['generation_match'] is False else 'SERVICE_STARTED_OBSERVED_GENERATION_NOT_PROVEN'
    w.durable_receipt(path,out,event);print(json.dumps(row))
if __name__=='__main__':main()
