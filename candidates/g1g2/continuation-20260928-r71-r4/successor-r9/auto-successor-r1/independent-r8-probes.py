import ast, hashlib, io, json
from pathlib import Path, PurePosixPath
from contextlib import redirect_stderr
from types import SimpleNamespace
source=Path('.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/finite-migration-r8/deploy_accepted.py')
tree=ast.parse(source.read_bytes())
selected={'require_receiver_quiescence','recover_after_failure','restore_files','encoded','sha'}
functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in selected]
files={}
class V:
    def __init__(self,p):self.p=PurePosixPath(p)
    def __truediv__(self,p):return V(self.p/p)
    def __str__(self):return str(self.p)
    def __hash__(self):return hash(self.p)
    def __eq__(self,p):return isinstance(p,V) and self.p==p.p
    def relative_to(self,p):return self.p.relative_to(p.p)
    @property
    def parent(self):return V(self.p.parent)
    def exists(self):return str(self) in files
    def unlink(self,missing_ok=False):files.pop(str(self),None)
    def rglob(self,pattern):return [V(k) for k in files if k.startswith(str(self)+'/') and k.endswith('/launch-intent.json')]
root=V('/virtual/root');out=root/'review';calls=[]
def raw(p):return files[str(p)]
def atomic(p,data,mode=0o644):calls.append('atomic:'+str(p));files[str(p)]=data
ns={'ROOT':root,'OUT':out,'Path':PurePosixPath,'json':json,'hashlib':hashlib,'raw':raw,'atomic':atomic,'time':SimpleNamespace(time_ns=lambda:1234),'sys':SimpleNamespace(stderr=io.StringIO()),'SERVICES':('a','b','c'),'command':lambda *a,**kw:''}
exec(compile(ast.Module(body=functions,type_ignores=[]),str(source),'exec'),ns)
history=[]
for i in range(6):
    ip=root/f'state/{i}/launch-intent.json'
    # Use the exact state namespace traversed by the candidate.
    ip=root/f'09_configs/research_settlement_receiver_state/event/repairs/{i}/native-attempts/acceptor/launch-intent.json'
    rp=root/f'captures/{i}/receipt.json'
    intent={'unit':f'qf-native-old-{i}','authorization_ref':f'original:{i}','status':'UNKNOWN_RETAINED'}
    receipt={'schema':'native-run/v1','binding':{'run_id':f'old-{i}','authorization_ref':f'original:{i}'},'execution':{'origin':'observed_process','raw_complete':True,'reason':'exited','native_exit_code':1}}
    files[str(ip)]=json.dumps(intent).encode();files[str(rp)]=json.dumps(receipt).encode()
    history.append({'intent':{'path':str(ip.relative_to(root)),'sha256':ns['sha'](raw(ip))},'receipt':{'path':str(rp.relative_to(root)),'sha256':ns['sha'](raw(rp))}})
files[str(out/'native-quiescence-history.json')]=json.dumps({'schema_version':'observed_native_terminal_binding_v1','attempts':history}).encode()
baseline=dict(files)
ns['require_receiver_quiescence']();assert files==baseline
print('PASS six terminal exit1 intents accepted as process completion; all bytes/statuses unchanged')
for missing in (1,6):
    files.clear();files.update(baseline)
    for row in history[:missing]:del files[str(root/row['intent']['path'])]
    try:ns['require_receiver_quiescence']()
    except ValueError as e:assert 'new_or_missing_native' in str(e)
    else:raise AssertionError('missing native history accepted')
    print('PASS missing historical native intents rejected:',missing)
files.clear();files.update(baseline)
def run_recovery(label,writes,stop_error=None,restore_error=None,restart_error=None,persist_error=None):
    files.clear();files.update({'/virtual/registry':b'after','/virtual/code':b'new','/virtual/db':b'later DB effects'})
    registry=V('/virtual/registry');code=V('/virtual/code');old={code:(b'old',0o640)};calls.clear()
    def stop():
        calls.append('stop')
        if stop_error:raise stop_error
    actual_restore=ns['restore_files']
    def restore(*args):
        calls.append('restore')
        if restore_error:raise restore_error
        return actual_restore(*args)
    def cmd(*args):
        calls.append(' '.join(args))
        if restart_error and 'start' in args:raise restart_error
        return ''
    def write(p,data,mode=0o644):
        if persist_error and str(p).startswith(str(out)+'/rollback-'):raise persist_error
        atomic(p,data,mode)
    ns.update(stop_owners=stop,restore_files=restore,command=cmd,atomic=write,healthy=lambda:{'ok':True})
    try:result=ns['recover_after_failure'](old,registry,b'before',b'after',writes,ValueError('ORIGINAL'))
    finally:ns['restore_files']=actual_restore
    assert 'ORIGINAL' in result['original_error'] and result['database_restored'] is False and files['/virtual/db']==b'later DB effects'
    if stop_error:
        assert 'restore' not in calls and not any('systemctl' in c for c in calls)
        assert 'stop' in result['recovery_errors'] and result['status']=='RECOVERY_REQUIRED'
    if restore_error:
        assert not any('systemctl' in c for c in calls) and 'restore' in result['recovery_errors']
    if restart_error:assert result['status']=='RECOVERY_REQUIRED' and 'restart_or_health' in result['recovery_errors']
    if persist_error:assert 'receipt_persistence_error' in result
    if not any((stop_error,restore_error,restart_error,persist_error)):
        assert result['status']=='AFFECTED_CODE_AND_OWNERS_RESTORED' and files['/virtual/code']==b'old' and files['/virtual/registry']==b'before'
    print('PASS',label,result['status'])
run_recovery('stop failure before writes',False,stop_error=TimeoutError('STOP'))
run_recovery('stop failure after writes',True,stop_error=TimeoutError('STOP'))
run_recovery('CAS restore conflict blocks restart',True,restore_error=RuntimeError('CAS conflict'))
run_recovery('restart exception recorded',True,restart_error=TimeoutError('START'))
run_recovery('receipt failure retains original and stop errors',True,stop_error=TimeoutError('STOP'),persist_error=OSError('DISK'))
run_recovery('affected-code recovery leaves DB untouched',True)
print('9 independent in-memory probes passed; no system commands or filesystem writes')
