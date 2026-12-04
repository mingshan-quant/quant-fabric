import os, pathlib, subprocess, sys, tempfile
root=pathlib.Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='r275-test-tls-') as tmp:
    key=str(pathlib.Path(tmp)/'key.pem');cert=str(pathlib.Path(tmp)/'cert.pem')
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',key,
        '-out',cert,'-days','1','-subj','/CN=127.0.0.1'],check=True,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=dict(os.environ,R275_TEST_CERT=cert,R275_TEST_KEY=key)
    subprocess.run([sys.executable,str(root/'R275_PARALLEL.py'),str(root/'R275_TLS_PROTOTYPE.py')],
        env=env,check=True)
