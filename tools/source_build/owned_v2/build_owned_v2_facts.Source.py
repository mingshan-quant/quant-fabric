"""Build-only facts. Must run with actual CPython3.11.15; never a runtime tool."""
import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import resource


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--fingerprint-source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--dependency-map',type=Path)
    args=parser.parse_args()
    if sys.implementation.name!='cpython' or sys.version_info[:3]!=(3,11,15):
        raise SystemExit('ACTUAL_CPYTHON31115_REQUIRED_NO_FACTS_WRITTEN')
    resource.setrlimit(resource.RLIMIT_CPU,(30,30))
    if args.output.exists():raise SystemExit('CREATE_ONLY_OUTPUT')
    # This local build child is independent of the Worker Job and Hub memory.
    # A platform refusing this finite address-space cap produces no facts.
    cap=512*1024**2
    region=resource.RLIMIT_DATA if sys.platform=='darwin'else resource.RLIMIT_AS
    old_soft,old_hard=resource.getrlimit(region)
    finite=min([cap]+[value for value in(old_soft,old_hard)
        if value!=resource.RLIM_INFINITY and value>=0])
    resource.setrlimit(region,(finite,finite))
    spec=importlib.util.spec_from_file_location('owned_v2_build_fp',args.fingerprint_source)
    fp=importlib.util.module_from_spec(spec);spec.loader.exec_module(fp)
    def normal(code,name):
        return code.replace(co_filename='<qf-owned-v2:'+name+'>',co_consts=tuple(
            normal(v,name)if type(v)is types.CodeType else v for v in code.co_consts))
    rows={}
    sources={'.'.join(path.relative_to(args.source_root).with_suffix('').parts):
        {'path':str(path),'functions':None} for path in sorted(args.source_root.rglob('*.py'))
        if '.R' not in path.name and 'strategy_build_only' not in path.parts}
    if args.dependency_map is not None:
        dependencies=json.loads(args.dependency_map.read_text())
        if type(dependencies)is not dict:raise ValueError('FIXED_BUILD_DEPENDENCY_MAP')
        for name,row in dependencies.items():
            if name in sources and Path(row['path']).absolute()!=Path(sources[name]['path']).absolute():
                raise ValueError('DIFFERENT_BUILD_MODULE_SOURCE')
            if set(row)!={'path','functions'}:raise ValueError('BUILD_DEPENDENCY_FIELDS')
            sources[name]=row
    for name,selection in sorted(sources.items()):
        path=Path(selection['path'])
        # This small verifier is the explicitly release-manifest-qualified
        # anchor. Including its later FACTS_REF literal in its own facts would
        # create a hash cycle; it must be independently pinned in the release.
        if name=='qf_r19_owned_cli_v2.qualified':continue
        raw=path.read_bytes();tree=ast.parse(raw)
        code=compile(raw,str(path),'exec',dont_inherit=True)
        literals={}
        for statement in tree.body:
            if isinstance(statement,ast.Assign):
                try:value=ast.literal_eval(statement.value)
                except (ValueError,TypeError):continue
                for target in statement.targets:
                    if isinstance(target,ast.Name):literals[target.id]=value
        def literal(node):
            if isinstance(node,ast.Name)and node.id in literals:return literals[node.id]
            if isinstance(node,ast.BinOp)and type(node.op)in(ast.Add,ast.Sub,ast.Mult):
                left,right=literal(node.left),literal(node.right)
                if type(left)is not int or type(right)is not int or max(left.bit_length(),right.bit_length())>32:
                    raise ValueError('FINITE_BUILD_LITERAL_ARITHMETIC')
                value=left+right if type(node.op)is ast.Add else left-right if type(node.op)is ast.Sub else left*right
                if value.bit_length()>63:raise ValueError('FINITE_BUILD_LITERAL_RESULT')
                return value
            return ast.literal_eval(node)
        def member(parent,key):
            found=[v for v in parent.co_consts if type(v)is types.CodeType and v.co_name==key]
            if len(found)!=1:raise ValueError('BUILD_MEMBER_AMBIGUOUS:'+key)
            return found[0]
        functions={}
        for node in tree.body:
            entries=[(node.name,node,member(code,node.name))]if isinstance(node,ast.FunctionDef)else[]
            if isinstance(node,ast.ClassDef):
                klass=member(code,node.name)
                entries=[(node.name+'.'+f.name,f,member(klass,f.name))for f in node.body if isinstance(f,ast.FunctionDef)]
            for key,node,body in entries:
                if selection['functions'] is not None and key not in selection['functions']:continue
                if node.decorator_list:raise ValueError('BUILD_FIXED_UNDECORATED_ONLY:'+key)
                defaults=tuple(literal(v)for v in node.args.defaults)or None
                kw={a.arg:literal(v)for a,v in zip(node.args.kwonlyargs,node.args.kw_defaults)if v is not None}or None
                functions[key]={'code_sha256':fp.code_fingerprint(normal(body,name)),
                    'defaults_repr':repr(defaults),'kwdefaults_repr':repr(kw)}
        if selection['functions']is not None and set(functions)!=set(selection['functions']):
            raise ValueError('BUILD_SELECTED_FUNCTION_MISSING:'+name)
        rows[name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'functions':functions}
    peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_bytes=peak if sys.platform=='darwin' else peak*1024
    if not 0<peak_bytes<=cap:raise ValueError('FINITE_BUILD_PEAK_RSS_UNKNOWN_OR_EXCEEDED')
    value={'schema':'r19_owned_leaf_build_facts_v1','compiler':fp.compiler_identity(),'modules':rows,
        'build_resource':{'allocation_limit_bytes':finite,
            'allocation_limit_kind':'RLIMIT_DATA'if sys.platform=='darwin'else'RLIMIT_AS',
            'whole_commit_hard_cap_proven':False,'peak_commit_bytes':None,'peak_rss_bytes':peak_bytes,
            'measurement':'getrusage(RUSAGE_SELF).ru_maxrss','worker_ram_grant':False}}
    with args.output.open('x')as f:json.dump(value,f,sort_keys=True,separators=(',',':'));f.write('\n')
    raw=args.output.read_bytes();print(json.dumps({'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}))


if __name__=='__main__':main()
