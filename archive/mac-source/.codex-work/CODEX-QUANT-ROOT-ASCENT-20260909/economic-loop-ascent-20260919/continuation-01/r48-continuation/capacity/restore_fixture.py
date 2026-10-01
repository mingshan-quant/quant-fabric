"""Restore selected archived fixture into an explicit empty, isolated directory."""
import argparse,hashlib,json,os,tarfile
from pathlib import Path
from batch_cleanup import digest

def restore(destination,group_id):
    b=Path(__file__).resolve().parent/'fixture-custody'
    index=json.loads((b/'custody-index.json').read_text());pack=Path(index['pack'])
    assert digest(pack)==index['pack_sha256']
    assert not destination.exists(), 'destination must be new, never overwrite production'
    destination.mkdir(mode=0o700,parents=True)
    groups=[g for g in index['groups'] if Path(g['source_manifest']).parent.name==group_id]
    assert len(groups)==1,'unknown/ambiguous group'
    items=groups[0]['items'];needed={}
    for x in items:
        if x['kind']=='file':needed.setdefault(x['sha256'],[]).append(x)
        elif x['kind']=='directory':(destination/x['path'].lstrip('/')).mkdir(parents=True,exist_ok=True,mode=x['mode'])
    seen=set()
    with tarfile.open(pack,'r|gz') as tar:
        for member in tar:
            key=member.name.removeprefix('sha256/')
            if key not in needed:continue
            outputs=[]
            for x in needed[key]:
                p=destination/x['path'].lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);outputs.append((p,p.open('xb'),x))
            h=hashlib.sha256();stream=tar.extractfile(member)
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                h.update(chunk)
                for _,f,_ in outputs:f.write(chunk)
            assert h.hexdigest()==key
            for p,f,x in outputs:f.close();os.chmod(p,x['mode'])
            seen.add(key)
    assert seen==set(needed)
    for x in items:
        if x['kind']=='symlink':
            p=destination/x['path'].lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);p.symlink_to(x['target'])
    return {'group':group_id,'files_restored':sum(x['kind']=='file' for x in items),'unique_hashes':len(seen),'destination':str(destination)}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--destination',required=True,type=Path);p.add_argument('--group',required=True)
    a=p.parse_args();print(json.dumps(restore(a.destination,a.group)))
