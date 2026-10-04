"""Materialize fixed live report inputs for review, never alter production."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


def digest(body):
    return hashlib.sha256(body).hexdigest()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    data=json.loads(args.input.read_bytes())
    if not data['read_only'] or not data['report_binding']['json_hash_match'] or not data['report_binding']['md_hash_match']:
        raise ValueError('invalid_original_report_binding')
    if args.output.exists():
        raise ValueError('immutable_output_exists')
    sources=[]
    report=[]
    bodies={}
    for row in data['report_source_bodies']:
        raw=row['body'].encode()
        if digest(raw)!=row['sha256'] or len(raw)!=row['bytes']:
            raise ValueError('source_identity')
        name=Path(row['requested_path']).name
        source=dict((k,v) for k,v in row.items() if k!='body')
        for commit in ['d2c32a38ead77a7671b15984ce6178fd3017841a','ebe9c588e5f11a709602c637306358fb1bc654ae']:
            p='runtime/hub/'+name
            r=subprocess.run(['git','show',commit+':'+p],capture_output=True)
            if r.returncode==0 and digest(r.stdout)==row['sha256']:
                source['existing_git_source']={'commit':commit,'path':p,'exact_live_match':True}
                break
        else:
            source['new_body_path']='installed-sources/'+name
            bodies[source['new_body_path']]=raw
        sources.append(source)
    base=Path('/opt/quant-fabric/04_reports/operating_daily/qf-daily-20261004-bj0600')
    for row in data['report_originals']:
        p=Path(row['requested_path'])
        relative=p.relative_to(base)
        raw=row['body'].encode()
        if digest(raw)!=row['sha256'] or len(raw)!=row['bytes']:
            raise ValueError('report_identity')
        target='report-originals/'+str(relative)
        bodies[target]=raw
        report.append(dict((k,v) for k,v in row.items() if k!='body')|{'package_path':target})
    # Refuse literal credential values, not variable names or historic hashes.
    patterns=[rb'-----BEGIN (?:OPENSSH|RSA|EC) PRIVATE KEY-----',rb'apikey_[a-z0-9]{24,}',rb'sk-(?:proj-|ant-)?[A-Za-z0-9_-]{24,}',rb'gh[pousr]_[A-Za-z0-9]{24,}']
    if any(re.search(p,raw) for raw in bodies.values() for p in patterns):
        raise ValueError('literal_credential_detected')
    metadata=dict((k,v) for k,v in data.items() if k not in ['report_originals','report_source_bodies'])
    metadata['report_originals']=report
    metadata['report_source_bindings']=sources
    metadata['raw_collector_input']={'sha256':digest(args.input.read_bytes()),'bytes':args.input.stat().st_size,'storage':'original Mac/Hub controlled evidence; do not duplicate full embedded sources'}
    metadata['stages']={'new_native_review_started':False,'independent_acceptance':False,'production_deployment':False,'new_research_allocation':False,'request002_released':False}
    bodies['live-contract-bindings.json']=(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n').encode()
    args.output.mkdir(parents=True)
    for name,raw in bodies.items():
        p=args.output/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(raw)
    manifest={'schema':'quant-fabric/live-contract-source-package/1','observed_at_utc':data['observed_at_utc'],'repository_id':1400728485,'files':[{'path':name,'bytes':len(raw),'sha256':digest(raw)} for name,raw in sorted(bodies.items())],'read_only_collection':True,'acceptance':False,'production_execution':False,'economic_runs':0}
    raw=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
    (args.output/'source-manifest.json').write_bytes(raw)
    print(json.dumps({'files':len(bodies),'payload_bytes':sum(map(len,bodies.values())),'manifest_sha256':digest(raw),'new_source_copies':sum('new_body_path' in x for x in sources),'known_source_references':sum('existing_git_source' in x for x in sources)}))


if __name__=='__main__':
    main()
