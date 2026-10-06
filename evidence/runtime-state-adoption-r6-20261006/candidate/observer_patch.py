"""Pure byte construction at exact existing hook. No filesystem mutations.
One original observer entry/supervisor; no second service/scheduler/controller.
"""
import hashlib

BASE_SHA='6bdd6f5d22b6c1d0720de7165fe8470c74a8bea6aa31daffbc99cee0cb9d5c19'
LOADER_SHA='baeb9c95bae7ddc615d115bbc26e87dd2db0ed6075a540731b29680c866e4744'
TEMPLATE='''

def run_github_delivery_consumer(root, python, *, runner=None):
    import hashlib, types, time
    started=time.monotonic();outer_deadline=started+50;bound=None
    try:
        if str(python)!='/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11':
            raise ValueError('ACTUAL_PARENT_ENTRY_CONFLICT')
        pp=Path(python)
        if pp.resolve(strict=True)!=pp or pp.stat().st_size!=21609352 or hashlib.sha256(pp.read_bytes()).hexdigest()!='6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e':
            raise ValueError('ACTUAL_PARENT_BINARY_PIN')
        root=Path(root);prefix=root/'10_scripts/github_delivery_state_r5'
        loader=prefix/'trusted_parent.py'
        if loader.resolve(strict=True)!=loader:raise ValueError('FIXED_PARENT_LOADER_PATH')
        raw=loader.read_bytes()
        if len(raw)>65536 or hashlib.sha256(raw).hexdigest()!='__LOADER_SHA__':raise ValueError('FIXED_PARENT_LOADER_PIN')
        module=types.ModuleType('_original_observer_bound_state');module.__file__=str(loader)
        exec(compile(raw,str(loader),'exec'),module.__dict__)
        bound=module.BoundParent(root,prefix/'release.json','__RELEASE_SHA__')
        binding_path=root/'04_reports/github_delivery_receiver_install/receipt.json'
        binding=json.loads(module.read(binding_path));transaction=binding['transaction']
        if len(transaction)!=64 or any(c not in '0123456789abcdef' for c in transaction):raise ValueError('INSTALL_TRANSACTION_INVALID')
        journal=json.loads(module.read(binding_path.parent/('transaction-'+transaction+'.json')))
        if journal.get('status')!='COMMITTED' or journal.get('schema')!='quant-fabric/github-receiver-install-transaction/4':
            raise ValueError('INSTALL_RECOVERY_REQUIRED')
        observer=root/'10_scripts/hub_cognitive_observer.py'
        if Path(__file__).resolve(strict=True)!=observer or hashlib.sha256(module.read(observer)).hexdigest()!=binding['observer_sha256']:
            raise ValueError('ACTUAL_OBSERVER_SOURCE_CONFLICT')
        config=root/'09_configs/github-delivery/receiver.json'
        script=root/'10_scripts/hub_github_delivery.py'
        if hashlib.sha256(module.read(config)).hexdigest()!=binding['config_sha256'] or hashlib.sha256(module.read(script)).hexdigest()!=binding['receiver_sha256']:
            raise ValueError('INSTALL_BINDING_CONFLICT')
        parent=prefix/'parent_launch.py';parent_raw=module.read(parent)
        if hashlib.sha256(parent_raw).hexdigest()!='__PARENT_LAUNCH_SHA__':raise ValueError('FIXED_PARENT_LAUNCH_PIN')
        receiver=bound.load();bound.assert_intact()
        bootstrap=("import hashlib,sys;from pathlib import Path;p=Path("+repr(str(parent))+");"
            "assert p.resolve(strict=True)==p;raw=p.read_bytes();assert len(raw)<=65536;"
            "assert hashlib.sha256(raw).hexdigest()=='__PARENT_LAUNCH_SHA__';"
            "g={'__name__':'__main__','__file__':str(p)};exec(compile(raw,str(p),'exec'),g)")
        command=[str(python),'-B','-I','-S','-c',bootstrap,str(root),'__RELEASE_SHA__',str(outer_deadline)]
        env={**os.environ,'QF_DELIVERY_TRIGGER':'hub_cognitive_observer','QF_RECEIVER_SUPERVISED_GROUP':'1',
             'QF_RECEIVER_SUPERVISOR_PID':str(os.getpid())}
        remaining=outer_deadline-time.monotonic()-2
        if remaining<=0:raise ValueError('ORIGINAL_SUPERVISOR_BUDGET_EXHAUSTED')
        if runner is None:
            code,raw=receiver.bounded_process(command,env,remaining,65536)
            result=subprocess.CompletedProcess(command,code,raw.decode())
        else:
            result=runner(command,capture_output=True,text=True,timeout=remaining,env=env)
        bound.assert_intact()
        if len(result.stdout)>65536:raise ValueError('OUTPUT_LIMIT')
        payload=json.loads(result.stdout)
        if (not isinstance(payload,dict) or payload.get('status') not in ('COMPLETED','FAILED_CLOSED','POLL_INTERVAL_NOT_DUE') or
            payload.get('production_execution') is not False or payload.get('economic_evidence_created') is not False or
            payload.get('independent_acceptance',False) is not False):raise ValueError('CHILD_RECEIPT_SCOPE_INVALID')
        if result.returncode!=0 and payload.get('status')!='FAILED_CLOSED':raise ValueError('CHILD_FAILED_WITHOUT_RECEIPT')
    except Exception as exc:
        payload={'status':'CONSUMER_FAILURE','error_class':type(exc).__name__}
    finally:
        if bound is not None:bound.close()
    print('GITHUB_DELIVERY_CONSUMER '+json.dumps(payload,sort_keys=True))
    return payload
'''

def patch(original,old_function,release_sha,parent_launch_sha):
    if len(original)!=39226 or hashlib.sha256(original).hexdigest()!=BASE_SHA:raise ValueError('EXACT_CURRENT_OBSERVER_REQUIRED')
    for pin in (release_sha,parent_launch_sha):
        if type(pin) is not str or len(pin)!=64 or any(c not in '0123456789abcdef' for c in pin):raise ValueError('FIXED_PIN')
    text=original.decode()
    if text.count(old_function)!=1:raise ValueError('EXACT_ORIGINAL_HOOK_REQUIRED')
    function=TEMPLATE.replace('__LOADER_SHA__',LOADER_SHA).replace('__RELEASE_SHA__',release_sha).replace('__PARENT_LAUNCH_SHA__',parent_launch_sha)
    text=text.replace(old_function,function,1);compile(text,'hub_cognitive_observer.py','exec');return text.encode()
