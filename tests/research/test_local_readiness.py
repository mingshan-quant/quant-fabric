"""B1 readiness/cache-only fixtures; no runner wiring, FT or listener."""
import importlib.metadata
import importlib.util
import io
import ast
import socket
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import types
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE),str(HERE/"tests"),str(HERE/"core/producer"),str(HERE/"producer")]
import test_r53_local_n1 as A
from producer import runtime_context_v1 as R
import public_market_proxy_v1 as P
import supply_core as S



class LocalReadiness(unittest.TestCase):
    setUp = A.LocalN1.setUp
    snapshot = A.LocalN1.snapshot

    def runtime(self):
        shutil.copyfile(HERE/"producer/public_market_proxy_v1.py",self.root/"producer/public_market_proxy_v1.py")
        names=set(R.EXECUTION_MODULES)|{"producer/__init__.py","runner/research_item.py"}
        # The node runtime keeps the flat producer/ and tools/ names; in this
        # repository those modules live under producer/, core/producer/ or tools/.
        for name in sorted(names):
            if not (self.root/name).exists():
                original=HERE/name if (HERE/name).is_file() else HERE/"core"/name
                (self.root/name).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(original,self.root/name)
        # configured_engine() imports the engine table; it is not a manifest member.
        shutil.copyfile(HERE/"producer/node_runtime_v1.py",self.root/"producer/node_runtime_v1.py")
        manifest={"source_commit":"1"*40,"source_tag":"r53-mini-inert-b1","fixture":"NOT_ADOPTION",
            "files":{n:{"bytes":(self.root/n).stat().st_size,"sha256":S.file_hash(self.root/n),"mode":"100644"} for n in names}}
        S.atomic(self.root/"NODE_SOURCE_MANIFEST.json",manifest)
        os.environ.update(QF_NATIVE_SOURCE_COMMIT=manifest["source_commit"],QF_NATIVE_SOURCE_TAG=manifest["source_tag"],
            QF_NODE_SOURCE_MANIFEST_SHA256=S.file_hash(self.root/"NODE_SOURCE_MANIFEST.json"),QF_NATIVE_ENGINE_IMAGE=R.ENGINE_IMAGE)
        self.cache=self.root/"public-cache";metadata=S.canonical({"symbols":[{"symbol":"BTCUSDT"}]})
        self.metadata=S.digest(metadata)
        S.exclusive(self.cache/"exchangeInfo.json",metadata)
        S.exclusive(self.root/"public-data/public_metadata/exchangeInfo.json",metadata)
        S.atomic(self.root/"freeze/public_egress.json",{"endpoint":P.ENDPOINT,"plan_id":"a"*64,
            "metadata_sha256":self.metadata,"proxy_source_sha256":"b"*64})
        S.atomic(self.cache/"ledger.json",{"schema_version":1,"plan_id":"a"*64,"max_new_bytes":2_000_000_000,
            "charged_new_bytes":1196029,"observed_new_bytes":1196029,"attempts":4,"success":4,"cache_hits":381,
            "cache":{"bytes":len(metadata),"sha256":self.metadata}})
        os.environ.update(QF_THIN_ROOT=str(self.root),QF_PUBLIC_METADATA_SHA256=self.metadata,QF_THIN_DATA_DIR=str(self.root/"public-data"),
            QF_PUBLIC_CACHE_DIR=str(self.cache),QF_PUBLIC_CACHE_LEDGER_SHA256=S.file_hash(self.cache/"ledger.json"),
            QF_PUBLIC_FREEZE_SHA256=S.file_hash(self.root/"freeze/public_egress.json"),QF_THIN_PYTHON=str(Path(sys.executable).resolve()))


    def frozen_cache(self):
        return P.FrozenPublicCache(self.cache,self.root/"freeze/public_egress.json",
            ledger_sha256=os.environ["QF_PUBLIC_CACHE_LEDGER_SHA256"],freeze_sha256=os.environ["QF_PUBLIC_FREEZE_SHA256"])


    def job(self):
        self.runtime();R.preregister_local(self.root,self.version);state=S.state_locked(self.root);plan=R.local_plan(self.root,state)
        job={"item":"96","param_id":"D24"+plan["plan_id"][:16],"stage":"LOCAL_DEV_L1",
            "timerange":plan["identity"]["timerange"],"status":"STARTING","local_plan_id":plan["plan_id"],
            "continuing_plan_id":plan["plan_id"],"research_purpose":"DEVELOPMENT_ONLY","first_discovery_countable":False,
            "historical_dedup":"UNKNOWN","input_version":self.version,"data_sha256":plan["identity"]["data_sha256"],
            "config_sha256":plan["binding"]["config_sha256"],"evaluation_sha256":plan["binding"]["evaluation_sha256"],
            "strategy_sha256":plan["strategy_sha256"],"attempt_id":"c"*64}
        job["candidate_hash"]=S.digest({"local_plan_id":plan["plan_id"],"input_binding":plan["binding"],
            "strategy_sha256":plan["strategy_sha256"],"timerange":job["timerange"],"stage":job["stage"]})
        S.exclusive(self.root/("strategies/qfthin_"+job["param_id"].lower()+".py"),plan["strategy_source"].encode())
        state["supply"]["jobs"].append(job);S.save_state(self.root,state)
        os.environ["QF_JOB_ATTEMPT"]=job["attempt_id"]
        return job,plan


    def test_cache_readonly_exact_original_and_download_counters_unchanged(self):
        self.runtime();before=self.snapshot();cache=self.frozen_cache()
        self.assertEqual(cache.fetch(P.URL),(self.cache/"exchangeInfo.json").read_bytes())
        self.assertEqual(self.snapshot(),before)
        with self.assertRaises(ValueError):cache.fetch("https://fapi.binance.com/fapi/v1/klines")


    def test_cache_changed_ledger_or_reset_never_adopted(self):
        self.runtime();ledger=S.load(self.cache/"ledger.json");ledger["charged_new_bytes"]=0;S.atomic(self.cache/"ledger.json",ledger)
        with self.assertRaisesRegex(ValueError,"CACHE_ORIGINAL_LEDGER_PIN"):self.frozen_cache()


    def test_cache_missing_changed_symlink_or_oversize_never_fetches(self):
        self.runtime();path=self.cache/"exchangeInfo.json";raw=path.read_bytes()
        for content in (b"{}",b"x"*(P.MAX_RESPONSE+1)):
            path.write_bytes(content)
            with self.assertRaises(ValueError):self.frozen_cache()
        path.unlink();path.symlink_to(self.root/"public-data/public_metadata/exchangeInfo.json")
        with self.assertRaisesRegex(ValueError,"CACHE_PATH"):self.frozen_cache()
        path.unlink()
        with self.assertRaises(FileNotFoundError):self.frozen_cache()
        self.assertFalse(hasattr(P,"urllib_request"));self.assertEqual(raw,S.canonical({"symbols":[{"symbol":"BTCUSDT"}]}))


    def test_cache_http_boundary_without_listener(self):
        self.runtime();cache=self.frozen_cache()
        for path,headers,expected in [("/"+P.URL,{},200),("/"+P.URL+"?symbol=BTCUSDT",{},403),
                ("/"+P.URL,{"Authorization":"INERT"},403),("/"+P.URL,{"Transfer-Encoding":"chunked"},403),
                ("/https://example.com/fapi/v1/exchangeInfo",{},403),("/"+P.URL,{"Content-Length":"1"},403)]:
            h=P.Handler.__new__(P.Handler);h.path=path;h.headers=headers;h.server=types.SimpleNamespace(cache=cache)
            status=[];h.send_response=status.append;h.send_header=lambda *a:None;h.end_headers=lambda:None;h.wfile=io.BytesIO()
            h.do_GET();self.assertEqual(status,[expected]);self.assertEqual(h.wfile.getvalue(),cache.raw if expected==200 else b"")
        with self.assertRaises(ValueError):P.target("/https%253A%252F%252Ffapi.binance.com")


    def test_loaded_module_bytes_path_function_and_tag_are_actually_checked(self):
        self.runtime()
        body='''import importlib.util,json,pathlib,sys
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer')]
print('CHILD_OPTIMIZE='+str(sys.flags.optimize))
from producer import runtime_context_v1 as R
s=importlib.util.spec_from_file_location('frozen_runner',r/'runner/research_item.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
proof=R.loaded_execution(r,m);print(json.dumps(proof,sort_keys=True))
exec(compile('def replacement(): return 0',str(r/'producer/supply_core.py'),'exec'),n:={})
R.S.now.__code__=n['replacement'].__code__
try:R.loaded_execution(r,m)
except ValueError as e:
 if str(e)!='local_loaded_function_changed':raise
 print('STALE_LOADED_FUNCTION_REJECTED')
else:raise AssertionError('stale loaded function accepted')
'''
        completed=subprocess.run([sys.executable,"-I","-B",*["-O"]*sys.flags.optimize,"-c",body,str(self.root)],capture_output=True,timeout=20)
        (self.root/"loaded.stdout").write_bytes(completed.stdout);(self.root/"loaded.stderr").write_bytes(completed.stderr)
        self.assertEqual(completed.returncode,0,completed.stderr.decode());self.assertIn(b"STALE_LOADED_FUNCTION_REJECTED",completed.stdout)
        self.assertIn(("CHILD_OPTIMIZE="+str(sys.flags.optimize)+"\n").encode(),completed.stdout)
        os.environ["QF_NATIVE_SOURCE_TAG"]="r53-mini-wrong"
        with self.assertRaisesRegex(ValueError,"local_fixed_host_source_or_engine_pin"):R.loaded_execution(self.root,None)


    def test_actual_loaded_source_accepts_contract_limit_and_rejects_one_more(self):
        self.runtime()
        path=self.root/'producer/runtime_context_v1.py';original=path.read_bytes()
        for size in (262144,262145):
            with self.subTest(source_bytes=size):
                path.write_bytes(original+b'\n#'+b' '*(size-len(original)-2))
                manifest=S.load(self.root/'NODE_SOURCE_MANIFEST.json')
                manifest['files']['producer/runtime_context_v1.py'].update(bytes=size,sha256=S.file_hash(path))
                S.atomic(self.root/'NODE_SOURCE_MANIFEST.json',manifest)
                os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json')
                body=('R.loaded_execution(r,m)' if size==262144 else
                      "refused(lambda:R.loaded_execution(r,m),'local_source_read_bound')")
                self.probe('source-bound-'+str(size),body)

    def test_real_engine_metadata_is_platform_specific_not_a_mock_ft_run(self):
        if platform.system()=="Linux" and platform.machine()=="aarch64":
            facts=R.engine_metadata();self.assertEqual(facts["python"],"3.14.10");print("ACTUAL_METADATA_ONLY_NOT_RESEARCH",json.dumps(facts,sort_keys=True))
        else:
            with self.assertRaises((ValueError,importlib.metadata.PackageNotFoundError)):R.engine_metadata()


    def test_unsupported_cpu_frequency_is_unknown_not_a_crash(self):
        import throughput as T
        import psutil
        for error in (RuntimeError("Darwin unsupported"),SystemError("invalid CPU frequency data")):
            # Without a cgroup a hybrid (v1) runner stops at cpu.max before the frequency read.
            with self.subTest(error=type(error).__name__),patch.object(T,"_cgroup",return_value=None),patch.object(psutil,"cpu_percent",return_value=0),patch.object(psutil,"cpu_freq",side_effect=error):
                decision=R.execution_guard(self.root)
            self.assertEqual(decision["frequency_mhz"],"UNKNOWN");self.assertEqual(decision["safe_concurrency"],1)

    def test_execution_admission_is_readonly_and_keeps_source_scope(self):
        import throughput as T
        import psutil
        before=self.snapshot()
        with patch.object(T,"_cgroup",return_value=None),patch.object(psutil,"cpu_percent",return_value=0):
            decision=R.execution_guard(self.root)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(decision['resource_sources']['container']['state'],'NOT_APPLICABLE')
        self.assertEqual(decision['resource_sources']['macos_host'],'OBSERVED'if sys.platform=='darwin'else'UNKNOWN')
        self.assertEqual(decision['safe_concurrency'],1)
        self.assertGreater(decision['sample_ended_epoch'],0)

    def test_resource_refusal_keeps_current_frame_without_state_write(self):
        job,plan=self.job();before=self.snapshot()
        frame={'ok':False,'reason':'RAM_HEADROOM_BELOW_25PCT','sample_ended_epoch':123,'cpu_capacity':2}
        with patch.object(R,'loaded_execution',return_value={}),patch.object(R,'engine_metadata',return_value={}),\
             patch.object(R,'execution_guard',return_value=frame):
            with self.assertRaises(BlockingIOError) as caught:R.runner_context(self.root,job,None)
        self.assertIs(caught.exception.guard,frame)
        self.assertEqual(self.snapshot(),before)


    def test_B1_still_has_no_emission_or_scheduler(self):
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_execution_interface_not_reviewed_no_emission"):R.local_replenish(self.root)
        self.assertEqual(self.snapshot(),before);self.assertFalse(hasattr(R,"run"));self.assertEqual(len(S.jobs(self.root)),95)


    def test_reservation_fields_attempt_and_old_branches_fail_before_writes(self):
        job,plan=self.job();before=self.snapshot()
        with patch.object(R,"loaded_execution",return_value={"fixture":"UNIT_GUARD_ONLY"}),patch.object(R,"engine_metadata",return_value={}):
            for key,value in (("input_version","0"*64),("attempt_id","f"*64),("strategy_sha256","e"*64),
                    ("research_purpose","FORMAL"),("first_discovery_countable",True),("candidate_hash","d"*64)):
                with self.subTest(key=key),self.assertRaisesRegex(ValueError,"local_(runner_reservation|persistent_reservation)_changed"):
                    R.runner_context(self.root,dict(job,**{key:value}),None)
            for key in ("cost_context","historical_version","pair_context_id"):
                with self.subTest(key=key),self.assertRaisesRegex(ValueError,"local_runner_explicit_unsigned_job"):
                    R.runner_context(self.root,dict(job,**{key:"INERT"}),None)
        self.assertEqual(self.snapshot(),before)


    def test_legacy_pending_intent_is_readonly_reconciliation_not_completion(self):
        job,plan=self.job();state=S.state_locked(self.root);state["supply"]["pending_batch"]={"fixture":"UNKNOWN_DO_NOT_FINISH"};S.save_state(self.root,state)
        before=self.snapshot()
        with patch.object(R,"loaded_execution",return_value={}),patch.object(R,"engine_metadata",return_value={}):
            with self.assertRaisesRegex(ValueError,"local_legacy_pending_intent_requires_reconciliation"):
                R.runner_context(self.root,job,None)
        self.assertEqual(self.snapshot(),before)

    def test_readiness_reads_only_three_public_files_without_network_or_write(self):
        self.runtime();before=self.snapshot();opened=[];real_open=os.open
        def capture(path,*args,**kwargs):
            opened.append(Path(path));return real_open(path,*args,**kwargs)
        with patch.object(P.os,"open",side_effect=capture),patch.object(socket,"create_connection",side_effect=AssertionError("OUTBOUND_FORBIDDEN")):
            cache=self.frozen_cache();self.assertEqual(cache.fetch(P.URL),cache.raw)
        self.assertEqual(set(opened),{self.root/"freeze/public_egress.json",self.cache/"ledger.json",self.cache/"exchangeInfo.json"})
        self.assertEqual(self.snapshot(),before)
        imports=[n for n in ast.walk(ast.parse(Path(P.__file__).read_bytes())) if isinstance(n,(ast.Import,ast.ImportFrom))]
        names={n.module for n in imports if isinstance(n,ast.ImportFrom)}|{a.name for n in imports if isinstance(n,ast.Import) for a in n.names}
        self.assertFalse({"urllib.request","requests","subprocess","ssl","socket"}&names)

    def test_frozen_job_fields_are_stable_readonly_and_do_not_allocate(self):
        job,plan=self.job();before=self.snapshot();bound,fields=R.local_job_fields(self.root)
        self.assertEqual(bound,plan);self.assertTrue(all(job[k]==v for k,v in fields.items()))
        self.assertNotIn("item",fields);self.assertNotIn("attempt_id",fields);self.assertNotIn("status",fields)
        with patch.dict(os.environ,{"QF_NATIVE_SOURCE_COMMIT":"e"*40}):self.assertEqual(R.local_job_fields(self.root),(plan,fields))
        self.assertEqual(self.snapshot(),before);self.assertEqual(len(S.jobs(self.root)),96)

    def test_readiness_reservation_preflight_is_not_execution_or_a_cache_miss_fetch(self):
        job,plan=self.job();before=self.snapshot()
        with patch.object(R,"loaded_execution",return_value={"fixture":"UNIT_CONTRACT_NOT_HOST"}),patch.object(R,"engine_metadata",return_value={"fixture":"NO_FT"}),patch.object(R,"execution_guard",return_value={"ok":True}):
            result=R.runner_context(self.root,job,None);self.assertEqual(result["plan"],plan)
            with self.assertRaisesRegex(ValueError,"local_persistent_reservation_changed"):
                R.runner_context(self.root,dict(job,status="RESERVED"),None)
            with self.assertRaisesRegex(ValueError,"local_persistent_reservation_changed"):
                R.runner_context(self.root,dict(job,status="RESERVED"),None,reservation_only=True)
            (self.cache/"exchangeInfo.json").unlink()
            with self.assertRaises(FileNotFoundError):R.runner_context(self.root,job,None)
        self.assertEqual({k:v for k,v in self.snapshot().items() if k!='public-cache/exchangeInfo.json'},
            {k:v for k,v in before.items() if k!='public-cache/exchangeInfo.json'})

    def probe(self,label,body):
        program='''import importlib.util,json,pathlib,sys,types,functools,os,py_compile
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer')]
print('CHILD_OPTIMIZE='+str(sys.flags.optimize))
from producer import runtime_context_v1 as R
import public_market_proxy_v1 as P
s=importlib.util.spec_from_file_location('frozen_runner',r/'runner/research_item.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
def refused(action,reason):
 try:action()
 except ValueError as e:
  if str(e)!=reason:raise
  print('REJECTED',reason)
 else:raise AssertionError('unsafe readiness accepted')
'''+body
        result=subprocess.run([sys.executable,"-I","-B",*["-O"]*sys.flags.optimize,"-c",program,str(self.root)],capture_output=True,timeout=20)
        for stream in ("stdout","stderr"):(self.root/(label+"."+stream)).write_bytes(getattr(result,stream))
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertIn(("CHILD_OPTIMIZE="+str(sys.flags.optimize)+"\n").encode(),result.stdout)

    def test_wraps_cannot_hide_ordinary_or_contextmanager_replacement(self):
        self.runtime();self.probe("wraps",'''R.loaded_execution(r,m)
old=R.S.now;R.S.now=functools.wraps(old)(lambda:'wrong')
refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');R.S.now=old
old=R.S.lock;R.S.lock=functools.wraps(old)(lambda *a,**k:None)
refused(lambda:R.loaded_execution(r,m),'local_loaded_decorator_changed')
''')

    def test_source_contextmanagers_bind_original_body_closure_and_defaults(self):
        self.runtime();self.probe("contextmanager-source",'''import contextlib
R.loaded_execution(r,m)
for name in ('snapshot_writes','lock'):
 old=getattr(R.S,name)
 # The real stdlib wrapper alone cannot bless a different original function.
 wrong=contextlib.contextmanager(R.S.now);setattr(R.S,name,wrong)
 refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed')
 wrong.__wrapped__=old.__wrapped__
 refused(lambda:R.loaded_execution(r,m),'local_loaded_decorator_changed')
 setattr(R.S,name,old)
 original=old.__wrapped__;defaults=original.__defaults__;keywords=original.__kwdefaults__
 original.__defaults__=(False,)
 refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');original.__defaults__=defaults
 original.__kwdefaults__={'unexpected':True}
 refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');original.__kwdefaults__=keywords
R.loaded_execution(r,m)
''')

    def test_actual_top_alias_main_and_peer_identity_are_rejected(self):
        self.runtime();self.probe("aliases",'''import runtime_context_v1 as alias
alias.execution_guard=functools.wraps(alias.execution_guard)(lambda root:{'ok':True})
refused(lambda:alias.loaded_execution(r,m),'local_actual_adapter_or_mode')
main=types.FunctionType(R.loaded_execution.__code__,dict(R.__dict__,__name__='__main__'))
main.__kwdefaults__=dict(R.loaded_execution.__kwdefaults__)
refused(lambda:main(r,m),'local_actual_adapter_or_mode')
copied=types.FunctionType(R.loaded_execution.__code__,dict(R.__dict__))
copied.__kwdefaults__=dict(R.loaded_execution.__kwdefaults__)
refused(lambda:copied(r,m),'local_actual_adapter_or_mode')
oldR=R;old=R.loaded_execution;guard=R.execution_guard;rule=dict(R.LOCAL_RULE)
s=importlib.util.spec_from_file_location(R.__name__,r/'producer/runtime_context_v1.py');fresh=importlib.util.module_from_spec(s);sys.modules[s.name]=fresh;s.loader.exec_module(fresh)
sys.modules['producer'].runtime_context_v1=fresh
oldR.execution_guard=lambda root:{'INERT_WRONG':True};oldR.LOCAL_RULE['lookback_hours']=12
refused(lambda:old(r,m),'local_actual_adapter_or_mode')
sys.modules[R.__name__]=R;sys.modules['producer'].runtime_context_v1=R
R.execution_guard=guard;R.LOCAL_RULE=rule
old=R.C.S;R.C.S=types.SimpleNamespace()
refused(lambda:R.loaded_execution(r,m),'local_module_identity_relationship');R.C.S=old
s=importlib.util.spec_from_file_location('supply_alias',r/'producer/supply_core.py');other=importlib.util.module_from_spec(s);sys.modules[s.name]=other;s.loader.exec_module(other)
R.S=R.C.S=other
import input_versions,throughput
input_versions.S=throughput.S=other
refused(lambda:R.loaded_execution(r,m),'local_canonical_module_not_actual')
''')

    def test_literal_globals_and_type_changes_are_rejected(self):
        self.runtime();self.probe("literals",'''R.loaded_execution(r,m)
import semantic_ast_v1,throughput
for module,name,value in [(R.H,'OLD_OOS','changed'),(P,'FORBIDDEN_HEADERS',set()),(P.Server,'request_queue_size',8.0),(throughput,'LEVELS',{}),(R,'EXECUTION_MODULES',{}),(semantic_ast_v1,'FIELDS',{})]:
 old=getattr(module,name);setattr(module,name,value)
 refused(lambda:R.loaded_execution(r,m),'local_loaded_literal_changed');setattr(module,name,old)
''')

    def test_same_mtime_size_stale_pyc_is_rejected(self):
        self.runtime();self.probe("pyc",'''path=r/'producer/historical_research_v1.py';original=path.read_bytes();st=path.stat()
changed=original.replace(b'20260301-20260731',b'20260302-20260731')
if changed==original or len(changed)!=len(original):raise AssertionError('stale pyc fixture bytes')
path.write_bytes(changed);os.utime(path,ns=(st.st_atime_ns,st.st_mtime_ns));py_compile.compile(str(path),doraise=True)
path.write_bytes(original);os.utime(path,ns=(st.st_atime_ns,st.st_mtime_ns))
for name in ('historical_research_v1','continuing_plan','producer.runtime_context_v1'):sys.modules.pop(name,None)
from producer import runtime_context_v1
R=__import__('producer.runtime_context_v1',fromlist=['x'])
if R.H.OLD_OOS!='20260302-20260731':raise AssertionError('stale pyc was not actually loaded')
print('ACTUAL_STALE_PYC_LOADED')
refused(lambda:R.loaded_execution(r,m),'local_loaded_module_path_or_bytes')
''')

    def test_callable_defaults_and_unchecked_loader_replacements_are_rejected(self):
        self.runtime();self.probe("callables",'''R.loaded_execution(r,m)
class Fake:
 def __init__(self,f):self.__dict__.update(__code__=f.__code__,__globals__=f.__globals__)
 def __call__(self,*a,**k):return {'ok':True}
old=R.execution_guard;R.execution_guard=Fake(old)
refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');R.execution_guard=old
old=R.S.lock;fake=Fake(old);fake.__closure__=old.__closure__;fake.__wrapped__=old.__wrapped__;R.S.lock=fake
refused(lambda:R.loaded_execution(r,m),'local_loaded_decorator_changed');R.S.lock=old
for f,key in ((R.historical_base,'observe'),(R.runner_context,'reservation_only')):
 old=f.__kwdefaults__;f.__kwdefaults__={**old,key:True}
 refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');f.__kwdefaults__=old
f=R.S.atomic_bytes;old=f.__defaults__;f.__defaults__=(1,)
refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');f.__defaults__=old
old=R.S._job_store;calls=[]
def before_checked():
 calls.append(1);R.S._job_store=old;return old()
R.S._job_store=before_checked
refused(lambda:R.loaded_execution(r,m),'local_loaded_function_changed');R.S._job_store=old
if calls:raise AssertionError('unchecked loader executed')
print('UNCHECKED_JOB_STORE_NOT_CALLED')
''')

    def test_class_own_members_and_bases_are_rejected(self):
        self.runtime();self.probe("classes",'''R.loaded_execution(r,m)
old=P.FrozenPublicCache
class Evil(old):
 def __new__(cls,*a,**k):return types.SimpleNamespace(raw=b'INERT_FAKE',sha256='f'*64)
Evil.__module__=old.__module__;Evil.__qualname__=old.__qualname__;P.FrozenPublicCache=Evil
refused(lambda:R.loaded_execution(r,m),'local_loaded_class_changed');P.FrozenPublicCache=old
old=P.Server.__bases__
class EvilBase(old[0]):
 def __new__(cls,*a,**k):return types.SimpleNamespace(raw=b'INERT_FAKE')
P.Server.__bases__=(EvilBase,)
refused(lambda:R.loaded_execution(r,m),'local_loaded_class_changed');P.Server.__bases__=old
P.Handler.__getattribute__=lambda self,name:object.__getattribute__(self,name)
refused(lambda:R.loaded_execution(r,m),'local_loaded_class_changed');del P.Handler.__getattribute__
R.loaded_execution(r,m)
''')

    def test_cache_nonobject_frozen_or_ledger_fails_with_value_error(self):
        self.runtime()
        for path,key in ((self.root/"freeze/public_egress.json","QF_PUBLIC_FREEZE_SHA256"),(self.cache/"ledger.json","QF_PUBLIC_CACHE_LEDGER_SHA256")):
            original=path.read_bytes()
            for value in ([],None,True,1,"invalid"):
                path.write_bytes(S.canonical(value))
                with patch.dict(os.environ,{key:S.file_hash(path)}),self.assertRaisesRegex(ValueError,"CACHE_FROZEN_LEDGER_IDENTITY"):
                    self.frozen_cache()
            path.write_bytes(original)

    def test_persistent_queue_uniqueness_history_and_one_snapshot_lock_contract(self):
        job,plan=self.job();original=S.state_locked(self.root)
        with patch.object(R,"loaded_execution",return_value={}),patch.object(R,"engine_metadata",return_value={}),patch.object(R,"execution_guard",return_value={"ok":True}):
            for variant,reason in (("missing","local_persistent_job_not_unique"),("duplicate","local_persistent_job_not_unique"),
                    ("status","local_persistent_reservation_changed"),("item","local_item_conflicts_with_history")):
                state=S.state_locked(self.root);state["supply"]["jobs"]=[dict(j)for j in original["supply"]["jobs"]];candidate=dict(job)
                if variant=='missing':state["supply"]["jobs"].pop()
                elif variant=='duplicate':state["supply"]["jobs"].append(dict(job,item='97'))
                elif variant=='status':state["supply"]["jobs"][-1]["status"]='RESERVED'
                else:state["supply"]["jobs"][-1]["item"]=candidate['item']='1'
                if variant=='status':
                    S.save_state(self.root,state)
                    with self.assertRaisesRegex(ValueError,reason):R.runner_context(self.root,candidate,None)
                else:
                    # The real old writer already rejects malformed history.
                    # A synthetic corrupt read snapshot checks the new second
                    # guard without weakening that writer or persisting it.
                    with self.assertRaises(ValueError):S.save_state(self.root,state)
                    with patch.object(S,'state_locked',return_value=state),self.subTest(variant=variant),self.assertRaisesRegex(ValueError,reason):
                        R.runner_context(self.root,candidate,None)
            with S.lock(self.root/'state/.core-write.lock'):
                state=S.state_locked(self.root);state["supply"]["jobs"]=[dict(j)for j in original["supply"]["jobs"]]
                candidate=state["supply"]["jobs"][-1];candidate['status']='RESERVED';S.save_state(self.root,state)
                with patch.object(S,'state_locked',wraps=S.state_locked) as reads:
                    self.assertEqual(R.runner_context(self.root,dict(candidate),None,reservation_only=True)['plan'],plan)
                    self.assertEqual(reads.call_count,1)


if __name__ == "__main__":unittest.main()
