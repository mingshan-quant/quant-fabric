import concurrent.futures,json,os,resource,subprocess,sys,time
start=time.monotonic(); names=['A_current','B_guard','C_immediate']
def run(name):
    env=dict(os.environ,R271_VARIANT=name,PYTHONPATH='.')
    p=subprocess.run([sys.executable,sys.argv[1],sys.argv[2]],env=env,capture_output=True,text=True,timeout=10)
    if p.returncode:raise RuntimeError(name+':'+p.stderr)
    return json.loads(p.stdout)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    result=dict(zip(names,pool.map(run,names)))
print(json.dumps({'parallel_results':result,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time(),'parent_max_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
