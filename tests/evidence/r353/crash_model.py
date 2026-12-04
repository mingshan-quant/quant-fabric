"""Synthetic crash-point model; independent of production and all financial I/O."""
import hashlib,json,os,resource,signal,sqlite3,subprocess,sys,tempfile,time
from pathlib import Path
PIN=hashlib.sha256(b'synthetic-run|synthetic-market|hour-216').hexdigest()

def database(root):
    db=sqlite3.connect(str(root/'witness.db'));db.execute('PRAGMA synchronous=FULL')
    db.execute('CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, state TEXT NOT NULL, evidence TEXT, decision TEXT)')
    db.commit();return db

def wait():
    print('READY',flush=True)
    while True:signal.pause()

def child(mode,stage,root):
    if mode=='memory': wait()
    db=database(root)
    if stage=='before':wait()
    if mode=='posthoc':
        with db:db.execute('INSERT INTO t VALUES (1,?,?,?)',('COMMITTED',PIN,'DECISION'))
        if stage in ('armed','inside'):wait()
        with db:db.execute('UPDATE t SET state=? WHERE id=1',('QUARANTINE',))
    elif mode=='prearm':
        with db:db.execute('INSERT INTO t VALUES (1,?,?,?)',('PENDING',None,None))
        if stage=='armed':wait()
        if stage=='conflict':
            with db:db.execute('UPDATE t SET state=? WHERE id=1',('QUARANTINE',))
        else:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE t SET state=?, evidence=?, decision=? WHERE id=1',('COMMITTED',PIN,'DECISION'))
            if stage=='inside':wait()
            db.commit()
    wait()

def read(mode,root,current):
    if mode=='memory':return 'CLEAR_UNSAFE'
    try:
        db=sqlite3.connect('file:'+str(root/'witness.db')+'?mode=ro',uri=True)
        try:row=db.execute('SELECT state,evidence,decision FROM t WHERE id=1').fetchone()
        finally:db.close()
        if row is None:return 'UNKNOWN'
        state,evidence,decision=row
        if state=='PENDING' and evidence is None and decision is None:return 'UNKNOWN'
        if state=='QUARANTINE' and decision is None:return 'QUARANTINE'
        if state=='COMMITTED' and decision=='DECISION':
            return 'REUSE' if evidence==current else 'EVIDENCE_MISMATCH'
        return 'INVALID_UNKNOWN'
    except (sqlite3.Error,OSError):return 'UNKNOWN'

def main():
    if len(sys.argv)>1:
        child(sys.argv[1],sys.argv[2],Path(sys.argv[3]));return
    t=time.monotonic();out={}
    with tempfile.TemporaryDirectory(prefix='qf-r353-') as temp:
        base=Path(temp)
        for mode in ('memory','posthoc','prearm'):
            start=time.monotonic();cpu0=resource.getrusage(resource.RUSAGE_CHILDREN);rows={}
            for stage in ('before','armed','inside','after','conflict'):
                root=base/(mode+'-'+stage);root.mkdir()
                proc=subprocess.Popen([sys.executable,__file__,mode,stage,str(root)],stdout=subprocess.PIPE,text=True)
                assert proc.stdout.readline().strip()=='READY'
                os.kill(proc.pid,signal.SIGKILL);proc.wait();assert proc.returncode==-signal.SIGKILL
                rows[stage]={'same':read(mode,root,PIN),'changed':read(mode,root,'different')}
            cpu1=resource.getrusage(resource.RUSAGE_CHILDREN)
            out[mode]={'stages':rows,'wall_s':round(time.monotonic()-start,6),
              'child_cpu_s':round(cpu1.ru_utime+cpu1.ru_stime-cpu0.ru_utime-cpu0.ru_stime,6),
              'child_rss_cumulative':cpu1.ru_maxrss}
    assert out['prearm']['stages']['before']['same']=='UNKNOWN'
    assert out['prearm']['stages']['armed']['same']=='UNKNOWN'
    assert out['prearm']['stages']['inside']['same']=='UNKNOWN'
    assert out['prearm']['stages']['after']=={'same':'REUSE','changed':'EVIDENCE_MISMATCH'}
    assert out['prearm']['stages']['conflict']['same']=='QUARANTINE'
    assert out['posthoc']['stages']['armed']['same']=='REUSE'
    print(json.dumps({'groups':out,'wall_s':round(time.monotonic()-t,6),
      'parent_peak_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
if __name__=='__main__':main()
