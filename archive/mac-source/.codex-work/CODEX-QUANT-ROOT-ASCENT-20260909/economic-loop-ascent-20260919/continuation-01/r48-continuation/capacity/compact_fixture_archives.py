"""Deduplicate retired test copies while retaining complete path/hash custody."""
import datetime,fcntl,gzip,hashlib,json,os,tarfile
from pathlib import Path
from batch_cleanup import digest,fs,put

B=Path(__file__).resolve().parent

def compact():
    os.umask(0o077);os.nice(10)
    lock=(B/'capacity.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan=json.loads((B/'phase-a-plan.json').read_text())
    fixture_ids={g['id'] for g in plan['groups'] if g['id'].startswith('fixture-')}
    completed={p.parent.name for p in (B/'transactions').glob('fixture-*/receipt.json')}
    assert fixture_ids==completed, 'all fixture retirements must finish first'
    output=B/'fixture-custody';output.mkdir(mode=0o700)
    unique={};mapping=[];archives=[]
    for receipt_path in sorted((B/'transactions').glob('fixture-*/receipt.json')):
        receipt=json.loads(receipt_path.read_text());archive=Path(receipt['archive'])
        assert digest(archive)==receipt['archive_sha256']
        mp=receipt_path.parent/'pre-delete-manifest.json';assert digest(mp)==receipt['manifest_sha256']
        manifest=json.loads(mp.read_text());expected={x['path'].lstrip('/'):x for x in manifest['items']}
        with tarfile.open(archive,'r|gz') as tar:
            for member in tar:
                x=expected[member.name]
                if x['kind']=='file':
                    stream=tar.extractfile(member);h=hashlib.sha256()
                    for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
                    assert h.hexdigest()==x['sha256']
                    if x['sha256'] not in unique:unique[x['sha256']]={'archive':str(archive),'member':member.name,'size':x['size']}
        mapping.append({'source_manifest':str(mp),'sha256':receipt['manifest_sha256'],'items':manifest['items'],
                        'protected_unread_untouched':manifest['protected_unread_untouched']})
        archives.append({'path':str(archive),'sha256':receipt['archive_sha256'],'allocated':archive.stat().st_blocks*512})
    before=fs();pack=output/'unique-content.tar.gz';written=set()
    with pack.open('xb') as raw,gzip.GzipFile(fileobj=raw,mode='wb',compresslevel=1,mtime=0) as gz,tarfile.open(fileobj=gz,mode='w|') as dest:
        for archive in archives:
            with tarfile.open(archive['path'],'r|gz') as source:
                manifest=next(m for m in mapping if str(Path(m['source_manifest']).parent/'content.tar.gz')==archive['path'])
                byname={x['path'].lstrip('/'):x for x in manifest['items']}
                for member in source:
                    x=byname[member.name]
                    if x['kind']!='file' or x['sha256'] in written:continue
                    key=x['sha256'];info=tarfile.TarInfo('sha256/'+key);info.size=x['size'];info.mode=0o600
                    dest.addfile(info,source.extractfile(member));written.add(key)
    seen=set()
    with tarfile.open(pack,'r|gz') as tar:
        for member in tar:
            key=member.name.removeprefix('sha256/');assert key in unique and key not in seen
            assert member.isfile() and member.size==unique[key]['size']
            h=hashlib.sha256();stream=tar.extractfile(member)
            for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
            assert h.hexdigest()==key;seen.add(key)
    assert seen==set(unique)==written
    # Full original manifest remains immutable; this appended map supersedes only storage location.
    index={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pack':str(pack),'pack_sha256':digest(pack),
           'unique_files':len(unique),'original_file_occurrences':sum(x['kind']=='file' for m in mapping for x in m['items']),
           'groups':mapping,'superseded_archives':archives,
           'restore':'restore_fixture.py --destination EMPTY_DIRECTORY; never implicitly writes production paths',
           'verified_all_unique_hashes':True}
    index_hash=put(output/'custody-index.json',index)
    for archive in archives:
        p=Path(archive['path']);assert digest(p)==archive['sha256'];p.unlink()
    os.sync();after=fs()
    put(B/'fixture-compaction-result.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'before':before,'after':after,'index':str(output/'custody-index.json'),'index_sha256':index_hash,
        'pack_sha256':index['pack_sha256'],'unique_files':len(unique),'original_file_occurrences':index['original_file_occurrences'],
        'retired_archive_allocated_bytes':sum(x['allocated'] for x in archives),'new_pack_allocated_bytes':pack.stat().st_blocks*512,
        'byte_recovery_all_verified':True,'economic_evidence_deleted':False})
    print(json.dumps({'after':after,'unique_files':len(unique),'pack_bytes':pack.stat().st_size}))

if __name__=='__main__':compact()
