import concurrent.futures,hashlib,json,resource,subprocess,sys,time
begin=time.monotonic()
def go(label):
    r=subprocess.run([sys.executable,sys.argv[1],label],capture_output=True,text=True,timeout=15)
    if r.returncode:raise RuntimeError(label+':'+r.stderr)
    return json.loads(r.stdout)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    values=list(pool.map(go,['A','B','C']))
print(json.dumps({'results':values,'script_sha256':hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest(),'wall_seconds':time.monotonic()-begin,'parent_max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
