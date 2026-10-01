import ast,hashlib,importlib,importlib.util,json,pathlib,sys,tempfile,types
g=pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
bootstrap_path=g.parent.parent/"source/10_scripts/research_consumer_bootstrap.py"
body=bootstrap_path.read_bytes()
assert hashlib.sha256(body).hexdigest()=="38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b"
spec=importlib.util.spec_from_file_location("bounded_original_bootstrap",bootstrap_path)
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
name="independent_epoch_loader_fixture"
with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
    root=pathlib.Path(tmp).resolve()
    scripts=root/"10_scripts";scripts.mkdir()
    source=b"VALUE = 1\n"
    p=scripts/(name+".py");p.write_bytes(source)
    pins={p.name:hashlib.sha256(source).hexdigest()}
    finder=bootstrap.install(root,pins)
    try:
        loaded=importlib.import_module(name)
        assert loaded.VALUE==1
        try:
            bootstrap.install(root,pins)
        except RuntimeError as exc:
            second_error=str(exc)
        else:
            raise AssertionError("second original bootstrap install unexpectedly accepted")
    finally:
        sys.meta_path.remove(finder);sys.modules.pop(name,None)
relay_path=g/"future-receiver-r5/candidate/research_settlement_relay_r37.py"
tree=ast.parse(relay_path.read_bytes())
fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="legacy_event")
config=(g/"deployment/review/receiver-config-before.json").read_bytes()
assert "receiving_continuation" in json.loads(config)
calls=[]
def old_authority(root,config):
    calls.append("old_continuation_authority")
    raise ValueError("old_R2_authority_unavailable_test_boundary")
def read(path):
    calls.append("read:"+str(path))
    return config
ns={"CONFIG":pathlib.Path("09_configs/research_settlement_receiver.json"),
    "physical":lambda root,rel:root/rel,"raw":read,"decode":json.loads,
    "receiving_authority":old_authority}
exec(compile(ast.Module(body=[fn],type_ignores=[]),str(relay_path),"exec"),ns)
with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
    root=pathlib.Path(tmp).resolve()
    p=root/ns["CONFIG"];p.parent.mkdir();p.write_bytes(config)
    try:
        ns["legacy_event"](root)
    except ValueError as exc:
        old_error=str(exc)
    else:
        raise AssertionError("legacy branch did not run")
    assert calls[1]=="old_continuation_authority"
    assert not any("research_programs_v1.json" in x for x in calls)
print(json.dumps({"original_bootstrap_sha256":hashlib.sha256(body).hexdigest(),
    "second_install_rejected":second_error,
    "exact_legacy_event_AST_old_config_branch":calls,
    "current_policy_registry_never_read":True,
    "old_authority_error_is_effect_boundary_not_live_attestation":old_error,
    "production_operations":0,"scratch":"/tmp"},sort_keys=True))
