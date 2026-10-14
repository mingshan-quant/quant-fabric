"""Worker187 source-binding adapter of original169/170; conditional maintenance package."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import types
import zipfile

BASE=Path(__file__).resolve().parent
HUB_RELEASE=Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release187-operational-v6/main-transport')
SCOPE='worker187_actual186_preserving_operational_v6'
VERDICT='QUALIFIED_WORKER187_CONDITIONAL_MAINTENANCE_PUBLICATION'
AUTHOR='01a1244c-5737-7570-824f-de5329d49165'
REVIEWER='01a12469-ab95-7950-b017-861ed7189976'
BUILD_SHA='9aaafcd1230d0ac58379b30cb71aa997801a88ce0e5f4ee6a50323980a5c2201'
ENGINE_SHA='66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6'
ADAPTER_SHA='bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab'
SOURCE_REVIEW_SHA='576ecfbdc546fe18fa6fed22eab45dca9ef0beba88e295b5e68af0fda5e6b052'
PLAN_SHA='ecc2e95eec0ebd20f787d698cd9be068c49eea8ff73d5346292601711e1329bf'
ENTRY_SHA='c94ad2414f1144acac0ee2f1a507dd1fdf6dae273a19d00ee19aab5da587d3e5'
SOURCE_MANIFEST_SHA='7700697c4b85de9ef83f563805faac48fa87fc48b1c8f99b2424c2ec3ff1aec3'
OLD=dict(package_sha256='8b3a5fae278ad351fb14b1075ec293da6f9c351ed99775defe409c7973a4a32a',
 manifest_sha256='134cfeeccb488b39a803bdcccf3de3a22dc94038c0f6dfc130dcbaccae483141',
 source_hash='762b63c8c4e019b506b766a4fe2b3bc8c9d01c150d13b5ed8b0ca11981ee5d2c',
 manifest_identity_hash='7f122763c7db9922e5c18a35e0bae67bdf6f8b3e112a645c18f2a69961b2b8a6')
sha=lambda b:hashlib.sha256(b).hexdigest()
FALSE_AUTHORITY=('formal_research_activation_authorized','model_execution_authorized',
 'freqtrade_switch_authorized','Hermes_signature','Registry_signature','resource_grant',
 'full_forward_research_qualified','Provider_authorized','new_budget_authorized','engine_authorized',
 'research_grant','native_Windows_already_passed','fullD','initialization_authorized',
 'config_adoption_authorized','requires_future_activation_for_publication')


def need(ok,reason):
    if not ok:raise ValueError(reason)


def read(path):
    for p in reversed(path.parents):need(stat.S_ISDIR(p.lstat().st_mode),'plain_ancestor')
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode)and before.st_nlink==1 and before.st_size<=4*1024*1024,'plain_bounded')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb')as f:
        opened=os.fstat(f.fileno());raw=f.read(4*1024*1024+1);after=os.fstat(f.fileno())
    sig=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(len(raw)==before.st_size and sig(before)==sig(opened)==sig(after)==sig(path.lstat()),'source_changed')
    return raw


def pinned(path,pin):
    raw=read(path);need(sha(raw)==pin,'pin:'+path.name);return raw


def identity(base=BASE):
    value=json.loads(read(base/'RELEASE_IDENTITY.json'))
    build=json.loads(pinned(base/'BUILD_IDENTITY.json',BUILD_SHA))
    for key in ('worker_version','scope','package_sha256','manifest_sha256','source_hash','manifest_identity_hash'):
        need(value[key]==build[key],'identity:'+key)
    need(value['worker_version']=='1.1.23.187'and value['scope']==SCOPE and value['author_thread_ids']==[AUTHOR],
         'fixed187_scope_author')
    need(build['base_identity']==dict(OLD,worker_version='1.1.23.186')
         and value['assembly_build_identity_sha256']==BUILD_SHA,'actual186_preimage')
    return value


def forbid_authority(review):
    for key in FALSE_AUTHORITY:need(review.get(key)is False,'forbidden_authority:'+key)


def package_binding(base=BASE):
    ident=identity(base)
    plan=json.loads(pinned(base/'source/INSTALL_PLAN_FINAL_R6.json',PLAN_SHA))
    entry=json.loads(pinned(base/'source/ENTRY_AND_REMAINING_FINAL_R6.json',ENTRY_SHA))
    source=json.loads(pinned(base/'review/source-results.json',SOURCE_REVIEW_SHA))
    need(source['verdict']=='LIMITED_SOURCE_GO'and source['must_fix']==[],'source_review')
    need(len(plan['Worker_members'])==61 and plan['Worker_actual_preimage_sha256']==OLD['source_hash']
         and plan['old186_getter_preserved']is True and plan['six_actual186_public_members_preserved']is True,
         'exact61_preserving_plan')
    need(entry['selected_mode']=='original_finite_positive_D_operational_bootstrap_v2'
         and entry['effects']['engine']is False and entry['effects']['grant']is False,'conditional_mode')
    package=pinned(base/'local-worker-client_windows_v1.1.23.187.zip',ident['package_sha256'])
    meta=json.loads(pinned(base/'local-worker-client_windows_v1.1.23.187_manifest.json',ident['manifest_sha256']))
    canonical=json.dumps(meta,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
    need(sha(canonical)==ident['manifest_identity_hash'],'semantic_manifest')
    rows={r['path']:r for r in meta['files']}
    with zipfile.ZipFile(io.BytesIO(package))as z:
        need(len(z.namelist())==len(set(z.namelist()))==len(rows)==166,'package_member_count')
        for name,row in rows.items():
            raw=z.read(name)
            need(sha(raw)==row['sha256']and len(raw)==row['size_bytes'],'package_member:'+name)
        for row in plan['Worker_members']:
            raw=z.read(row['target'])
            need(sha(raw)==row['sha256']and len(raw)==row['size_bytes'],'actual61:'+row['target'])
        need(sha(z.read('local_worker_client.py'))==ident['source_hash'],'runtime_source')
    preserve=json.loads(read(base/'PRESERVATION.json'))
    need(preserve['base_members']==136 and preserve['final_members']==166 and
         preserve['byte_identical_original_members']==135 and preserve['nonselected_method_bytes_exact']is True,
         'preservation_report')
    for n,pin in {**preserve['public_six'],**preserve['shared180']}.items():
        need(rows[n]['sha256']==pin,'public_or_shared180:'+n)
    return ident


def load_engine(base=BASE):
    ident=identity(base)
    pinned(base/'reuse/publish_worker169.py',ENGINE_SHA)
    tree=ast.parse(pinned(base/'reuse/publish_worker170.py',ADAPTER_SHA))
    changes={
      'fixed170_original_publisher':'fixed187_original_publisher','publish_worker170.py':'publish_worker187.py',
      '1.1.23.170':'1.1.23.187','canonical169_preimage_required':'canonical186_preimage_required',
      'qf170':'qf187','version170_occupied_no_takeover':'version187_occupied_no_takeover',
      'inspect_only_package_qualified':'conditional_maintenance_package_qualified',
      'inspect_only_no_adoption_or_research_qualification':'conditional_package_no_execution_authority'}
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='load_engine')
    seen=dict.fromkeys(changes,0)
    for n in ast.walk(fn):
        if isinstance(n,ast.Constant)and isinstance(n.value,str)and n.value in changes:
            old=n.value;n.value=changes[old];seen[old]+=1
    need(all(v>=1 for v in seen.values()),'original170_literal_contract')
    adapter=types.ModuleType('fixed187_original170');adapter.__file__=str(base/'publish_worker187.py')
    exec(compile(tree,str(base/'reuse/publish_worker170.py'),'exec'),adapter.__dict__)
    adapter.BASE,adapter.HUB_RELEASE,adapter.OLD,adapter.SCOPE=base,HUB_RELEASE,OLD,SCOPE
    adapter.LITERALS={
      'fresh':{'1.1.23.168':'1.1.23.186','worker_not_fresh_idle168':'worker_not_fresh_idle186',
               'worker168_identity_mismatch':'worker186_identity_mismatch'},
      'review_binding':{'QUALIFIED_WORKER169_HANDOFF_OBSERVE':VERDICT,
                        'readonly_diagnostic_only':'conditional_maintenance_only'},
      'main':{'local-worker-client_windows_v1.1.23.169.zip':'local-worker-client_windows_v1.1.23.187.zip',
        'local-worker-client_windows_v1.1.23.169_manifest.json':'local-worker-client_windows_v1.1.23.187_manifest.json',
        '.qf169-r1-next':'.qf187-r1-next',
        'local-worker-client_windows_v1.zip.qf169-r1-next':'local-worker-client_windows_v1.zip.qf187-r1-next',
        'local-worker-client_windows_v1_manifest.json.qf169-r1-next':'local-worker-client_windows_v1_manifest.json.qf187-r1-next',
        'worker168-preimage.zip':'worker186-preimage.zip',
        'worker168-preimage-manifest.json':'worker186-preimage-manifest.json'}}
    engine=adapter.load_engine(base);prior=engine.review_binding
    def review_binding(review_sha256):
        result=prior(review_sha256)
        review=json.loads(read(base/'review/results.json'))
        need(review.get('reviewer_thread_id')==REVIEWER and REVIEWER not in ident['author_thread_ids'],'nonauthor_review')
        need(review.get('assembly_build_identity_sha256')==BUILD_SHA
             and review.get('source_candidate_manifest_sha256')==SOURCE_MANIFEST_SHA
             and review.get('install_plan_sha256')==PLAN_SHA
             and review.get('entry_contract_sha256')==ENTRY_SHA,'final187_source_review_binding')
        for key in ('actual186_members_preserved_qualified','shared180_consumers_preserved_qualified',
                    'nine_method_rebase_qualified','conditional_maintenance_package_qualified',
                    'supervised_publication_qualified'):
            need(review.get(key)is True,'limited_review:'+key)
        forbid_authority(review)
        package_binding(base)
        return result
    engine.review_binding=review_binding
    return engine


def main(argv=None):
    need(BASE==HUB_RELEASE,'Main_fixed_Hub_staging_only')
    need(os.environ.get('QF_ROOT')in(None,'','/opt/quant-fabric'),'root_override')
    return load_engine().main(argv)


if __name__=='__main__':main()
