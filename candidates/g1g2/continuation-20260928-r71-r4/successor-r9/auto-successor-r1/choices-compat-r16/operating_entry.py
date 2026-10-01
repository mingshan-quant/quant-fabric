"""Checked resource adapter for the retained receiver; never an allocator."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'choices-compat-r16'
RUNNER_PIN='6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'
IDENTITY_PIN='f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
GUARD_PIN='b0d68e61cc504158039bdfa64774ffbabc026f3e86bfcb75cea0f502f07fbf50'


def checked(path,pin):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>1048576:
        raise ValueError('operating_entry:physical_source')
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('operating_entry:source_pin')
    return raw


def module(path,pin,name):
    spec=importlib.util.spec_from_loader(name,loader=None)
    value=importlib.util.module_from_spec(spec);value.__file__=str(path)
    exec(compile(checked(path,pin),str(path),'exec'),value.__dict__)
    return value


def retained():
    sys.path.insert(0,str(ROOT/'10_scripts'))
    identity=module(BASE/'finite-migration-r13/receiver-compat/receiver_identity21.py',
        IDENTITY_PIN,'accepted_receiver_identity21')
    identity.installed(ROOT,ROOT/identity.RELEASE,identity.RELEASE_SHA)
    path=ROOT/'10_scripts/research_settlement_runner_r1.py'
    raw=checked(path,RUNNER_PIN)
    tree=ast.parse(raw,str(path));main=tree.body[-1]
    if not isinstance(main,ast.If) or ast.unparse(main.test)!="__name__ == '__main__'":
        raise ValueError('operating_entry:original_cli_shape')
    namespace={'__name__':'retained_immutable_receiver','__file__':str(path)}
    exec(compile(ast.Module(body=tree.body[:-1],type_ignores=[]),str(path),'exec'),namespace)
    return namespace,main


def bound():
    runner,cli=retained()
    runner['C']=module(HERE/'choices_contract22.py',
        '9dd7ed48148d1e96ac87475e114249f8d33b6b7630939618e4be0b6a4637d379',
        'accepted_source21_choices_contract22')
    guard=module(HERE/'operating_resource.py',GUARD_PIN,'bounded_operating_resource_r14')
    pending=[]
    def reservation(root,directory,intent,value):
        config=json.loads(runner['R'].raw(directory/'config.json'))
        result=guard.reserve(root,directory,intent,value,config['operating_resource_revision'])
        pending[:]=[intent,value]
        return result
    old_window=runner['check_native_window']
    def window(directory):
        old_window(directory)
        config=json.loads(runner['R'].raw(directory/'config.json'))
        guard.validate(ROOT,config['operating_resource_revision'])
        if pending:
            guard.submission_window(ROOT,directory,pending[0],pending[1],config['operating_resource_revision'])
    runner['reserve_native']=reservation;runner['check_native_window']=window
    # Execute the unchanged original CLI after replacing only its explicit
    # reservation/window hooks; all intake, signature and F.register gates stay.
    return runner,cli


def execute():
    runner,cli=bound()
    exec(compile(ast.Module(body=cli.body,type_ignores=[]),str(ROOT/'10_scripts/research_settlement_runner_r1.py'),'exec'),runner)


if __name__=='__main__':execute()
