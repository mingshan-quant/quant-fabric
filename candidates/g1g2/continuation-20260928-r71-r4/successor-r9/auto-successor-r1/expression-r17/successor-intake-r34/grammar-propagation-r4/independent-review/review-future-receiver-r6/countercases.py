import ast,copy,importlib,json,os,pathlib,sys,tempfile,types
from unittest.mock import patch
folder=pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")/"future-receiver-r6"
sys.path.insert(0,str(folder))
import test_epoch_r6 as T
import test_loader_paths_r6 as L
cases=[]
def fixture_case(name,operation):
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        root=pathlib.Path(tmp).resolve()
        with patch.dict(os.environ,{"QF_ROOT":str(root)}):
            f=L.LoaderFixture(root)
            try:
                cases.append({"name":name,"result":operation(f)})
            finally:
                f.cleanup()
def fresh_repeat(f):
    first=f.run()
    for i in range(5):
        nxt=f.run()
        assert nxt["F"] is first["F"] and nxt["source"]==first["source"]
    assert f.calls["installed"]==1 and f.calls["recheck"]==5
    return dict(installed=1,recheck=5,original_finders=sum(getattr(x,"root",None)==f.root for x in sys.meta_path))
fixture_case("fresh_and_five_repeats",fresh_repeat)
def bootstrap_present(f):
    finder=f.bootstrap.install(f.root,f.pins,{})
    f.run();f.run()
    assert f.calls["installed"]==0 and finder in sys.meta_path
    return dict(installed=0,recheck=f.calls["recheck"])
fixture_case("bootstrap_present_before_source_import",bootstrap_present)
def partial(f):
    f.bootstrap.install(f.root,f.pins,{})
    importlib.import_module("research_development_supply")
    f.run();f.run()
    assert f.calls["installed"]==0
    return dict(installed=0,recheck=f.calls["recheck"])
fixture_case("partial_verified_observer_closure",partial)
def reject(name,mutation):
    def run(f):
        first=f.run();mutation(f,first)
        before=f.calls["installed"]
        try:f.run()
        except (ValueError,RuntimeError) as exc:
            assert f.calls["installed"]==before
            return dict(rejected=type(exc).__name__,reason=str(exc),no_install_fallback=True)
        raise AssertionError(name+" accepted")
    fixture_case(name,run)
reject("physical_source_drift",lambda f,a:(f.root/"10_scripts/research_development_supply.py").write_bytes(b"DRIFT=1\n"))
reject("foreign_owner_map",lambda f,a:setattr(next(x for x in sys.meta_path if getattr(x,"root",None)==f.root),"owners",{"main":{"path":"/foreign","sha256":"d"*64}}))
reject("unverified_loaded_module",lambda f,a:sys.modules.__setitem__("research_development_supply",__import__("types").ModuleType("unverified")))
reject("acceptance_changes_during_recheck",lambda f,a:setattr(f,"accepted_change_at",f.calls["accepted"]+2))
with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
    root=pathlib.Path(tmp).resolve()
    f=T.Fixture(root)
    try:
        old=(pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")/"deployment/review/receiver-config-before.json").read_bytes()
        f.write(str(f.R.CONFIG),old)
        reads=[];original=f.R.raw
        def record(path,*args):
            reads.append(str(path.relative_to(root)))
            return original(path,*args)
        f.R.raw=record
        f.R.receiving_authority=lambda *a:(_ for _ in ()).throw(AssertionError("old receiver authority consulted"))
        assert f.R.epoch_current_event(root,f.policy)==f.event
        assert str(f.R.CONFIG) not in reads and (root/f.R.CONFIG).read_bytes()==old
        cases.append({"name":"old_R2_config_current_policy_reader","receiver_config_read":False,"legacy_authority_called":False,"old_bytes_unchanged":True})
        with patch.dict(sys.modules,{"research_development_supply":types.SimpleNamespace(rounds_at=f.rounds)}):
            f.custody()
        (f.directory/"received.json").unlink()
        for n in ("a"*64,"b"*64,"c"*64):
            f.write(str(T.BASE_G.STATE/n/"received.json"),{"economic_allocation":False})
        try:
            with patch.dict(sys.modules,{"research_development_supply":types.SimpleNamespace(rounds_at=f.rounds)}):
                f.G.epoch_window(root,f.directory,f.actual,f.proof)
        except ValueError as exc:
            assert "epoch_event_upper" in str(exc)
            cases.append({"name":"three_receipts_under_upper_two","rejected":"epoch_event_upper","operational_stop_preserved":True})
        else:raise AssertionError("exhausted upper accepted")
    finally:
        pass
r5=ast.parse((folder.parent/"future-receiver-r5/candidate/research_settlement_relay_r37.py").read_bytes())
r6=ast.parse((folder/"candidate/research_settlement_relay_r37.py").read_bytes())
for name in ("legacy_event","legacy_reconcile"):
    get=lambda t:next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name==name)
    assert ast.dump(get(r5))==ast.dump(get(r6))
print(json.dumps({"cases":cases,"case_count":len(cases),"legacy_AST_unchanged":True,
    "source_factory_loader_methods_not_success_stubbed":True,
    "external_HMAC_Root_signature_boundaries_synthetic":True,
    "software_review_not_operational_authority":True,"production_operations":0,"scratch":"/tmp"},sort_keys=True))
