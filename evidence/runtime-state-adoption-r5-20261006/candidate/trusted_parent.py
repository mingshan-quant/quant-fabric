"""Fixed state-parent import closure, not a general Python module loader.

The expected release SHA must be embedded in the independently reviewed observer
hook, not selected by a queue/request or taken only from self-reported config.
No source observation, Git, credentials, network or installation here.
"""
from contextlib import contextmanager
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import types

PREFIX='10_scripts/github_delivery_state_r5'
ORDER=('runtime_visibility.py','canonical_headers.py','readonly_sources.py','state_consumer.py',
       'reader_process.py','state_feedback.py','state_gateway.py','hub_github_delivery.py')
CHILD={'runtime_visibility.py','canonical_headers.py','readonly_sources.py','state_consumer.py'}
PATHS={name:(('10_scripts/hub_github_delivery.py') if name=='hub_github_delivery.py' else PREFIX+
            ('/reader/' if name in CHILD else '/parent/')+name)
       for name in ORDER}

def require(ok,reason):
    if not ok:raise ValueError('state_parent:'+reason)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def read(path,limit=65536):
    p=Path(path);require(p.is_absolute() and p.resolve(strict=True)==p,'PATH_LINK_OR_ALIAS')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno());require(stat.S_ISREG(before.st_mode) and before.st_size<=limit,'SOURCE_BOUND')
        raw=stream.read(limit+1);after=os.fstat(stream.fileno())
        require(len(raw)<=limit and (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
                (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'SOURCE_CHANGED')
    return raw

def release(root,path,expected):
    root=Path(root);require(root.is_absolute() and root.resolve(strict=True)==root,'ROOT_BINDING')
    require(Path(path)==root/PREFIX/'release.json','FIXED_RELEASE_PATH')
    raw=read(path);require(type(expected) is str and len(expected)==64 and sha(raw)==expected,'TRUSTED_RELEASE_PIN')
    value=json.loads(raw)
    require(type(value) is dict and set(value)=={'schema','root','parent_modules','child_modules','launch_contract'} and
            value['schema']=='quant-fabric/state-parent-release/1' and value['root']==str(root),'RELEASE_SHAPE')
    rows=value['parent_modules'];require(type(rows) is dict and set(rows)==set(ORDER),'EXACT_PARENT_CLOSURE')
    for name,row in rows.items():
        require(type(row) is dict and set(row)=={'path','sha256'} and row['path']==PATHS[name] and
                type(row['sha256']) is str and len(row['sha256'])==64 and
                all(c in '0123456789abcdef' for c in row['sha256']),'FIXED_PARENT_MAPPING')
    expected_files=set(ORDER)-CHILD-{'hub_github_delivery.py'}
    directory=root/PREFIX/'parent';require(directory.resolve(strict=True)==directory and
        {f.name for f in directory.iterdir()}==expected_files,'PARENT_DIRECTORY_NOT_CLOSED')
    children=value['child_modules']
    require(type(children) is dict and set(children)==CHILD and all(children[n]==rows[n]['sha256'] for n in CHILD),'SHARED_CHILD_SOURCE_IDENTITY')
    directory=root/PREFIX/'reader';require(directory.resolve(strict=True)==directory and
        {f.name for f in directory.iterdir()}==CHILD,'CHILD_DIRECTORY_NOT_CLOSED')
    require(type(value['launch_contract']) is dict,'LAUNCH_CONTRACT_SHAPE')
    return value

def defined_exports(module,raw):
    nodes=ast.parse(raw).body;out={}
    for node in nodes:
        if isinstance(node,(ast.FunctionDef,ast.ClassDef)):
            obj=module.__dict__[node.name];out[node.name]=obj
            if isinstance(obj,types.FunctionType):
                if node.decorator_list:
                    require(len(node.decorator_list)==1 and isinstance(node.decorator_list[0],ast.Name) and
                        node.decorator_list[0].id=='contextmanager' and module.__dict__.get('contextmanager') is contextmanager,
                        'FIXED_DECORATOR_ONLY')
                    inner=getattr(obj,'__wrapped__',None)
                    require(type(inner) is types.FunctionType and inner.__code__.co_filename==module.__file__ and
                        inner.__module__==module.__name__ and obj.__code__ is contextmanager(lambda:None).__code__ and
                        obj.__closure__ is not None and len(obj.__closure__)==1 and obj.__closure__[0].cell_contents is inner,
                        'CONTEXTMANAGER_WRAPPED_SOURCE_IDENTITY')
                else:
                    require(obj.__code__.co_filename==module.__file__ and obj.__module__==module.__name__,'FUNCTION_SOURCE_IDENTITY')
            elif isinstance(obj,type):
                for v in vars(obj).values():
                    if isinstance(v,types.FunctionType) and v.__module__==module.__name__:
                        require(v.__code__.co_filename==module.__file__,'CLASS_SOURCE_IDENTITY')
    return out

def code_objects(module):
    result={}
    for name,obj in vars(module).items():
        if isinstance(obj,types.FunctionType) and obj.__module__==module.__name__:
            result[name]=(obj,obj.__code__)
            inner=getattr(obj,'__wrapped__',None)
            if isinstance(inner,types.FunctionType):result[name+'.__wrapped__']=(inner,inner.__code__)
        elif isinstance(obj,type) and obj.__module__==module.__name__:
            for key,value in vars(obj).items():
                if isinstance(value,types.FunctionType):result[name+'.'+key]=(value,value.__code__)
    return result

class BoundParent:
    def __init__(self,root,release_path,release_sha):
        self.root=Path(root);self.release_path=Path(release_path);self.release_sha=release_sha
        self.document=release(self.root,self.release_path,release_sha);self.modules={};self.originals={};self.exports={};self.codes={};self.imports={}
    def load(self):
        require(not self.modules,'ALREADY_LOADED')
        # All full bytes/path mappings checked BEFORE first module execution.
        raw={}
        for name in ORDER:
            row=self.document['parent_modules'][name];body=read(self.root/row['path'])
            require(sha(body)==row['sha256'],'PARENT_DISK_PIN_DRIFT:'+name);raw[name]=body
        require(not any(name[:-3] in sys.modules for name in ORDER),'FOREIGN_CACHED_PARENT_MODULE')
        try:
            for name in ORDER:
                role=name[:-3];path=self.root/PATHS[name];module=types.ModuleType(role);module.__file__=str(path)
                # Register only this pre-verified instance so fixed transitive
                # imports resolve to it, never a second sys.path copy.
                sys.modules[role]=module;self.modules[name]=module
                exec(compile(raw[name],str(path),'exec'),module.__dict__)
                self.originals[name]=raw[name];self.exports[name]=defined_exports(module,raw[name])
                self.codes[name]=code_objects(module)
            for name in ORDER:
                bound={}
                for node in ast.parse(self.originals[name]).body:
                    if isinstance(node,ast.Import):
                        for alias in node.names:
                            if alias.name+'.py' in self.modules:
                                key=alias.asname or alias.name
                                require(self.modules[name].__dict__.get(key) is self.modules[alias.name+'.py'],'TRANSITIVE_MODULE_IDENTITY')
                                bound[key]=self.modules[alias.name+'.py']
                    elif isinstance(node,ast.ImportFrom) and node.module+'.py' in self.modules:
                        for alias in node.names:
                            expected=getattr(self.modules[node.module+'.py'],alias.name)
                            key=alias.asname or alias.name
                            require(self.modules[name].__dict__.get(key) is expected,'TRANSITIVE_EXPORT_IDENTITY')
                            bound[key]=expected
                self.imports[name]=bound
            self.assert_intact();return self.modules['hub_github_delivery.py']
        except BaseException:
            self.close();raise
    def assert_intact(self):
        require(release(self.root,self.release_path,self.release_sha)==self.document,'RELEASE_CHANGED')
        require(set(self.modules)==set(ORDER),'PARENT_NOT_FULLY_LOADED')
        for name in ORDER:
            module=self.modules[name];role=name[:-3];path=self.root/PATHS[name]
            require(sys.modules.get(role) is module and module.__file__==str(path),'ACTUAL_PARENT_PATH_OR_INSTANCE_DRIFT:'+name)
            require(read(path)==self.originals[name],'PARENT_SOURCE_CHANGED:'+name)
            require(all(module.__dict__.get(k) is obj for k,obj in self.imports[name].items()),'TRANSITIVE_IMPORT_OBJECT_REPLACED:'+name)
            exports=defined_exports(module,self.originals[name])
            require(all(exports[k] is obj for k,obj in self.exports[name].items()),'PARENT_EXPORT_REPLACED:'+name)
            current=code_objects(module)
            require(set(current)==set(self.codes[name]) and all(current[k][0] is pair[0] and current[k][1] is pair[1]
                    for k,pair in self.codes[name].items()),'PARENT_CODE_OBJECT_REPLACED:'+name)
        return {'schema':'quant-fabric/state-parent-loaded-witness/1','release_sha256':self.release_sha,
            'modules':{name:{'path':self.modules[name].__file__,'sha256':sha(self.originals[name])} for name in ORDER},
            'qualification':'FIXED_ENGINEERING_SOURCE_IDENTITY_NOT_RUNTIME_ACCEPTANCE'}
    def close(self):
        for name,module in self.modules.items():
            if sys.modules.get(name[:-3]) is module:sys.modules.pop(name[:-3],None)
        self.modules.clear()
