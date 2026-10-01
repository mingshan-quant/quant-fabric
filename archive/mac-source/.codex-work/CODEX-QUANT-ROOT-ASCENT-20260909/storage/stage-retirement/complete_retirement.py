"""One-shot authorized candidate prune; no production code or capacity writes."""
import contextlib
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import stat
import sys
import tarfile
import time
import audit_stage as audit
from qualified_prune import prune_exact, qualify_shared, retained_closure

ROOT, STAGE, FINAL, OLD = audit.ROOT, audit.STAGE, audit.FINAL, audit.OLD
OWN = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/stage-retirement'
REGISTRY = ROOT/'14_ledgers/canonical_delivery_registry_state.json'
HISTORICAL = {'compat_manifest.json','plugins/hermes-achievements/dashboard/manifest.json',
              'plugins/kanban/dashboard/manifest.json','tests/fixtures/plugins/example-dashboard/dashboard/manifest.json'}
OPAQUE = ROOT/'03_evidence/inbox/2026-08-20T17-34-30_local-01_846613ccc63d_smoke_worker-auth-canary-local-01-55ad48a860f9_local-01.json'
OPAQUE_SHA = '75933fb4515093a3dbad5c38f9de2ed2160f4612223cbbe81084b3bc7fd6289d'


def digest(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024**2),b''):h.update(block)
    return h.hexdigest()


def fs():
    s=os.statvfs(ROOT);used=(s.f_blocks-s.f_bfree)*s.f_frsize;free=s.f_bavail*s.f_frsize
    return {'at':time.time(),'used_bytes':used,'available_bytes':free,'free_inodes':s.f_favail,
            'total_inodes':s.f_files,'total_bytes':s.f_blocks*s.f_frsize,
            'effective_used_percent':100*used/(used+free)}


def persist(path,value,compressed=False):
    data=(json.dumps(value,sort_keys=True)+'\n').encode()
    with path.open('xb') as f:
        os.fchmod(f.fileno(),0o600)
        f.write(gzip.compress(data,mtime=0) if compressed else data)
        f.flush();os.fsync(f.fileno())
    return {'path':str(path),'sha256':digest(path),'bytes':path.stat().st_size}


def registry_refs():
    assert REGISTRY.stat().st_size<32*1024**2
    data=json.loads(REGISTRY.read_bytes());found=[]
    def walk(v,key=(),parent=None):
        if isinstance(v,dict):
            for k,x in v.items():walk(x,key+(k,),v)
        elif isinstance(v,list):
            for i,x in enumerate(v):walk(x,key+(i,),parent)
        elif isinstance(v,str) and (v==str(STAGE) or v.startswith(str(STAGE)+'/')):
            if key[-1]!='manifest_path' or parent.get('canonical_accepted') is not False or parent.get('status')!='HISTORICAL_FROZEN_DELIVERY':
                raise ValueError('new_or_accepted_registry_dependency')
            relative=str(Path(v).relative_to(STAGE))
            found.append({'relative':relative,'delivery_identity':parent['delivery_identity'],
                          'manifest_sha256':parent.get('manifest_sha256'),'status':parent['status']})
    walk(data)
    assert {r['relative'] for r in found}==HISTORICAL,'registry_reference_set_changed'
    return sorted(found,key=lambda r:r['relative'])


def typed_data_leaves():
    assert OPAQUE.stat().st_size==649 and digest(OPAQUE)==OPAQUE_SHA
    raw=OPAQUE.read_bytes()
    assert str(STAGE).encode() not in raw and b'CODEX-QUANT-ROOT-ASCENT-20260909' not in raw
    assert not (OPAQUE.stat().st_mode & 0o111),'opaque_evidence_is_executable'
    allowed=[];facts=[]
    for name in ('v8_deepseek_harness_formal_capability_v61_revalidation_20260820.manifest.json',
                 'v8_deepseek_harness_formal_capability_v61_revalidation_topology_filtered_20260820.manifest.json'):
        p=ROOT/'04_reports'/name;assert p.stat().st_size<8*1024**2
        data=json.loads(p.read_bytes())
        assert data['evidence'][0]['path']==str(OPAQUE)
        refs=[]
        def walk(v,key=()):
            if isinstance(v,dict):
                for k,x in v.items():walk(x,key+(k,))
            elif isinstance(v,list):
                for i,x in enumerate(v):walk(x,key+(i,))
            elif isinstance(v,str) and str(OPAQUE) in v:refs.append(key)
        walk(data);assert refs==[('evidence',0,'path')],'opaque_leaf_has_nondataset_role'
        allowed.append(('referenced_by:'+str(p),str(OPAQUE)))
        facts.append({'referrer':str(p),'referrer_sha256':digest(p),'field':['evidence',0,'path'],
                      'leaf':str(OPAQUE),'leaf_sha256':OPAQUE_SHA,'classification':'ARCHIVED_DATA_LEAF_NOT_EXECUTABLE_OR_TARGET_REFERENCE'})
    return allowed,facts


def custody_coverage(receipt):
    archive=Path(receipt['archive']);manifest=Path(receipt['manifest_path'])
    assert digest(archive)==receipt['archive_sha256'] and digest(manifest)==receipt['manifest_sha256']
    manifest_data=json.loads(manifest.read_bytes())
    assert manifest_data['source_stage']==str(STAGE) and manifest_data['restore_test_passed'] is True
    expected={r['relative']:r['sha256'] for r in receipt['restored_files']}
    with tarfile.open(archive,'r:gz') as tar:
        members=tar.getmembers();assert len(members)==len(expected)
        for m in members:
            assert m.isfile() and m.name in expected and m.size<8*1024**2
            assert hashlib.sha256(tar.extractfile(m).read()).hexdigest()==expected[m.name]
    return expected


def protected_roots():
    paths=[OLD,FINAL,ROOT/'06_services/hermes/hermes-agent']
    paths += [p for p in audit.REPORT.iterdir() if p!=STAGE]
    return {str(p):{'dev':p.lstat().st_dev,'ino':p.lstat().st_ino,'kind':stat.S_IFMT(p.lstat().st_mode)} for p in paths}


def unit():
    import subprocess
    p=subprocess.run(['systemctl','show','hermes-gateway-cloud-hub.service',
        '--property=ActiveState,SubState,MainPID,NRestarts'],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=10)
    return dict(line.split('=',1) for line in p.stdout.splitlines() if '=' in line)


def main():
    assert AUTHORIZATION=='USER_AUTHORIZED_QUALIFIED_CANDIDATE_ONLY_KEEP_HISTORY_AND_RECOVERY'
    identity=audit.identity();assert STAGE.resolve()==STAGE and OWN.resolve()==OWN
    assert (ROOT/'06_services/hermes/hermes-agent').resolve()==FINAL
    assert OLD.is_dir() and FINAL.is_dir() and STAGE.is_dir()
    sys.path.insert(0,str(ROOT/'10_scripts'))
    import pre_mutation_consumer_proof as shared
    audit.MAX_SECONDS=360;audit.started=time.monotonic()
    run=None;progress={'removed_files':0,'removed_directories':0};result={'identity':identity,'authorization':AUTHORIZATION}
    with shared.mutation_lock() as lock:
        audit_buffer=io.StringIO()
        with contextlib.redirect_stdout(audit_buffer):audit.main()
        snapshot=json.loads(audit_buffer.getvalue())
        assert snapshot['trees_unchanged'] and snapshot['git_heads']=={'stage':audit.COMMIT,'final':audit.COMMIT}
        for label in ('consumer_before','consumer_after'):
            assert not any(snapshot[label][k] for k in ('process_hits','active_control_refs','aliases','unknowns'))
        assert all(r['custody']=='PRESERVE_UNIQUE_FILE' for r in snapshot['exceptions'])
        assert all(r['stage']['dev']==snapshot['rows'][0]['stage']['dev'] for r in snapshot['rows'])
        coverage=custody_coverage(CUSTODY);refs=registry_refs();allowed,leaf_facts=typed_data_leaves()
        uncovered={r['relative'] for r in snapshot['rows'] if r['custody']=='PRESERVE_UNIQUE_FILE'
                   and coverage.get(r['relative'])!=r['stage_sha256']}
        keep=HISTORICAL|uncovered;closure=retained_closure(keep)
        rowmap={r['relative']:r for r in snapshot['rows']}
        assert closure<=set(rowmap) and len(uncovered)<=128
        assert sum(rowmap[r]['stage']['size'] for r in uncovered)<=8*1024**2
        roundtrips=[]
        for relative in uncovered:
            raw=(STAGE/relative).read_bytes();assert hashlib.sha256(raw).hexdigest()==rowmap[relative]['stage_sha256']
            restored=gzip.decompress(gzip.compress(raw,mtime=0))
            assert restored==raw
            roundtrips.append({'relative':relative,'bytes':len(raw),'sha256':hashlib.sha256(restored).hexdigest(),
                               'recovery':'PRESERVED_IN_PLACE_EXACT_BYTES','gzip_restore_roundtrip':'PASS'})
        initial_proof=shared.prove_before_mutate(STAGE,'prune_redundant_candidate_keep_historical_locators',
            classification='DUPLICATE_REGENERABLE',declared_role='released_candidate_runtime_only')
        scope=qualify_shared(initial_proof,HISTORICAL,str(REGISTRY),CUSTODY['manifest_path'],allowed)
        baseline=protected_roots();service_before=unit();assert service_before['ActiveState']=='active'
        fs_before_evidence=fs()
        run=OWN/('completion-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()))
        run.mkdir(mode=0o700)
        result.update({'run':str(run),'stage':str(STAGE),'retained_final':str(FINAL),'retained_old':str(OLD),
            'keep_files':sorted(keep),'retained_closure':sorted(closure),'registry_refs':refs,'scope':scope,
            'typed_data_leaves':leaf_facts,'recovery_roundtrips':roundtrips,'existing_custody_archive':CUSTODY['archive'],
            'custody_archive_sha256':CUSTODY['archive_sha256'],'custody_members_verified':len(coverage),
            'protected_roots_before':baseline,'service_before':service_before,'fs_before_evidence':fs_before_evidence,
            'stage_allocated_before':snapshot['stage_allocated_bytes'],'shared_mutation_lock':lock,
            'code_sha256':CODE_SHA256,'shared_proof_source_sha256':digest(shared.__file__)})
        inventory_receipt=persist(run/'predelete-inventory.json.gz',{'audit':snapshot,'shared_proof':initial_proof,
            'scope':scope,'retained_files':sorted(keep),'code_sha256':CODE_SHA256},compressed=True)
        result['predelete_inventory']=inventory_receipt
        try:
            fresh=shared.prove_before_mutate(STAGE,'prune_redundant_candidate_keep_historical_locators',
                classification='DUPLICATE_REGENERABLE',declared_role='released_candidate_runtime_only')
            qualify_shared(fresh,HISTORICAL,str(REGISTRY),CUSTODY['manifest_path'],typed_data_leaves()[0])
            assert fresh['target_snapshot']==initial_proof['target_snapshot'],'target_drift'
            assert fresh['control_generation']==initial_proof['control_generation'],'control_generation_drift'
            assert registry_refs()==refs and protected_roots()==baseline,'dependency_identity_drift'
            current_consumers=audit.consumers()
            assert not any(current_consumers[k] for k in ('process_hits','active_control_refs','aliases','unknowns'))
            assert snapshot['rows'] and audit.inventory(STAGE)=={r['relative']:r['stage'] for r in snapshot['rows']}
            result['fresh_shared_proof_id']=fresh['proof_id'];result['fresh_scope_consumers']=current_consumers
            result['fs_before_purge']=fs()
            persist(run/'predelete-intent.json',result)
            result['purge']=prune_exact(STAGE,snapshot['rows'],keep,progress)
            result['fs_immediate_after_purge']=fs()
            after=audit.inventory(STAGE);assert set(after)==closure,'unexpected_remaining_entries'
            for relative in keep:
                assert after[relative]==rowmap[relative]['stage'],'retained_metadata_changed'
                assert digest(STAGE/relative)==rowmap[relative]['stage_sha256'],'retained_hash_changed'
            assert not (STAGE/'venv').exists(),'candidate_runtime_not_retired'
            assert registry_refs()==refs and protected_roots()==baseline,'protected_dependency_changed'
            assert (ROOT/'06_services/hermes/hermes-agent').resolve()==FINAL
            audit.inode_hashes.clear()
            verified=0
            for row in snapshot['rows']:
                if row['custody']=='IDENTICAL_RETAINED_FINAL':
                    p=FINAL/row['relative'];before=audit.meta(p)
                    assert audit.file_hash(p,before)==row['stage_sha256'],'retained_final_recovery_hash_changed'
                    verified+=1
            result['final_recovery_files_verified_after_purge']=verified
            assert custody_coverage(CUSTODY)==coverage
            result['service_after']=unit();assert result['service_after']==service_before,'hermes_service_identity_changed'
            stub_rows=[{'relative':r,'stage':meta,'stage_sha256':rowmap[r].get('stage_sha256')} for r,meta in after.items()]
            result['repeat_noop']=prune_exact(STAGE,stub_rows,keep,{'removed_files':0,'removed_directories':0})
            result['stage_allocated_after']=sum(m['blocks']*512 for m in after.values())
            result['target_allocated_bytes_reclaimed']=result['stage_allocated_before']-result['stage_allocated_after']
            result['statvfs_immediate_available_delta']=result['fs_immediate_after_purge']['available_bytes']-result['fs_before_purge']['available_bytes']
            result['statvfs_immediate_inode_delta']=result['fs_immediate_after_purge']['free_inodes']-result['fs_before_purge']['free_inodes']
            result['status']='COMPLETED_CANDIDATE_RUNTIME_RETIREMENT_WITH_PRESERVED_HISTORY_STUB'
        except BaseException as exc:
            result.update(status='STOPPED_PRESERVING_REMAINING_ENTRIES',error_type=type(exc).__name__,error=str(exc)[:300],progress=progress)
        result['fs_final']=fs()
        result['remote_writes']=['exact candidate manifest-qualified removals',str(run)]
        result['capacity_live_mutated']=False;result['registry_mutated']=False
        receipt=persist(run/'completion-receipt.json',result)
        print(json.dumps({'receipt':receipt,'result':result},sort_keys=True))


if __name__=='__main__':main()
