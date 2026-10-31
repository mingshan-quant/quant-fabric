"""Read-only historical SOP authority evidence. Not connected to the entry consumer.

This reader never publishes a SOP, activates entry, or grants business adoption.
Repository layout is a local observation, not origin or publication proof.
"""
import hashlib,json,os,stat,subprocess
from pathlib import Path,PurePosixPath

SOP_ID='1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m'
R53_AUTHORITY_RECEIPT='docs/sop/R53_SOP_AUTHORITY_SWITCH_RECEIPT.json'
R53_AUTHORITY_BINDING='docs/sop/R53_SOP_AUTHORITY_SWITCH_BINDING.json'
R53_ORIGINAL_RECEIPT_SHA='1bb6095228748a00b58e0363d9a363d9b963a0fc3b3e46c9ed9fcb4619c7f5da'
R53_HEADER_CANDIDATE='R53；状态按同版回证核定；生效切换须Main风险审查、固定发布、冷读和Drive固定ID指针全文回读；01最新有效Owner原话优先。'
R53_REVIEWED_SOURCE='fe52b78e02d7315757b92112298f2ccb2a58b929'
R53_FIXED_COMMIT='1927a677f10bf2dfee17d29032de309b8158e5a5'
R53_FIXED_TAG='r53-entry-20261030'
R53_FIXED_TAG_OBJECT='61af4a20bc6545ac0d9b79574474c3da4e4628ed'
R53_FIXED_SOP_SHA='dc16ae33b489c2e8175f23f8c15a62e640c5d070ab3732172d8e7b4150136f5a'
R53_COLD_READ='docs/sop/R53_SOP_COLD_READ_ORIGINAL.json'
R53_POINTER_RAW='docs/sop/R53_SOP_POINTER_FULL_READBACK.md'
R53_COLD_READ_SHA='797260c225aed65b722774a1c9b2526ebbb68930447f5659417f5cf5ac9a3415'
R53_POINTER_RAW_SHA='084ea85df6a92e79d75fc4ebf994b15dbb64acb19580cf198c509192cde711e5'
R53_REVIEW_DIR='docs/reviews/r53/entry-r53-opus-high-r6'

def source_file(root,name,bound=65536):
    root=Path(root).resolve();rel=PurePosixPath(name)
    if rel.is_absolute()or '\\'in name or ':'in name or '\0'in name or any(p in ('','.','..')for p in name.split('/')):raise ValueError('unsafe_relative_path')
    path=root.joinpath(*rel.parts)
    if not path.resolve().is_relative_to(root):raise ValueError('outside_root')
    for item in (path,*path.parents):
        if item==root:break
        if item.is_symlink():raise ValueError('symlink_not_allowed')
    s=path.stat()
    if not stat.S_ISREG(s.st_mode)or s.st_size>bound:raise ValueError('regular_file_or_byte_bound')
    raw=path.read_bytes();a=path.stat()
    if (len(raw),s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)!=(a.st_size,a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns):raise ValueError('changed_while_reading')
    return raw

def _repository_layout(root,git):
    """Check local layout/backlink consistency, not origin or publication.

    Alternates and local refs are permitted; this does not attest a remote.
    """
    if Path(git('rev-parse','--show-toplevel').decode('utf-8').strip()).resolve()!=root:
        raise ValueError('published_repository_root')
    gitdir=Path(git('rev-parse','--absolute-git-dir').decode('utf-8').strip()).resolve()
    marker=root/'.git'
    if marker.is_symlink():raise ValueError('repository_git_marker_symlink')
    if marker.is_dir():
        if gitdir!=marker.resolve():raise ValueError('repository_gitdir_origin')
        return 'PRIMARY_CLONE'
    text=source_file(root,'.git',4096).decode('utf-8')
    if not text.startswith('gitdir: ')or text.count('\n')>1:raise ValueError('repository_worktree_marker')
    named=Path(text[len('gitdir: '):].strip())
    if not named.is_absolute():named=root/named
    if named.resolve()!=gitdir:raise ValueError('repository_worktree_gitdir')
    backlink=Path(source_file(gitdir,'gitdir',4096).decode('utf-8').strip())
    if not backlink.is_absolute():backlink=gitdir/backlink
    if backlink.resolve()!=marker.resolve():raise ValueError('repository_worktree_backlink')
    return 'LINKED_WORKTREE'

def _effective_sop_authority(root,original,sop):
    """Pinned local Git objects and historical evidence, not live publication."""
    issues=[];phase='UNKNOWN_UNVERIFIED';binding={}
    def git(*args):
        env={k:v for k,v in os.environ.items()if not k.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(['git','-C',str(root),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=5,env=env)
    try:
        if len(original)!=1064 or hashlib.sha256(original).hexdigest()!=R53_ORIGINAL_RECEIPT_SHA:
            raise ValueError('original_receipt_bytes')
        receipt=json.loads(original.decode('utf-8'))
        if type(receipt)is not dict:raise ValueError('receipt_shape')
        if (receipt.get('runtime_or_producer_adopted')is not False
          or type(receipt.get('migration_deliveries_accepted'))is not int
          or receipt.get('migration_deliveries_accepted')!=0
          or receipt.get('observation_24h')!='NOT_STARTED'):raise ValueError('historical_business_status')
        source_binding=json.loads(source_file(root,R53_AUTHORITY_BINDING,2048).decode('utf-8'))
        expected_binding={'schema':'qf.r53.sop-authority-switch-binding.v2','original_receipt_path':R53_AUTHORITY_RECEIPT,'original_receipt_bytes':1064,'original_receipt_sha256':R53_ORIGINAL_RECEIPT_SHA,'fixed_sop_bytes':16368,'fixed_sop_sha256':R53_FIXED_SOP_SHA,'historical_r6_review_receipt_path':R53_REVIEW_DIR+'/review-receipt.json','historical_r6_review_receipt_sha256':'328b1b43a587e77b35254c9b4702bf2c1ed5cd4a8913ec384ad8dfa8cc52b16b','historical_r6_review_input_sources_sha256':'7f26ebce75ca55fa238c2feed9891696c9d478c2935605f2d2bcc8a672cc1110','cold_read_receipt_path':R53_COLD_READ,'drive_pointer_path':R53_POINTER_RAW}
        if type(source_binding)is not dict or set(source_binding)!=set(expected_binding):raise ValueError('binding_shape')
        if any(type(source_binding[k])is not type(value)or source_binding[k]!=value for k,value in expected_binding.items()):
            raise ValueError('binding_identity')
        layout=_repository_layout(root,git)
        if (receipt.get('state')!='GIT_SOP_SINGLE_CANONICAL_AUTHORITY_EFFECTIVE'
          or receipt.get('fixed_git_commit')!=R53_FIXED_COMMIT
          or receipt.get('tag')!=R53_FIXED_TAG or receipt.get('tag_annotated_object')!=R53_FIXED_TAG_OBJECT
          or receipt.get('drive_fixed_file_id')!=SOP_ID or receipt.get('full_raw_readback_equal')is not True):
            raise ValueError('receipt_identity')
        if (git('cat-file','-t',R53_FIXED_COMMIT).strip()!=b'commit'
          or git('cat-file','-t',R53_FIXED_TAG_OBJECT).strip()!=b'tag'
          or git('rev-parse','refs/tags/'+R53_FIXED_TAG).strip().decode()!=R53_FIXED_TAG_OBJECT
          or git('rev-parse','refs/tags/'+R53_FIXED_TAG+'^{}').strip().decode()!=R53_FIXED_COMMIT):
            raise ValueError('published_tag_chain')
        fixed=git('cat-file','blob',R53_FIXED_COMMIT+':SOP.md')
        if len(fixed)!=source_binding.get('fixed_sop_bytes')or hashlib.sha256(fixed).hexdigest()!=R53_FIXED_SOP_SHA:
            raise ValueError('fixed_sop_blob')
        review_path=R53_REVIEW_DIR+'/review-receipt.json'
        review_raw=git('cat-file','blob',R53_FIXED_COMMIT+':'+review_path)
        if hashlib.sha256(review_raw).hexdigest()!=source_binding.get('historical_r6_review_receipt_sha256'):raise ValueError('review_receipt_hash')
        review=json.loads(review_raw.decode('utf-8'))
        for name,digest in review['files'].items():
            if name not in {'INPUT_SOURCES.json','final.md','native-init.json','native-result-meta.json','process.json'}:
                raise ValueError('review_file_name')
            raw=git('cat-file','blob',R53_FIXED_COMMIT+':'+R53_REVIEW_DIR+'/'+name)
            if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('review_file_hash')
        subject=git('cat-file','blob',R53_FIXED_COMMIT+':'+R53_REVIEW_DIR+'/INPUT_SOURCES.json')
        if (hashlib.sha256(subject).hexdigest()!=source_binding.get('historical_r6_review_input_sources_sha256')
          or review.get('subject_sha256')!=source_binding.get('historical_r6_review_input_sources_sha256')):raise ValueError('review_subject_hash')
        subject_doc=json.loads(subject.decode('utf-8'))
        if type(subject_doc)is not dict or subject_doc.get('reviewed_commit')!=R53_REVIEWED_SOURCE:
            raise ValueError('review_subject_commit')
        changes=subject_doc.get('changes')
        if type(changes)is not dict or type(changes.get('SOP.md'))is not dict:
            raise ValueError('review_subject_SOP_change')
        reviewed_after=changes['SOP.md'].get('after')
        if (type(reviewed_after)is not dict or reviewed_after.get('mode')!='100644'
          or type(reviewed_after.get('bytes'))is not int or reviewed_after['bytes']!=len(fixed)
          or reviewed_after.get('sha256')!=R53_FIXED_SOP_SHA):
            raise ValueError('review_subject_SOP_identity')
        final=git('cat-file','blob',R53_FIXED_COMMIT+':'+R53_REVIEW_DIR+'/final.md').decode('utf-8')
        lines=[x.strip()for x in final.splitlines()if x.strip()]
        if lines[0]!='# Verdict: **GO**'or lines[-2:]!=['INPUT_SOURCES.json SHA256: '+review['subject_sha256'],'Blockers: 0']:
            raise ValueError('original_review_not_GO')
        cold_raw=source_file(root,R53_COLD_READ,16384);pointer=source_file(root,R53_POINTER_RAW,4096)
        if (hashlib.sha256(cold_raw).hexdigest()!=R53_COLD_READ_SHA or receipt.get('cold_read_receipt_sha256')!=R53_COLD_READ_SHA
          or hashlib.sha256(pointer).hexdigest()!=R53_POINTER_RAW_SHA or receipt.get('pointer_sha256')!=R53_POINTER_RAW_SHA
          or len(pointer)!=receipt.get('pointer_bytes')):
            raise ValueError('original_evidence_hash')
        cold=json.loads(cold_raw.decode('utf-8'))
        if cold.get('merge_commit')!=R53_FIXED_COMMIT or R53_FIXED_COMMIT.encode()not in pointer:raise ValueError('original_evidence_commit')
        if cold.get('reviewed_source_commit')!=R53_REVIEWED_SOURCE:
            raise ValueError('reviewed_source_commit')
        reviewed_sop=git('cat-file','blob',R53_REVIEWED_SOURCE+':SOP.md')
        if reviewed_sop!=fixed:raise ValueError('reviewed_SOP_not_fixed_SOP')
        binding={'authority_basis':'OFFLINE_HISTORICAL','repository_layout':layout,'reviewed_source_commit':R53_REVIEWED_SOURCE,'reviewed_SOP_equals_fixed_SOP':True,'fixed_commit':R53_FIXED_COMMIT,'tag_object':R53_FIXED_TAG_OBJECT,'fixed_sop_sha256':hashlib.sha256(fixed).hexdigest(),'current_sop_sha256':hashlib.sha256(sop).hexdigest()if sop is not None else None,'historical_r6_review_subject_sha256':review['subject_sha256'],'current_change_review_verified':False}
        parts=fixed.split(b'\n\n',2)
        candidate=parts[0]+b'\n\n'+R53_HEADER_CANDIDATE.encode()+b'\n\n'+parts[2]
        if sop is None:
            phase='HISTORICAL_RECEIPT_GIT_SINGLE_CANONICAL'
        elif sop==candidate:
            phase='HEADER_PUBLICATION_PENDING'
        elif fixed==sop:phase='GIT_SINGLE_CANONICAL_EFFECTIVE'
        else:
            issues.append('sop_unpublished_amendment_claimed_current');phase='GIT_FIXED_CANONICAL_CURRENT_AMENDMENT_UNPUBLISHED'
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,IndexError,RecursionError,subprocess.SubprocessError):
        issues.append('r53_effective_authority_original_evidence')
    return phase,binding,issues

def inspect(root):
    """Compatibility-only historical phase projection; not for entry consumers.

    Local layout/refs do not prove origin or publication. Current authority
    needs a separately reviewed current-publication receipt consumer.
    """
    root=Path(root).resolve()
    try:
        original=source_file(root,R53_AUTHORITY_RECEIPT,2048)
        sop=source_file(root,'SOP.md',32768)
        phase,binding,issues=_effective_sop_authority(root,original,sop)
    except(OSError,ValueError,UnicodeError,RecursionError):
        phase,binding,issues='UNKNOWN_UNVERIFIED',{},['r53_effective_authority_original_evidence']
    status={'HEADER_PUBLICATION_PENDING':'PENDING_NEW_FIXED_TAG_COLD_READ_AND_DRIVE_FULL_READBACK',
      'GIT_SINGLE_CANONICAL_EFFECTIVE':'NO_HEADER_CANDIDATE'}.get(phase,'UNKNOWN')
    return {'schema':'qf.r53.historical-sop-authority.v1','ok':not issues,'issues':issues,
      'authority_phase':phase,'authority_binding':binding,'authority_evidence_basis':'OFFLINE_HISTORICAL'if binding else'UNKNOWN','header_publication_status':status,
      'entry_step0_complete':False,'business_or_consumer_adoption':False,
      'online_link_readback_verified':False}

def inspect_historical(root):
    """Historical originals only; never evaluate the current SOP or activation.

    Consumers must check their own candidate/publication contract. A verified
    historical receipt, even here, cannot grant a current rule or runtime GO.
    """
    root=Path(root).resolve()
    try:
        original=source_file(root,R53_AUTHORITY_RECEIPT,2048)
        phase,binding,issues=_effective_sop_authority(root,original,None)
    except(OSError,ValueError,UnicodeError,RecursionError):
        phase,binding,issues='UNKNOWN_UNVERIFIED',{},['r53_effective_authority_original_evidence']
    return {'schema':'qf.r53.historical-sop-authority.v1','ok':not issues,'issues':issues,
      'authority_phase':phase,'authority_binding':binding,
      'authority_evidence_basis':'OFFLINE_HISTORICAL'if binding else'UNKNOWN',
      'header_publication_status':'NOT_EVALUATED_HISTORICAL_ONLY',
      'entry_step0_complete':False,'business_or_consumer_adoption':False,
      'online_link_readback_verified':False}
