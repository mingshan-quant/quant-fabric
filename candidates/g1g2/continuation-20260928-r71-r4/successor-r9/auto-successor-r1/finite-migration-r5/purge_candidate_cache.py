"""Remove only regenerable candidate bytecode, never production or evidence."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import os
HERE=Path(__file__).resolve().parent


def main():
    records=[]
    for directory in (HERE/'__pycache__',HERE/'10_scripts/__pycache__'):
        if not directory.exists():continue
        if directory.resolve()!=directory:raise ValueError('cache_path_not_physical')
        for path in directory.glob('*.pyc'):
            stat=path.lstat()
            if path.resolve()!=path or not path.is_file() or stat.st_nlink!=1:
                raise ValueError('cache_identity_or_links')
            source=directory.parent/(path.name.split('.cpython-')[0]+'.py')
            if not source.is_file():raise ValueError('source_not_retained:'+str(path))
            records.append(dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                size=stat.st_size,allocated_bytes=stat.st_blocks*512,
                source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                reason='Reproducible candidate bytecode; qualified loader compiles pinned source and -B launches avoid this cache',
                classification='REGENERABLE_CANDIDATE_CACHE_NOT_EVIDENCE_OR_PRODUCTION'))
    for manifest in HERE.glob('review-*/manifest.json'):
        named=[f['path'] for f in json.loads(manifest.read_bytes()).get('files',[])]
        if any('__pycache__/' in p or p.endswith('.pyc') for p in named):
            raise ValueError('cache_has_manifest_consumer')
    before=os.statvfs('/opt/quant-fabric')
    output=HERE/('cache-purge-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    with output.open('x') as stream:
        json.dump(dict(status='PRE_DELETE_MANIFEST',items=records,
            no_production_or_database_deletion=True),stream,indent=2);stream.write('\n')
    for record in records:
        path=Path(record['path'])
        if hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256']:raise ValueError('cache_changed')
        path.unlink()
    after=os.statvfs('/opt/quant-fabric')
    receipt=dict(manifest=str(output),files_removed=len(records),
        attributable_allocated_bytes=sum(x['allocated_bytes'] for x in records),
        filesystem_free_delta_bytes=(after.f_bfree-before.f_bfree)*after.f_frsize,
        production_untouched=True,no_evidence_or_rollback_deleted=True)
    target=output.with_name(output.stem+'.receipt.json')
    with target.open('x') as stream:json.dump(receipt,stream,indent=2);stream.write('\n')
    print(json.dumps(receipt))


if __name__=='__main__':main()
