"""Freeze only the two-file 116->117 overlay; derive retained CAS/test adapters."""
import ast,hashlib,io,json,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
from context import B,save

P=B/'publication117';PREV=B.parent/'paired-readiness-20260913/publication116'
BASE=PREV/'worker-v116';NAME='local-worker-client_windows_v1'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def freeze(p,raw):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():assert p.read_bytes()==raw,str(p)
    else:
        with p.open('xb') as f:f.write(raw)

class VersionOverlay(ast.NodeTransformer):
    def visit_Constant(self,node):
        if type(node.value) is int and node.value in (115,116):node.value+=1
        elif isinstance(node.value,str) and not re.fullmatch('[0-9a-f]{64}',node.value):
            node.value=re.sub('115|116',lambda m:str(int(m.group())+1),node.value)
        return node
    def visit_alias(self,node):
        if node.name=='publish_worker_v116':node.name='publish_worker_v117'
        return node

def adapters(old,new,receipt_sha):
    source=PREV/'publish_worker_v116.py';tree=VersionOverlay().visit(ast.parse(source.read_bytes()))
    for n in tree.body:
        if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name):
            if n.targets[0].id=='PINS':n.value=ast.parse(repr({116:old,117:new}),mode='eval').body
            elif n.targets[0].id=='RECEIPT_SHA':n.value=ast.Constant(receipt_sha)
    class OverlayMembers(ast.NodeTransformer):
        def visit_Call(self,n):
            self.generic_visit(n)
            if isinstance(n.func,ast.Name) and n.func.id=='require' and len(n.args)==2 and isinstance(n.args[1],ast.Constant) and n.args[1].value=='unexpected_member_change':
                return ast.parse('require(set(current.members) == set(new.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT,"qf_paired_worker.py"}, "unexpected_member_change")').body[0].value
            return n
    tree=OverlayMembers().visit(tree);ast.fix_missing_locations(tree)
    freeze(P/'publish_worker_v117.py',(ast.unparse(tree)+'\n').encode())
    test=PREV/'test_publication116.py';tree=VersionOverlay().visit(ast.parse(test.read_bytes()))
    for n in tree.body:
        if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='BASE':
            n.value=ast.parse('HERE.parent.parent / "paired-readiness-20260913/publication116/worker-v116"',mode='eval').body
    class FreshGate(ast.NodeTransformer):
        def visit_BinOp(self,n):
            self.generic_visit(n)
            if isinstance(n.left,ast.Name) and n.left.id=='D' and isinstance(n.right,ast.Constant) and n.right.value=='candidate/worker_dispatch_gate.py':
                return ast.parse('HERE.parent / "preimage/10_scripts/worker_dispatch_gate.py"',mode='eval').body
            return n
    tree=FreshGate().visit(tree);ast.fix_missing_locations(tree)
    freeze(P/'test_publication117.py',(ast.unparse(tree)+'\n').encode())
    return {'publisher_parent_sha256':sha(source.read_bytes()),'test_parent_sha256':sha(test.read_bytes()),
            'mechanical_delta':'116->117 release constants; exact same 26 members, changed client+paired receiver; current source gate fixture',
            'publisher_sha256':sha((P/'publish_worker_v117.py').read_bytes()),'test_sha256':sha((P/'test_publication117.py').read_bytes())}

def main():
    archive=(BASE/(NAME+'_v116.zip')).read_bytes();mr=(BASE/(NAME+'_v116_manifest.json')).read_bytes()
    manifest=json.loads(mr)
    old={'archive':sha(archive),'manifest':sha(mr),'source':manifest['source_hash']}
    assert old=={'archive':'441b7c1ba237b9e46446f43cbb4bc2ac404fbf23a29fa9c169bebb513cad824e','manifest':'1a1e4f9262204081304bfbf9d29c3a77fb05cf1d2a03d4bfa24ebd92a17481ca','source':'ab215e875ba620be2997304d39c7b7e908e29403c6cfcad63e2cf67e627bf56a'}
    assert (B/'preimage/11_packages'/ (NAME+'_manifest.json')).read_bytes()==mr
    with zipfile.ZipFile(io.BytesIO(archive)) as z:members={n:z.read(n) for n in z.namelist()}
    assert len(members)==26
    target=dict(members)
    for name in ('qf_paired_worker.py','local_worker_client.py'):
        target[name]=(B/'worker/candidate'/name).read_bytes()
    client=target['local_worker_client.py'];line=b'VERSION = "1.1.23.116"'
    assert client.count(line)==1
    target['local_worker_client.py']=client.replace(line,b'VERSION = "1.1.23.117"',1)
    assert {n for n in members if members[n]!=target[n]}=={'local_worker_client.py','qf_paired_worker.py'}
    assert sha(target['qf_paired_calibration.py'])=='0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05'
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name,raw in sorted(target.items()):
            if name.endswith('.py'):compile(raw,name,'exec')
            info=zipfile.ZipInfo(name,date_time=(2026,9,13,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16
            z.writestr(info,raw);freeze(P/'worker-v117'/name,raw)
    package=out.getvalue();stamp=P/'build-time.json'
    if not stamp.exists():freeze(stamp,enc({'at':datetime.now(timezone.utc).isoformat()}))
    now=json.loads(stamp.read_bytes())['at']
    manifest.update(worker_version='V1.1.23.117',current_worker_version='V1.1.23.117',manifest_id=NAME+'_V1.1.23.117',
        generated_at=now,updated_at=now,source_hash=sha(target['local_worker_client.py']),package_hash=sha(package),zip_sha256=sha(package),
        package_size_bytes=len(package),files=[{'path':n,'sha256':sha(raw)} for n,raw in sorted(target.items())],
        based_on_local_release={'version':'1.1.23.116',**old},rollback={'scope':'retained116 formal updater; no direct Windows mutation',**old})
    manifest['capabilities']=sorted(set(manifest['capabilities'])|{'paired_live_preflight_v1'})
    manifest['paired_live_preflight_patch']={'schema':'qf_paired_live_preflight_v1','task_type':'research_paired_calibration',
        'module_sha256':sha(target['qf_paired_worker.py']),'engine_unchanged':True,'economic_execution_performed':False,'independent_acceptance':False}
    mr=enc(manifest)+b'\n'
    receipt={'source_sha256':manifest['source_hash'],'package_sha256':sha(package),'manifest_sha256':sha(mr),
             'manifest_identity_sha256':sha(enc(manifest)),'package_members':26,'independent_acceptance':False,
             'candidate_client_sha256_before_version_field':sha(client),'candidate_receiver_sha256':sha(target['qf_paired_worker.py'])}
    rr=enc(receipt)+b'\n';new={'archive':sha(package),'manifest':sha(mr),'source':manifest['source_hash']}
    for name,raw in [(NAME+'_v117.zip',package),(NAME+'_v117_manifest.json',mr),('CAS_RECEIPT.json',rr)]:freeze(P/'worker-v117'/name,raw)
    adap=adapters(old,new,sha(rr))
    report={'base':old,'target':new,'receipt_sha256':sha(rr),'changed_members':['local_worker_client.py','qf_paired_worker.py'],
            'added_members':[],'published':False,'adapters':adap}
    freeze(P/'build-receipt.json',enc(report)+b'\n');print(json.dumps(report))

if __name__=='__main__':main()
