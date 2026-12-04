import os,pathlib,subprocess,sys,tempfile
with tempfile.TemporaryDirectory(prefix='r289-test-tls-') as tmp:
    key=str(pathlib.Path(tmp)/'key.pem');cert=str(pathlib.Path(tmp)/'cert.pem')
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',key,
        '-out',cert,'-days','1','-subj','/CN=fapi.binance.com'],check=True,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=dict(os.environ,QF_TEST_CERT=cert,QF_TEST_KEY=key)
    subprocess.run([sys.executable,sys.argv[1],sys.argv[2]],env=env,check=True)
