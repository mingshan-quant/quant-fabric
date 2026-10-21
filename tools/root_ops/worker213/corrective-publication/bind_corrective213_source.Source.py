"""Create-only Source binding of one reviewed publication delta; no publisher call."""
import argparse,hashlib,json,stat
from pathlib import Path

HERE=Path(__file__).absolute().parent


def bind(delta,size,digest,output):
    delta=Path(delta).absolute();output=Path(output).absolute()
    before=delta.lstat()
    assert delta.resolve(strict=True)==delta and stat.S_ISREG(before.st_mode)and before.st_nlink==1
    assert type(size)is int and 0<size<=1048576 and before.st_size==size
    raw=delta.read_bytes();after=delta.lstat()
    assert (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(
        after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
    assert len(raw)==size and hashlib.sha256(raw).hexdigest()==digest and type(json.loads(raw))is dict
    assert not output.exists()and output.parent.resolve(strict=True)==output.parent
    source=(HERE/'publish_corrective213.Source.py').read_bytes()
    assert source.count(b'BINDING_DELTA_MANIFEST = None')==1
    source=source.replace(b'BINDING_DELTA_MANIFEST = None',('BINDING_DELTA_MANIFEST = '+repr(digest)).encode(),1)
    output.mkdir(mode=0o700)
    files={'publish_corrective213.Source.py':source,'binding-delta-MANIFEST.json':raw}
    for name in('corrective213_guard.Source.py','original197_binding_readonly.Source.py'):
        files[name]=(HERE/name).read_bytes()
    for name,body in files.items():
        with (output/name).open('xb')as handle:handle.write(body)
    report={'schema':'fixed_dead212_corrective213_publication_Source_bound_v1',
      'Source_only':True,'Root_Windows_publication_or_runtime_executed':False,
      'files':{n:{'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}for n,b in files.items()},
      'still_required':['actual Source/package publication review','Root Main protected finite incident approval',
                        'actual CI/merge/tag proof','fresh original canonical no-local-claimed-running view',
                        'actual unchanged57e/TLS pid/reader mode']}
    (output/'BOUND_SOURCE_MANIFEST.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    print(json.dumps(report,sort_keys=True))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binding-delta',type=Path,required=True)
    p.add_argument('--bytes',type=int,required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();bind(a.binding_delta,a.bytes,a.sha256,a.output)
