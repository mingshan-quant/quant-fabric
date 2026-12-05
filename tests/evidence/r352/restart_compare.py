"""Synthetic crash comparison; no production access or orders."""
import json, os, resource, signal, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
IDENTITY = {'run':'synthetic-run', 'pair':'SYN/USDT', 'hour':216, 'state':'QUARANTINE'}
PAYLOAD = json.dumps(IDENTITY,sort_keys=True,separators=(',',':')).encode()

def persist(mode, root):
    if mode == 'memory':
        value = PAYLOAD
        assert value == PAYLOAD
    elif mode == 'sqlite':
        db = sqlite3.connect(str(root/'state.db'))
        db.execute('PRAGMA synchronous=FULL')
        db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), body BLOB NOT NULL)')
        with db: db.execute('INSERT OR REPLACE INTO state VALUES (1,?)',(PAYLOAD,))
        db.close()
    elif mode == 'file':
        tmp = root/'new'; dest = root/'state'
        with tmp.open('xb') as f:
            f.write(PAYLOAD); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,dest)
        fd=os.open(str(root),os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)

def read(mode, root):
    if mode == 'memory': return 'CLEAR'
    try:
        if mode == 'file': value=(root/'state').read_bytes()
        else:
            if not (root/'state.db').exists(): return 'MISSING_UNKNOWN'
            db=sqlite3.connect('file:'+str(root/'state.db')+'?mode=ro',uri=True)
            try:
                rows=db.execute('SELECT body FROM state WHERE id=1').fetchall()
                if len(rows)!=1:return 'MISSING_UNKNOWN'
                value=rows[0][0]
            finally: db.close()
        return 'QUARANTINE' if value==PAYLOAD else 'CORRUPT_UNKNOWN'
    except FileNotFoundError: return 'MISSING_UNKNOWN'
    except (sqlite3.Error, OSError): return 'CORRUPT_UNKNOWN'

def child(mode, stage, root):
    if stage == 'after': persist(mode,root)
    print('READY',flush=True)
    while True: signal.pause()

def main():
    if len(sys.argv)>1:
        child(sys.argv[1],sys.argv[2],Path(sys.argv[3]));return
    t=time.monotonic(); cpu=time.process_time(); results={}
    with tempfile.TemporaryDirectory(prefix='qf-r352-') as temp:
        base=Path(temp)
        for mode in ('memory','sqlite','file'):
            mode_t=time.monotonic(); before_children=resource.getrusage(resource.RUSAGE_CHILDREN)
            result={}
            for stage in ('before','after'):
                root=base/(mode+'-'+stage);root.mkdir()
                proc=subprocess.Popen([sys.executable,__file__,mode,stage,str(root)],stdout=subprocess.PIPE,text=True)
                assert proc.stdout.readline().strip()=='READY'
                os.kill(proc.pid,signal.SIGKILL);proc.wait();assert proc.returncode == -signal.SIGKILL
                result[stage]=[read(mode,root),read(mode,root)]
                if stage=='after' and mode!='memory':
                    (root/('state.db' if mode=='sqlite' else 'state')).write_bytes(b'corrupt')
                    result['corrupt']=read(mode,root)
            after_children=resource.getrusage(resource.RUSAGE_CHILDREN)
            result['wall_s']=round(time.monotonic()-mode_t,6)
            result['child_cpu_s']=round(after_children.ru_utime+after_children.ru_stime-before_children.ru_utime-before_children.ru_stime,6)
            result['child_peak_rss_cumulative']=after_children.ru_maxrss
            results[mode]=result
    assert results['memory']['after']==['CLEAR','CLEAR']
    for mode in ('sqlite','file'):
        assert results[mode]['before']==['MISSING_UNKNOWN','MISSING_UNKNOWN']
        assert results[mode]['after']==['QUARANTINE','QUARANTINE']
        assert results[mode]['corrupt']=='CORRUPT_UNKNOWN'
    print(json.dumps({'results':results,'wall_s':round(time.monotonic()-t,6),
      'parent_cpu_s':round(time.process_time()-cpu,6),
      'child_cpu_s':round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,6),
      'parent_peak_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
      'child_peak_rss':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss},sort_keys=True))
if __name__=='__main__':main()
