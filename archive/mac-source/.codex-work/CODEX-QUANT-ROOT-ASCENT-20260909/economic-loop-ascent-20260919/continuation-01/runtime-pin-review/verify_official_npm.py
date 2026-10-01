"""Verify public version metadata, tarball integrity and audited files. No install."""
import argparse
import base64
import datetime
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import tarfile
import urllib.parse
import urllib.request

B=Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def freeze(p, raw):
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        if p.read_bytes()!=raw:raise ValueError('immutable conflict:'+str(p))
    else:
        with p.open('xb') as f:f.write(raw)


def fetch(url, limit):
    parsed=urllib.parse.urlparse(url)
    if parsed.scheme!='https' or parsed.hostname!='registry.npmjs.org':
        raise ValueError('non-official registry URL')
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'QuantFabric-public-integrity-review/1'}),timeout=25) as response:
        if urllib.parse.urlparse(response.url).hostname!='registry.npmjs.org':raise ValueError('redirect outside registry')
        raw=response.read(limit+1)
    if len(raw)>limit:raise ValueError('bounded download limit')
    return raw


def verify(name,version,observed):
    if not re.fullmatch(r'@deepseek-ai/[a-z0-9-]+',name) or not re.fullmatch(r'[0-9A-Za-z.+-]{1,80}',version):
        raise ValueError('package identity')
    target=B/'official'/name.split('/')[1]/version
    url='https://registry.npmjs.org/'+urllib.parse.quote(name,safe='')+'/'+urllib.parse.quote(version,safe='')
    metadata_path=target/'version.json'
    metadata_raw=metadata_path.read_bytes() if metadata_path.exists() else fetch(url,4*1024*1024)
    metadata=json.loads(metadata_raw)
    if metadata['name']!=name or metadata['version']!=version:raise ValueError('registry identity mismatch')
    freeze(metadata_path,metadata_raw)
    archive_path=target/'package.tgz'
    archive=archive_path.read_bytes() if archive_path.exists() else fetch(metadata['dist']['tarball'],16*1024*1024)
    integrity=metadata['dist']['integrity'];algorithm,value=integrity.split('-',1)
    if algorithm not in ('sha512','sha256'):raise ValueError('unsupported integrity')
    if base64.b64encode(hashlib.new(algorithm,archive).digest()).decode()!=value:raise ValueError('tarball integrity')
    if hashlib.sha1(archive).hexdigest()!=metadata['dist']['shasum']:raise ValueError('tarball shasum')
    freeze(archive_path,archive)
    files={}
    with tarfile.open(fileobj=io.BytesIO(archive),mode='r:gz') as tar:
        total=0
        for member in tar.getmembers():
            path=PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0]!='package':raise ValueError('unsafe tar path')
            if member.isdir():continue
            if not member.isfile() or member.size>16*1024*1024:raise ValueError('unsafe tar member')
            total+=member.size
            if total>64*1024*1024:raise ValueError('expanded package limit')
            relative=str(PurePosixPath(*path.parts[1:]))
            if relative in files:raise ValueError('duplicate package member')
            raw=tar.extractfile(member).read();files[relative]=raw
    package=json.loads(files['package.json'])
    if package['name']!=name or package['version']!=version:raise ValueError('archive package identity')
    checked=[]
    for file in observed:
        relative=file['path'];actual=file.get('actual_sha256',file.get('sha256'))
        checked.append({'path':relative,'observed_sha256':actual,
                        'official_sha256':sha(files[relative]) if relative in files else None,
                        'official_match':relative in files and sha(files[relative])==actual})
    freeze(target/'package.json',files['package.json'])
    return {'name':name,'version':version,'metadata_url':url,'metadata_sha256':sha(metadata_raw),
            'tarball_url':metadata['dist']['tarball'],'tarball_sha256':sha(archive),'integrity':integrity,
            'integrity_verified':True,'files':checked,'official_matches':all(f['official_match'] for f in checked),
            'dependencies':package.get('dependencies',{}),'peerDependencies':package.get('peerDependencies',{}),
            'optionalDependencies':package.get('optionalDependencies',{}),'engines':package.get('engines',{}),
            'package_sha256':sha(files['package.json']),'repository':metadata.get('repository')}


def find_audit(obj):
    if isinstance(obj,dict):
        if obj.get('schema')=='qf_reviewed_source_audit_v1':return obj
        for value in obj.values():
            found=find_audit(value)
            if found:return found
    elif isinstance(obj,list):
        for value in obj:
            found=find_audit(value)
            if found:return found


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit',type=Path)
    args=parser.parse_args()
    source=args.audit or B/'cached-runtime.json'
    data=json.loads(source.read_bytes())
    audit=find_audit(data) if args.audit else data
    if not audit:raise ValueError('actual full127 audit absent; no runtime selection')
    rows=audit['packages']
    if not 1<=len(rows)<=24:raise ValueError('bounded package count')
    results=[]
    for row in rows:
        if row.get('failure'):raise ValueError('unresolved actual package:'+row['name'])
        result=verify(row['name'],row['version'],row['files'])
        results.append(result)
        print(json.dumps({'name':row['name'],'version':row['version'],'official_matches':result['official_matches']}),flush=True)
    out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'input':{'path':str(source),'sha256':sha(source.read_bytes())},
         'actual_windows_audit':bool(args.audit),'results':results,'all_official_matches':all(x['official_matches'] for x in results),
         'network_scope':'public registry.npmjs.org GET only','installed_or_activated':False,'model_calls':0,
         'remaining_gate':'behavioral fixture on exact selected versions; no observed-hash auto-approval'}
    name='actual-official-verification.json' if args.audit else 'cached-official-verification.json'
    raw=(json.dumps(out,indent=2)+'\n').encode();freeze(B/name,raw)
    print(json.dumps({'path':str(B/name),'sha256':sha(raw),'all_official_matches':out['all_official_matches']}))
