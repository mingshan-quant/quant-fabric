"""Bounded read-only Hub recurrence snapshot; no credentials or task mutation."""
import hashlib
import http.client
import inspect
import json
from pathlib import Path
import socket
import ssl
import subprocess
import time

HERE = Path(__file__).resolve().parent


def probe(host, port, tls, ca):
    out = dict(host=host, port=port, tls=tls, body_bytes=0)
    started = time.monotonic()
    client = http.client.HTTPConnection("47.239.19.85", port, timeout=4)
    phase = "connect"
    try:
        sock = socket.create_connection((host, port), timeout=4)
        client.sock = sock
        if tls:
            phase = "tls"
            sock = ssl.create_default_context(cafile=ca).wrap_socket(sock, server_hostname="47.239.19.85")
            client.sock = sock
        phase = "headers"
        client.request("GET", "/api/package/local-worker-client_windows_v1_manifest.json",
                       headers={"Connection": "close", "User-Agent": "qf-bounded-ro-108/1"})
        response = client.getresponse()
        out.update(status=response.status, headers_seconds=time.monotonic()-started,
                   headers={k: response.getheader(k) for k in
                            ("Content-Length", "Content-Type", "Transfer-Encoding", "X-Content-SHA256")})
        length = int(response.getheader("Content-Length", "0"))
        if response.status != 200 or not 0 < length <= 131072:
            raise ValueError("bounded_response_refusal")
        phase = "body"
        sha = hashlib.sha256()
        while out["body_bytes"] < length:
            raw = response.read(min(16384, length-out["body_bytes"]))
            if not raw:
                break
            sha.update(raw)
            out["body_bytes"] += len(raw)
            if time.monotonic()-started > 12:
                raise TimeoutError("audit_total_deadline")
        out.update(body_sha256=sha.hexdigest(), complete=out["body_bytes"] == length,
                   header_hash_match=sha.hexdigest() == response.getheader("X-Content-SHA256"))
    except Exception as exc:
        out.update(failure_phase=phase, error_type=type(exc).__name__)
    finally:
        client.close()
    out["total_seconds"] = time.monotonic()-started
    return out


REMOTE = r'''
import ast,datetime,hashlib,json,os,re,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric'); A=R/'06_services/cloud-hub-api'
out={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'sources':{},'services':{},'journal':{}}
def run(argv):
 p=subprocess.run(argv,capture_output=True,text=True,timeout=12)
 return p.stdout
for name in ('worker_transport_mux.py','main.py'):
 p=A/name; raw=p.read_bytes(); text=raw.decode(); lines=text.splitlines()
 spans=[]
 if name=='main.py':
  names={'package_download','ensure_worker_upgrade_task','self_update_admin_intervention','self_update_task_target','current_worker_manifest_identity_hash','current_worker_manifest'}
  for n in ast.parse(text).body:
   if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and (n.name in names or 'cooldown' in n.name):
    spans.append({'name':n.name,'start':n.lineno,'lines':lines[n.lineno-1:n.end_lineno]})
 else:spans=[{'start':1,'lines':lines}]
 out['sources'][name]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'mtime':p.stat().st_mtime,'spans':spans}
units=('cloud-hub-worker-transport-mux.service','cloud-hub-api-tls.service','cloud-hub-api.service')
for unit in units:
 props=run(['systemctl','show',unit,'--no-pager','-p','MainPID','-p','NRestarts','-p','ActiveState','-p','ActiveEnterTimestamp','-p','ExecMainStartTimestamp','-p','MemoryCurrent','-p','TasksCurrent','-p','LimitNOFILE'])
 values=dict(x.split('=',1) for x in props.splitlines() if '=' in x)
 pid=values.get('MainPID','0')
 if pid!='0':values['fd_count']=len(list((Path('/proc')/pid/'fd').iterdir()))
 out['services'][unit]=values
 rows=run(['journalctl','-u',unit,'--since','2026-09-09 13:00:00 UTC','-n','400','-o','json','--no-pager']).splitlines()
 counts={};events=[];errors=[]
 for line in rows:
  row=json.loads(line); msg=str(row.get('MESSAGE',''))
  match=re.search(r'"(GET|POST|HEAD) ([^ ?\"]+)[^\"]*" (\d{3})',msg)
  if match:
   method,path,status=match.groups(); key=method+' '+path+' '+status
   counts[key]=counts.get(key,0)+1
   if path.startswith('/api/package/') or int(status)>=400:
    events.append({'unix_us':row.get('__REALTIME_TIMESTAMP'),'method':method,'path':path,'status':int(status)})
  else:
   kinds=re.findall(r'(?:TimeoutError|ConnectionResetError|BrokenPipeError|OSError|RuntimeError|Errno \d+)',msg)
   if kinds:errors.append({'unix_us':row.get('__REALTIME_TIMESTAMP'),'error_kinds':kinds})
 out['journal'][unit]={'window_start':'13:00:00 UTC','entries_read':len(rows),'possibly_truncated':len(rows)==400,'access_counts':counts,'package_and_error_events':events[-60:],'exception_types':errors[-20:]}
out['socket_counters']=run(['ss','-tinop','sport = :18080 or sport = :18443 or sport = :18081'])[:18000]
out['listeners']=run(['ss','-ltnp','sport = :18080 or sport = :18443 or sport = :18081'])
p=R/'11_packages/local-worker-client_windows_v1_manifest.json'; raw=p.read_bytes()
out['manifest']={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
out['loopback_probes']=[probe('127.0.0.1',port,tls,str(R/'09_configs/cloud-hub-api/tls/worker-ca.pem')) for port,tls in ((18081,False),(18443,True),(18080,True))]
print(json.dumps(out))
'''


if __name__ == "__main__":
    remote = "import hashlib,http.client,socket,ssl,time\n" + inspect.getsource(probe) + REMOTE
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
           "-o", "ConnectTimeout=8", "-i", str(Path.home()/".ssh/aliyun_cloud_hub_01"),
           "root@47.239.19.85", "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -"]
    process = subprocess.run(cmd, input=remote, text=True, capture_output=True, timeout=85)
    if process.returncode:
        import re
        kinds = re.findall(r"(?m)^(\w+(?:Error|Exception)):", process.stderr)
        print(json.dumps({"collection_failure_types":kinds,"returncode":process.returncode}))
        raise RuntimeError("readonly_collection_failed:" + str(process.returncode))
    result = json.loads(process.stdout)
    ca = HERE.parent.parent / "worker-v108/cloud_hub_worker_ca.pem"
    result["public_probe"] = probe("47.239.19.85",18080,True,str(ca))
    result["budget"] = {"hub_manifest_gets":3,"public_manifest_gets":1,"retries":0,"max_body_bytes_each":131072}
    path = HERE / "SNAPSHOT.json"
    path.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                      'services':result['services'],'manifest':result['manifest'],
                      'loopback_probes':result['loopback_probes'],'public_probe':result['public_probe'],
                      'journal':result['journal']}))
