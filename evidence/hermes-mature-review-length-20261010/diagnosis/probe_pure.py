"""Pure wire translation and existing guard counterexamples; no SDK import/send."""
import ast
import hashlib
import json
import math
from pathlib import Path

HERE=Path(__file__).resolve().parent


def selected_functions(path,names,namespace):
    tree=ast.parse(path.read_bytes())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert len(nodes)==len(names)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),namespace)


def main():
    effort=HERE/'agent__reasoning_effort.py'
    assert hashlib.sha256(effort.read_bytes()).hexdigest()=='742bf0702d77d2a3db7853a1f0d23e8bdf9cb30b78c10135e8b9018517b4bb2d'
    # Only stdlib imports, constants and pure vocabulary functions in this file.
    env={'__name__':'offline_reasoning_vocabulary'}
    exec(compile(effort.read_bytes(),str(effort),'exec'),env)
    def check(ok,why):
        if not ok:raise ValueError(why)
    guard={'check':check,'strict':json.loads,'math':math}
    selected_functions(HERE.parent/'cloud-cost-review-r6/runtime/shared_peak_send.py',{'wire'},guard)
    records=[]
    configurations=[{'effort':'high'},{'effort':'low'},{'effort':'medium'},
                    {'effort':'none'},{'enabled':False,'effort':'none'}]
    for config in configurations:
        extra,top=env['thinking_toggle_extras'](config,env['DEEPSEEK_V4_EFFORTS'],
            env['DEEPSEEK_V4_OVERRIDES'],always_emit_toggle=True)
        body={'model':'deepseek-flash','messages':[{'role':'system','content':'fixture'},
                {'role':'user','content':'fixture'}],'max_tokens':16384,'stream':False,
              **extra,**top}
        try:
            guard['wire'](json.dumps(body).encode(),'fixture',16384,1048576)
            accepted=True;reason=None
        except ValueError as error:
            accepted=False;reason=str(error)
        records.append({'configuration':config,'thinking':extra,'top_level':top,
                        'current_guard_accepts':accepted,'guard_code':reason})
    assert records[0]['current_guard_accepts'] is True
    assert records[1]['top_level']=={'reasoning_effort':'low'}
    assert records[1]['guard_code']=='reasoning_profile'
    assert records[2]['top_level']=={'reasoning_effort':'medium'}
    assert records[3]['thinking']=={'thinking':{'type':'enabled'}}
    assert records[4]['thinking']=={'thinking':{'type':'disabled'}} and records[4]['top_level']=={}
    assert records[4]['guard_code']=='reasoning_profile'
    out={'status':'PASS','checks':7,'cases':records,'no_sdk_construct':True,
         'no_provider':True,'no_runtime_acceptance':True,
         'upstream_profile_not_fresh_installed_readback':True}
    with (HERE/'PURE_COUNTEREXAMPLES.json').open('x') as stream:
        json.dump(out,stream,indent=2);stream.write('\n')
    print(json.dumps(out))


if __name__=='__main__':main()
