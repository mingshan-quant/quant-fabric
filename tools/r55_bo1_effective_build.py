"""Construct a new fixed control; never publish, stop, install, or contact Hub.

--candidate-only records UNKNOWN Git provenance. For actual release Main must
give the actual integrated commit after checking its four source bytes. Output
is exclusive: every invocation needs a new controlled output directory.
"""
import argparse
import ast
import copy
import difflib
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile

D=Path(__file__).resolve().parents[1]
CHANGED=('executor/freqtrade_bootstrap.py','executor/freqtrade_native_supervisor.py',
         'executor/native_recovery_v1.py','executor/native_child_code_adoption_v1.py')


def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def encoded(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def need(ok,why):
    if not ok:raise RuntimeError(why)


def build(out,commit=None,*,base):
    BASE=Path(base).resolve(strict=True)
    need(commit is None or re.fullmatch('[0-9a-f]{40}',commit),'actual_full_commit_required')
    if commit is not None:
        relative=str(Path(__file__).resolve().relative_to(D))
        need(Path(__file__).read_bytes()==subprocess.check_output(
             ['git','-C',str(D),'show',commit+':'+relative],timeout=15),'builder_commit_byte_mismatch')
    out=Path(out);out.mkdir(mode=0o700,parents=False,exist_ok=False)
    def put(name,raw):
        p=out/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    oldmanifest=(BASE/'SOURCE_MANIFEST.json').read_bytes()
    need(pin(oldmanifest)=={'bytes':4789,'sha256':'959e93bae593e3f423c44639c4ce5bfc92725c327067791ede645f075aab1e36'},'adopted_A6_manifest')
    oldcustody=(BASE/'SOURCE_CUSTODY_RECEIPT.json').read_bytes()
    need(pin(oldcustody)=={'bytes':2359,'sha256':'23b155f168b4d5f3d17efdbc508b52cb528d2171fb495c7b12f672f58190a102'},'adopted_A6_custody')
    before=json.loads(oldmanifest);files={};sources={};members={}
    names=set(before['files'])|set(CHANGED)
    need(len(names)==32,'exact32')
    diffs=[]
    for name in sorted(names):
        raw=(D/name).read_bytes() if name in CHANGED else (BASE/'TREE'/name).read_bytes()
        compile(raw,name,'exec');files[name]=pin(raw);members[name]=raw
        sources[name]=({'kind':'GIT_CHANGED_MEMBER','commit':commit}if name in CHANGED else
                       {'kind':'FIXED_PREVIOUS_RELEASE_MEMBER','assembly_commit':before['source_commit'],
                        'manifest_pin':pin(oldmanifest)})
        if name in CHANGED and commit is not None:
            need(raw==subprocess.check_output(['git','-C',str(D),'show',commit+':'+name],timeout=15),
                 'source_commit_byte_mismatch:'+name)
        if name not in CHANGED:need(files[name]==before['files'][name],'unexpected_member_change:'+name)
        else:
            previous=(BASE/'TREE'/name).read_text()if name in before['files']else''
            diffs.extend(difflib.unified_diff(previous.splitlines(True),raw.decode().splitlines(True),fromfile='a/'+name,tofile='b/'+name))
    patch=''.join(diffs).encode();put('FOUR_MODULE_COMPLETE.diff',patch)
    manifest={'source_commit':commit,'files':files}
    mr=encoded(manifest);put('SOURCE_MANIFEST.json',mr)
    custody={'schema':'qf.r55.native-test-source-custody.v1','source_commit':commit,
        'source_tag':None,'Git_source_status':'ACTUAL_INTEGRATION_AND_FIXED_BASE_MEMBER_BYTE_MATCH'if commit else'CANDIDATE_NOT_COMMITTED_NO_ROOT_ADOPTION',
        'source_manifest_sha256':pin(mr)['sha256'],'source_counts':32,
        'owner_authorization_sha256':json.loads(oldcustody)['owner_authorization_sha256'],
        'Claude_review':'POST_ADOPTION_PENDING_NOT_GO','runtime_or_financial_acceptance_claimed':False,
        'assembly':{'base_manifest_pin':pin(oldmanifest),'base_custody_pin':pin(oldcustody),
            'base_source_commit':before['source_commit'],'four_module_patch':pin(patch),
            'changed_members':list(CHANGED),'unchanged_members':sorted(names-set(CHANGED)),
            'member_provenance':sources,
            'source_commit_scope':'construction_source_and_changed_members; unchanged_dependencies_pinned_to_base',
            'original_record_binding_input_and_economic_source_unchanged':True}}
    cr=encoded(custody);put('SOURCE_CUSTODY_RECEIPT.json',cr)
    stream=io.BytesIO()
    with gzip.GzipFile(filename='',mode='wb',fileobj=stream,mtime=0)as gz:
        with tarfile.open(fileobj=gz,mode='w',format=tarfile.PAX_FORMAT)as tar:
            docs={'SOURCE_MANIFEST.json':mr,'SOURCE_CUSTODY_RECEIPT.json':cr,
                  **members}
            for name,raw in sorted(docs.items()):
                info=tarfile.TarInfo(name);info.size=len(raw);info.mode=0o444
                info.uid=info.gid=0;info.uname=info.gname='';info.mtime=0
                tar.addfile(info,io.BytesIO(raw))
    ar=stream.getvalue();put('SOURCE32_BO1_EFFECTIVE_CODE.source.tar.gz',ar)
    root='/opt/quant-fabric/06_services/research-executor-v1/releases/r55-bo1-effective-'+pin(ar)['sha256']
    oldpolicy=(BASE/'native_boot_recovery_v1.json').read_bytes()
    need(pin(oldpolicy)=={'bytes':7346,'sha256':'c01699a0d767a7df08da1e326fe4f48c6755920d22d962b2b65b2cecb16b9d19'},'actual_boot_policy')
    policy=json.loads(oldpolicy);newpolicy=copy.deepcopy(policy)
    newpolicy.update(control_release_root=root,control_manifest_pin=pin(mr),control_custody_pin=pin(cr))
    need({k:v for k,v in newpolicy.items()if not k.startswith('control_')}==
         {k:v for k,v in policy.items()if not k.startswith('control_')},'only_control_bindings_change')
    pr=encoded(newpolicy);put('native_boot_recovery_v1.json',pr)
    oldwrapper=(BASE/'PARENT_CONTROL_ATOMIC_EXEC8226_R1.py').read_bytes()
    need(pin(oldwrapper)=={'bytes':14270,'sha256':'68cf96295b58c10833ac372640b1dcc3a41983379102a25fdd1f1e3d1aeb3537'},'actual_parent_wrapper')
    rebind={'CONTROL':root,'CONTROL_MANIFEST':pin(mr),'CONTROL_CUSTODY':pin(cr),
            'CONTROL_MEMBERS':sorted(files),'POLICY_PIN':pin(pr),'MAX_MEMBER_BYTES':max(v['bytes']for v in files.values())}
    class Bind(ast.NodeTransformer):
        def visit_Assign(self,n):
            if len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id in rebind:
                n.value=ast.parse(repr(rebind[n.targets[0].id]),mode='eval').body
            return self.generic_visit(n)
        def visit_Call(self,n):
            if isinstance(n.func,ast.Attribute)and n.func.attr=='execve':
                env=ast.literal_eval(n.args[2]);need(env['PYTHONPATH']==policy['control_release_root'],'old_exec_control')
                env['PYTHONPATH']=root;n.args[2]=ast.parse(repr(env),mode='eval').body
            return self.generic_visit(n)
    # Keep original formatting. ast.unparse differs between Python minors and
    # must not silently change a fixed wrapper's bytes on another constructor.
    original_text=oldwrapper.decode();lines=original_text.splitlines(keepends=True)
    offsets=[0]
    for line in lines:offsets.append(offsets[-1]+len(line))
    replacements=[]
    def substitute(node,value):
        replacements.append((offsets[node.lineno-1]+node.col_offset,
                             offsets[node.end_lineno-1]+node.end_col_offset,repr(value)))
    for n in ast.walk(ast.parse(original_text)):
        if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id in rebind:
            substitute(n.value,rebind[n.targets[0].id])
        if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='execve':
            env=ast.literal_eval(n.args[2]);need(env['PYTHONPATH']==policy['control_release_root'],'old_exec_control')
            env['PYTHONPATH']=root;substitute(n.args[2],env)
    need(len(replacements)==len(rebind)+1,'exact_constant_and_env_replacements')
    text=original_text
    for start,end,value in sorted(replacements,reverse=True):text=text[:start]+value+text[end:]
    wr=text.encode();compile(wr,'fixed new parent','exec')
    expected=Bind().visit(ast.parse(oldwrapper));ast.fix_missing_locations(expected)
    need(ast.dump(expected,include_attributes=False)==ast.dump(ast.parse(wr),include_attributes=False),
         'wrapper_only_fixed_bindings_changed')
    put('PARENT_CONTROL_BO1_EFFECTIVE_R1.py',wr)
    import sys
    sys.path.insert(0,str(D))
    from executor import native_recovery_v1 as R
    from executor import native_child_code_adoption_v1 as M
    need(Path(R.__file__).resolve()==D/'executor/native_recovery_v1.py'
         and Path(M.__file__).resolve()==D/'executor/native_child_code_adoption_v1.py','builder_loaded_candidate_source')
    ep={'schema_version':1,'kind':M.KIND,'LIVE':False,'run_id':M.RUN,'package_sha256':M.PACKAGE,
        'record_sha256':M.RECORD_SHA,'original_boot_id':M.BOOT,'original_execution_root':M.OLD_ROOT,
        'original_configuration_sha256':M.IMMUTABLE_CFG,'original_start_attempt':M.START,
        'effective_control_root':root,'files':{k:{'source':r,'original':p,'effective':files[r]}for k,(r,p)in M.FILES.items()}}
    put('native_effective_code_v1.json',encoded(ep))
    wrapper='/opt/quant-fabric/10_scripts/r55_native_parent_bo1_effective_r1.py'
    units=R.deployment_units(newpolicy,wrapper=wrapper,python='/opt/quant-fabric/06_services/freqtrade/venv/bin/python')
    need(len([n for n in units if n.endswith('.mount')])==14,'existing14_mounts')
    for name,body in units.items():put('SYSTEMD/'+name,body.encode())
    receipt={'state':'FIXED_CANDIDATE_NOT_ADOPTED','Root_actions':0,'source_commit':commit,
        'Git_provenance_UNKNOWN':commit is None,'control_root':root,'wrapper_Root':wrapper,
        'original_execution_and_record_unchanged':True,'changed_modules':list(CHANGED),
        'outputs':{str(p.relative_to(out)):pin(p.read_bytes())for p in sorted(out.rglob('*'))if p.is_file()}}
    put('BUILD_RECEIPT.json',encoded(receipt));return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--base',required=True)
    group=p.add_mutually_exclusive_group(required=True);group.add_argument('--source-commit');group.add_argument('--candidate-only',action='store_true')
    a=p.parse_args();r=build(a.out,a.source_commit,base=a.base)
    print(json.dumps({'state':r['state'],'out':a.out,'control_root':r['control_root'],
        'Git_provenance_UNKNOWN':r['Git_provenance_UNKNOWN'],'Root_actions':0}))
