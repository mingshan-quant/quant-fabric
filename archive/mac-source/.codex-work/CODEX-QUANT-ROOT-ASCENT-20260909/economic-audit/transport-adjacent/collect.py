"""Read-only Hub transport collection, public package GETs only; local receipts."""
import datetime
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import subprocess
import time

HERE = Path(__file__).resolve().parent
REMOTE = r'''
from pathlib import Path
import datetime,hashlib,inspect,json,os,re,subprocess,sys
ROOT=Path('/opt/quant-fabric')
APP=ROOT/'06_services/cloud-hub-api'
OUT={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True}
def digest(raw):return hashlib.sha256(raw).hexdigest()
def run(args):
 r=subprocess.run(args,capture_output=True,text=True,timeout=15)
 return {'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
def redact(text):
 text=re.sub(r'(?i)Bearer\s+\S+','Bearer [REDACTED]',text)
 text=re.sub(r'(?i)((?:token|secret|password|credential_id|authorization)[\"\s:=]+)[^\s,\"}]+',r'\1[REDACTED]',text)
 text=re.sub(r'(GET|POST|HEAD) ([^ ?\"]+)\?[^ \"]+',r'\1 \2?[QUERY_REDACTED]',text)
 return text
OUT['sources']={}
for name in ('main.py','worker_transport_mux.py','run.sh','run-tls.sh'):
 p=APP/name;raw=p.read_bytes();lines=raw.decode().splitlines()
 if name=='main.py':
  wanted=set()
  for lo,hi in ((130,158),(238,252),(3933,4003)):
   wanted.update(range(lo,hi+1))
 else:wanted=set(range(1,len(lines)+1))
 selected=[]
 for i,line in enumerate(lines,1):
  if i not in wanted:continue
  if name.endswith('.sh') and re.search(r'TOKEN|PASSWORD|SECRET|API_KEY|source |^\. ',line):
   line='[environment loading/value omitted]'
  selected.append('%d:%s'%(i,redact(line)))
 OUT['sources'][name]={'path':str(p),'sha256':digest(raw),'size':len(raw),
   'mtime_utc':datetime.datetime.fromtimestamp(p.stat().st_mtime,datetime.timezone.utc).isoformat(),'lines':selected}
OUT['packages']={}
for name in ('local-worker-client_windows_v1_manifest.json','local-worker-client_windows_v1.zip'):
 p=ROOT/'11_packages'/name;s=p.stat()
 require_size=2*1024*1024
 if s.st_size>require_size:raise RuntimeError('artifact too large for bounded audit')
 raw=p.read_bytes()
 OUT['packages'][name]={'size':s.st_size,'sha256':digest(raw),'mtime_utc':datetime.datetime.fromtimestamp(s.st_mtime,datetime.timezone.utc).isoformat()}
 if name.endswith('.json'):
  m=json.loads(raw)
  OUT['packages'][name]['identity']={k:m.get(k) for k in ('worker_version','package_hash','source_hash','package_size_bytes')}
OUT['services']={}
units=('cloud-hub-api-tls.service','cloud-hub-api.service','cloud-hub-worker-transport-mux.service')
for unit in units:
 result=run(['systemctl','show',unit,'--no-pager','-p','MainPID','-p','NRestarts','-p','ActiveEnterTimestamp','-p','MemoryCurrent','-p','MemoryPeak','-p','TasksCurrent','-p','LimitNOFILE'])
 values=dict(line.split('=',1) for line in result['stdout'].splitlines() if '=' in line)
 pid=values.get('MainPID')
 if pid and pid!='0':
  base=Path('/proc')/pid
  values['fd_count']=len(list((base/'fd').iterdir()))
  values['process_status']=[x for x in (base/'status').read_text().splitlines() if x.startswith(('Name:','VmRSS:','VmSize:','Threads:'))]
  values['io']=(base/'io').read_text().splitlines()
 OUT['services'][unit]=values
OUT['listeners']=run(['ss','-ltnp','sport = :18080 or sport = :18081 or sport = :18443'])
OUT['connections']=run(['ss','-tnp','sport = :18080 or sport = :18081 or sport = :18443'])
OUT['mux_connection_details']=run(['ss','-tinop','sport = :18080'])
OUT['tcp_tunables']={name:(Path('/proc/sys/net/ipv4')/name).read_text().strip()
 for name in ('tcp_fin_timeout','tcp_retries2','tcp_orphan_retries')}
archives=sorted([(p.stat().st_size,p.name) for p in (ROOT/'11_packages').glob('*.zip') if p.is_file()],reverse=True)
OUT['package_size_inventory']={'zip_count':len(archives),'largest_eight':archives[:8]}
manifest=json.loads((ROOT/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
OUT['manifest_field_sizes']=sorted([(len(json.dumps(v).encode()),k) for k,v in manifest.items()],reverse=True)[:10]
OUT['host_resource']={'loadavg':Path('/proc/loadavg').read_text().strip(),
 'memory':[x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith(('MemTotal:','MemAvailable:','SwapTotal:','SwapFree:'))],
 'pressure':{p.name:p.read_text() for p in Path('/proc/pressure').glob('*')},
 'disk_free_bytes':os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize}
OUT['journal']={}
for unit in units:
 result=run(['journalctl','-u',unit,'--since','2026-09-09 09:58:00 UTC','--until','2026-09-09 10:12:00 UTC','-n','1800','--no-pager','-o','json'])
 entries=[];counts={};read_count=0
 for line in result['stdout'].splitlines():
  row=json.loads(line);read_count+=1;message=str(row.get('MESSAGE') or '')
  stamp=row.get('__REALTIME_TIMESTAMP')
  access=re.search(r'"(GET|POST|HEAD) ([^ ?\"]+)[^\"]*" (\d{3})',message)
  if access:
   method,path,status=access.groups();key=method+' '+path+' '+status
   counts[key]=counts.get(key,0)+1
   if path.startswith('/api/package/') or int(status)>=400:
    entries.append({'unix_us':stamp,'method':method,'path':path,'status':int(status)})
  else:
   entries.append({'unix_us':stamp,'message':redact(message)[:2000]})
 OUT['journal'][unit]={'time_window_utc':['09:58:00','10:12:00'],'maximum_entries':1800,
   'entries_read':read_count,'possibly_truncated':read_count==1800,'access_counts':counts,'events':entries[-180:]}
OUT['kernel_window']=run(['journalctl','-k','--since','2026-09-09 09:58:00 UTC','--until','2026-09-09 10:12:00 UTC','-n','200','--no-pager'])
import starlette.responses,uvicorn.protocols.http.h11_impl,uvicorn,starlette,anyio
OUT['http_implementation']={'uvicorn':uvicorn.__version__,'starlette':starlette.__version__}
for name,obj in [('response_headers',starlette.responses.Response.init_headers),('response_send',starlette.responses.Response.__call__),('h11_send',uvicorn.protocols.http.h11_impl.RequestResponseCycle.send)]:
 lines,start=inspect.getsourcelines(obj)
 OUT['http_implementation'][name]={'path':inspect.getsourcefile(obj),'start':start,
   'lines':['%d:%s'%(start+i,line.rstrip()) for i,line in enumerate(lines)]}
OUT['public_ca_pem']=(ROOT/'09_configs/cloud-hub-api/tls/worker-ca.pem').read_text()
print(json.dumps(OUT,ensure_ascii=True))
'''


def probe(connect_host, port, tls, ca, connection='close', count=1, filename=None):
    filename = filename or 'local-worker-client_windows_v1_manifest.json'
    assert filename in ('local-worker-client_windows_v1_manifest.json', 'local-worker-client_windows_v1.zip')
    limit = 128 * 1024 if filename.endswith('.json') else 2 * 1024 * 1024
    output = {'connect_host': connect_host, 'port': port, 'tls': tls,
              'connection': connection, 'filename': filename, 'reads': []}
    client = http.client.HTTPConnection('47.239.19.85', port, timeout=6)
    started = time.monotonic()
    try:
        sock = socket.create_connection((connect_host, port), timeout=6)
        if tls:
            context = ssl.create_default_context(cadata=ca)
            sock = context.wrap_socket(sock, server_hostname='47.239.19.85')
            output['tls_version'] = sock.version()
        client.sock = sock
        output['connect_seconds'] = time.monotonic() - started
        for number in range(count):
            t = time.monotonic()
            client.request('GET', '/api/package/' + filename, headers={
                'Connection': connection, 'User-Agent': 'quant-fabric-readonly-transport-audit/1'})
            response = client.getresponse()
            item = {'status': response.status, 'headers_seconds': time.monotonic() - t,
                    'http_version': response.version, 'headers': dict(response.getheaders()),
                    'chunked': response.chunked, 'will_close': response.will_close}
            output['reads'].append(item)
            if response.status != 200:
                item['not_read'] = 'non-200; no auth retry'
                break
            length = response.getheader('Content-Length')
            if length is not None and int(length) > limit:
                raise ValueError('endpoint exceeded bounded artifact size')
            body = response.read(limit + 1)
            item.update(body_bytes=len(body), body_sha256=hashlib.sha256(body).hexdigest(),
                        body_seconds=time.monotonic() - t,
                        length_matches=length is not None and len(body) == int(length),
                        header_hash_matches=hashlib.sha256(body).hexdigest() == response.getheader('X-Content-SHA256'))
            if len(body) > limit:
                raise ValueError('read limit exceeded')
    except Exception as exc:
        output['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        client.close()
        output['total_seconds'] = time.monotonic() - started
    return output


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--metadata-only', action='store_true')
    args = parser.parse_args()
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
           '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), 'root@47.239.19.85',
           '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
    received = subprocess.run(ssh, input=REMOTE, text=True, capture_output=True, timeout=80)
    if received.returncode:
        raise RuntimeError(received.stderr)
    result = json.loads(received.stdout)
    # The CA is public; no private key, credential or API token is accessed.
    ca = result.pop('public_ca_pem')
    result['public_ca_sha256'] = hashlib.sha256(ca.encode()).hexdigest()
    import inspect
    remote_probe = ('import http.client,socket,ssl,time,hashlib,json\n' + inspect.getsource(probe) +
                    '\nca=' + repr(ca) + '\nresults=[]\n' +
                    'for port,tls in [(18081,False),(18443,True),(18080,True)]:\n'
                    ' results.append(probe("127.0.0.1",port,tls,ca,"keep-alive",2))\n'
                    'results.append(probe("127.0.0.1",18080,True,ca,"close",1,"local-worker-client_windows_v1.zip"))\n'
                    'print(json.dumps(results))\n')
    if not args.metadata_only:
        received = subprocess.run(ssh, input=remote_probe, text=True, capture_output=True, timeout=70)
        if received.returncode:
            raise RuntimeError(received.stderr)
        result['hub_loopback_probes'] = json.loads(received.stdout)
        result['mac_public_probe'] = probe('47.239.19.85', 18080, True, ca)
    result['completed_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    path = HERE / ('snapshot-' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    path.write_text(json.dumps(result, indent=2, ensure_ascii=True) + '\n')
    print(json.dumps({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                      'probe_results': result.get('hub_loopback_probes'), 'mac_public_probe': result.get('mac_public_probe')}, indent=2))


if __name__ == '__main__':
    main()
