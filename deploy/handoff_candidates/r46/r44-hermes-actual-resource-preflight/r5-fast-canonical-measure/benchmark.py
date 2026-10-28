"""Local-only tiny/max-row benchmark, no Root or large production DB access."""
from contextlib import closing
from pathlib import Path
import gc,hashlib,importlib.util,json,os,platform,resource,sqlite3,subprocess,sys,tempfile,time

HERE=Path(__file__).resolve().parent;MAX_ROW=8*1024**2;MAX_ENCODED=16*1024**2
CASES=('ascii_max','mixed_unicode_max','mixed_unicode_two_rows','blob_max','control_near_encoded','control_over_encoded','above_sql_limit')

def load(name,path):
    sp=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(sp);sp.loader.exec_module(v);return v

def peak_bytes():
    n=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(n if sys.platform=='darwin' else n*1024)

def worker(method,case,path):
    assert method in ('original','fast') and case in CASES and path.resolve().is_relative_to(HERE)
    original=HERE.parent.parent/'r44-hermes-stream-recovery-candidate/typed_stream.py'
    assert hashlib.sha256(original.read_bytes()).hexdigest()=='1997ff0d36803e4deca74bac2c003d67ef33b450a9bc828b4ec3b8bd422d21f3'
    t=load('benchmark_original_codec',original);f=load('benchmark_bounded_codec',HERE/'fast_codec.py');fast=f.FastLength(t)
    baseline=peak_bytes();started=time.perf_counter();cpu=time.process_time();count=0;size=None;error=None
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as source:
        source.execute('PRAGMA query_only=ON');source.execute('PRAGMA cache_size=-2048');source.execute('PRAGMA mmap_size=0')
        source.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,MAX_ROW)
        try:
            for row in source.execute('SELECT x FROM t'):
                count+=1
                if method=='fast':size=fast.row_length(fast.columns_fixed_bytes(['x']),row)
                else:
                    size=2+t.string_length('x')+1+t.scalar_length(row[0])
                    if size>MAX_ENCODED:raise ValueError('TYPED_ENCODED_ROW_BOUND')
                row=None
        except (ValueError,sqlite3.DataError) as exc:error=type(exc).__name__+':'+str(exc)
    out={'method':method,'case':case,'wall_seconds':time.perf_counter()-started,'cpu_seconds':time.process_time()-cpu,
        'baseline_rss_peak_bytes':baseline,'rss_peak_bytes':peak_bytes(),'encoded_row_bytes':size,'rows_decoded':count,
        'error':error,'sql_limit_bytes':MAX_ROW,'encoded_limit_bytes':MAX_ENCODED,'resource_scope':'LOCAL_PROCESS_RSS_NOT_LINUX_CGROUP'}
    print(json.dumps(out,sort_keys=True))

def seed(path,case):
    n=MAX_ROW-1024
    if case=='ascii_max':value='A'*n
    elif case in('mixed_unicode_max','mixed_unicode_two_rows'):value='A'*(n-4)+'😀'
    elif case=='blob_max':value=b'B'*n
    elif case=='control_near_encoded':value='\x01'*((MAX_ENCODED-1024)//6)
    elif case=='control_over_encoded':value='\x01'*n
    elif case=='above_sql_limit':value=b'Z'*(MAX_ROW+1024)
    with closing(sqlite3.connect(path)) as db:
        db.execute('PRAGMA cache_size=-2048');db.execute('CREATE TABLE t(x)');db.execute('INSERT INTO t VALUES (?)',(value,))
        if case=='mixed_unicode_two_rows':db.execute('INSERT INTO t VALUES (?)',(value,))
        db.commit()
    value=None;gc.collect()

def main():
    results=[]
    with tempfile.TemporaryDirectory(prefix='bench-local-',dir=HERE) as temp:
        for case in CASES:
            path=Path(temp)/(case+'.sqlite3');seed(path,case)
            for method in ('original','fast'):
                r=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).resolve()),'--worker',method,case,str(path)],
                    capture_output=True,timeout=90,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',MALLOC_ARENA_MAX='2'))
                assert r.returncode==0,(case,method,r.stderr.decode()[:200])
                results.append(json.loads(r.stdout))
    speed={}
    for case in CASES:
        a=next(v for v in results if v['case']==case and v['method']=='original')
        b=next(v for v in results if v['case']==case and v['method']=='fast')
        if case in ('control_over_encoded','above_sql_limit'):
            assert a['error'] and b['error']
        else:assert a['error']is None and b['error']is None and a['encoded_row_bytes']==b['encoded_row_bytes']
        if case=='mixed_unicode_two_rows':assert a['rows_decoded']==b['rows_decoded']==2
        assert b['rss_peak_bytes']<=128*1024**2,(case,b)
        speed[case]=a['cpu_seconds']/b['cpu_seconds'] if b['cpu_seconds'] else None
    fast_baseline=max(v['baseline_rss_peak_bytes'] for v in results if v['method']=='fast')
    value={'scope':'OFFLINE_MAX_ROW_FIXTURES_NO_ROOT_NO_CGROUP_PROOF','python':sys.version.split()[0],
        'sqlite':sqlite3.sqlite_version,'platform':platform.system(),'results':results,'cpu_speedup':speed,
        'conservative_allocation_model':{'baseline_measured_peak_bytes':fast_baseline,'sqlite_row_buffer_allowance':MAX_ROW,
            'single_python_decoded_row_upper_allowance':4*MAX_ROW,'sqlite_cache_allowance':2*1024**2,
            'bounded_json_temporary_allowance':1024**2,'allocator_headroom_allowance':16*1024**2,
            'total_bytes':fast_baseline+5*MAX_ROW+19*1024**2,
            'assumes_previous_row_cleared_before_next_fetch':True,'not_a_cgroup_cache_guarantee':True}}
    (HERE/'BENCHMARK_RESULTS.json').write_text(json.dumps(value,sort_keys=True,indent=2)+'\n')
    print(json.dumps({'cases':len(CASES),'fast_peak_max':max(v['rss_peak_bytes']for v in results if v['method']=='fast'),
                      'cpu_speedup':speed},sort_keys=True))

if __name__=='__main__':
    if sys.argv[1:2]==['--worker']:
        assert len(sys.argv)==5;worker(sys.argv[2],sys.argv[3],Path(sys.argv[4]))
    else:main()
