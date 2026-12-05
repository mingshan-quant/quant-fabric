import concurrent.futures,json,os,pathlib,resource,subprocess,sys,tempfile,time
start=time.monotonic()
with tempfile.TemporaryDirectory(prefix='r292-test-tls-') as tmp:
    key=str(pathlib.Path(tmp)/'key.pem');cert=str(pathlib.Path(tmp)/'cert.pem')
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',key,
        '-out',cert,'-days','1','-subj','/CN=localhost'],check=True,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=dict(os.environ,QF_TEST_CERT=cert,QF_TEST_KEY=key)
    def run(variant):
        p=subprocess.run([sys.executable,sys.argv[1],variant,sys.argv[2]],env=env,capture_output=True,text=True,timeout=30)
        return {'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        results=dict(zip('ABC',pool.map(run,'ABC')))
print(json.dumps({'results':results,'wall_seconds':time.monotonic()-start,
 'parent_max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
assert all(v['exit_code']==0 for v in results.values())
