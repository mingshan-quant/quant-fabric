"""B1 inert process/ZIP/cache fixtures; never FT research or an HTTP listener."""
import importlib.metadata
import importlib.util
import io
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

# This child only creates a synthetic zero-trade export. It never imports FT,
# reads prices or computes signals. Popen's real scientific argv is retained
# separately by the test, rather than pretending this child executed that argv.
INERT_CHILD = '''import json,pathlib,sys,time,zipfile,os
a=json.loads(sys.argv[1]); arg=lambda n:a[a.index(n)+1]
c=json.loads(pathlib.Path(arg('--config')).read_bytes()); strategy=arg('--strategy')
r={'strategy_name':strategy,'timerange':arg('--timerange'),'timeframe':'1h','pairlist':c['exchange']['pair_whitelist'],
   'total_trades':0,'trades':[],'profit_total_abs':0.,'profit_factor':0.,'max_drawdown_abs':0.,'profit_total':0.,
   'starting_balance':1000.,'final_balance':1000.}
p=pathlib.Path(arg('--backtest-directory'))/'inert.zip'
with zipfile.ZipFile(p,'w') as z:
 z.writestr('report.json',json.dumps({'strategy':{strategy:r}}))
 z.writestr('report_config.json',json.dumps(c))
 z.writestr('report_'+strategy+'.py',next(pathlib.Path(arg('--strategy-path')).glob('*.py')).read_bytes())
os.utime(p,(1,1))
print('INERT_FIXTURE_NOT_FREQTRADE | Absolute profit | 999999 |',flush=True)
time.sleep(.03)
'''


class LocalRunner(unittest.TestCase):
    setUp = A.LocalN1.setUp
    snapshot = A.LocalN1.snapshot

    def runtime(self):
        shutil.copyfile(HERE/"core/producer/public_market_proxy_v1.py",self.root/"producer/public_market_proxy_v1.py")
        names=set(R.EXECUTION_MODULES)|{"producer/__init__.py","runner/research_item.py"}
        manifest={"source_commit":"1"*40,"source_tag":"r53-mini-inert-b1","fixture":"NOT_ADOPTION",
            "files":{n:{"bytes":(self.root/n).stat().st_size,"sha256":S.file_hash(self.root/n)} for n in names}}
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

    def runner(self):
        spec=importlib.util.spec_from_file_location("inert_test_runner",self.root/"runner/research_item.py")
        m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
        m.ROOT=str(self.root);m.PY=str(Path(sys.executable).resolve());m.LOCAL_ONLY=True;m.ATTEMPT_ID="c"*64
        return m

    def context(self,job,plan):
        import input_versions as I
        return {"context":I.resolve(self.root,job),"plan":plan,"job":job,"loaded":{"fixture":"NO_HOST_ADOPTION"},
            "engine":{"freqtrade":"2026.9","fixture":"INERT_CHILD_NOT_ENGINE"},"guard":{"ok":True},
            "public_cache":{"sha256":self.metadata,"bytes":(self.cache/"exchangeInfo.json").stat().st_size,
                "ledger_sha256":os.environ["QF_PUBLIC_CACHE_LEDGER_SHA256"],"freeze_sha256":os.environ["QF_PUBLIC_FREEZE_SHA256"]}}

    def inert_run(self,m,job,plan):
        real_popen=subprocess.Popen;calls=[];context=self.context(job,plan)
        def spawn(argv,**kwargs):
            calls.append({"original_argv":argv,"actual_inert_argv_prefix":[sys.executable,"-B","-c","INERT_CHILD"],"env":kwargs["env"]})
            return real_popen([sys.executable,"-B","-c",INERT_CHILD,json.dumps(argv[1:])],**kwargs)
        args=["research_item.py","--item",job["item"],"--param",job["param_id"],"--stage",job["stage"],
            "--timerange",job["timerange"],"--skip-extra"]
        with patch.object(R,"runner_context",return_value=context),patch.object(m.subprocess,"Popen",side_effect=spawn),patch.object(sys,"argv",args):
            code=m.main()
        return code,calls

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
        completed=subprocess.run([sys.executable,"-I","-B","-c",body,str(self.root)],capture_output=True,timeout=20)
        (self.root/"loaded.stdout").write_bytes(completed.stdout);(self.root/"loaded.stderr").write_bytes(completed.stderr)
        self.assertEqual(completed.returncode,0,completed.stderr.decode());self.assertIn(b"STALE_LOADED_FUNCTION_REJECTED",completed.stdout)
        os.environ["QF_NATIVE_SOURCE_TAG"]="r53-mini-wrong"
        with self.assertRaisesRegex(ValueError,"local_fixed_host_source_or_engine_pin"):R.loaded_execution(self.root,self.runner())

    def test_real_engine_metadata_is_platform_specific_not_a_mock_ft_run(self):
        if platform.system()=="Linux" and platform.machine()=="aarch64":
            facts=R.engine_metadata();self.assertEqual(facts["python"],"3.14.7");print("ACTUAL_METADATA_ONLY_NOT_RESEARCH",json.dumps(facts,sort_keys=True))
        else:
            with self.assertRaises((ValueError,importlib.metadata.PackageNotFoundError)):R.engine_metadata()

    def test_unsupported_cpu_frequency_is_unknown_not_a_crash(self):
        import psutil
        with patch.object(psutil,"cpu_percent",return_value=0),patch.object(psutil,"cpu_freq",side_effect=RuntimeError("Darwin unsupported")):
            decision=R.execution_guard(self.root)
        self.assertEqual(decision["frequency_mhz"],"UNKNOWN");self.assertEqual(decision["safe_concurrency"],1)

    def test_inert_process_four_stages_private_zip_not_stdout_profit_or_mtime(self):
        job,plan=self.job();m=self.runner();before=[dict(j) for j in S.jobs(self.root)[:95]]
        with patch.dict(os.environ,{"PYTHONPATH":"INERT_UNTRUSTED","FREQTRADE__EXCHANGE__KEY":"INERT_SECRET","HTTPS_PROXY":"INERT"}):
            code,calls=self.inert_run(m,job,plan)
        self.assertEqual(code,0);self.assertEqual(len(calls),4)
        result=S.load(self.root/"items/96/result.json")
        self.assertEqual(result["main"]["metrics"]["Absolute profit"],0);self.assertEqual(result["economic_evidence"],"INSUFFICIENT")
        self.assertEqual(result["trial_counts"]["historical95_trials"],95);self.assertEqual(result["trial_counts"]["global_total_trials"],"UNKNOWN_NOT_RESET")
        self.assertFalse(result["first_discovery_countable"]);self.assertEqual(S.jobs(self.root)[:95],before)
        self.assertEqual(result["lookahead"]["status"],"UNKNOWN");self.assertEqual(result["recursive"]["status"],"UNKNOWN")
        for run in result["runs"]:
            self.assertEqual(run["metrics_evidence"]["source"],"EXACT_FRESH_BACKTEST_ZIP_V1")
            self.assertGreater(run["monotonic_elapsed_ns"],0)
            self.assertEqual(Path(run["artifacts"][0]["path"]).stat().st_mtime,1)
        for c in calls:
            self.assertFalse({"PYTHONPATH","FREQTRADE__EXCHANGE__KEY","HTTPS_PROXY"}&set(c["env"]))
        self.assertEqual(len({r["artifacts"][0]["path"] for r in result["runs"]}),4)

    def test_cached_whole_result_requires_original_loop_recovery_not_reexecution(self):
        job,plan=self.job();m=self.runner();self.inert_run(m,job,plan);before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_cached_result_requires_original_loop_recovery"):self.inert_run(m,job,plan)
        self.assertEqual(self.snapshot(),before)

    def test_orphan_stage_refuses_before_spawn_and_preserves_original(self):
        job,plan=self.job();m=self.runner();path=self.root/"items/96/stages/main/artifacts/orphan.zip";S.exclusive(path,b"ORPHAN")
        with self.assertRaisesRegex(ValueError,"local_orphan_stage_no_recompute"):self.inert_run(m,job,plan)
        self.assertEqual(path.read_bytes(),b"ORPHAN");self.assertFalse((self.root/"items/96/main.execution.json").exists())

    def test_changed_exit_stage_log_refuses_replay(self):
        job,plan=self.job();m=self.runner();self.inert_run(m,job,plan)
        (self.root/"items/96/main.stdout.txt").write_text("CORRUPTED")
        context=self.context(job,plan);m.LOCAL_EXECUTION=context
        with patch.object(R,"runner_context",return_value=context),self.assertRaisesRegex(ValueError,"stage_log_changed"):
            m.run_freqtrade(m.bt_args(m.BASE_CFG,"QFThin"+job["param_id"],job["timerange"]),"main",self.root/"items/96")

    def test_exact_zip_rejects_two_exports_source_or_trade_count_changes(self):
        job,plan=self.job();m=self.runner();self.inert_run(m,job,plan)
        receipt=S.load(self.root/"items/96/main.execution.json");inv=receipt["invocation"];art=receipt["result"]["artifacts"][0]
        with self.assertRaisesRegex(ValueError,"unique_fresh_zip"):m.exact_backtest_metrics([art,dict(art)],inv)
        path=Path(art["path"])
        with zipfile.ZipFile(path) as z:files={n:z.read(n) for n in z.namelist()}
        for change in ("source","count","path"):
            changed=dict(files)
            if change=="source":changed[next(n for n in changed if n.endswith('.py'))]=b"WRONG"
            elif change=="count":
                report=json.loads(changed["report.json"]);report["strategy"]["QFThin"+job["param_id"]]["total_trades"]=1;changed["report.json"]=json.dumps(report).encode()
            else:changed["../escape.json"]=b"{}"
            with zipfile.ZipFile(path,"w") as z:
                for name,raw in changed.items():z.writestr(name,raw)
            bound={"path":str(path),"bytes":path.stat().st_size,"sha256":S.file_hash(path)}
            with self.assertRaises(ValueError):m.exact_backtest_metrics([bound],inv)

    def test_B1_still_has_no_emission_or_scheduler(self):
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_execution_interface_not_reviewed_no_emission"):R.local_replenish(self.root)
        self.assertEqual(self.snapshot(),before);self.assertFalse(hasattr(R,"run"));self.assertEqual(len(S.jobs(self.root)),95)

    def test_reservation_fields_attempt_and_old_branches_fail_before_writes(self):
        job,plan=self.job();before=self.snapshot()
        with patch.object(R,"loaded_execution",return_value={"fixture":"UNIT_GUARD_ONLY"}),patch.object(R,"engine_metadata",return_value={}):
            for key,value in (("input_version","0"*64),("attempt_id","f"*64),("strategy_sha256","e"*64),
                    ("research_purpose","FORMAL"),("first_discovery_countable",True),("candidate_hash","d"*64)):
                with self.subTest(key=key),self.assertRaisesRegex(ValueError,"local_runner_reservation_changed"):
                    R.runner_context(self.root,dict(job,**{key:value}),None)
            for key in ("cost_context","historical_version","pair_context_id"):
                with self.subTest(key=key),self.assertRaisesRegex(ValueError,"local_runner_explicit_unsigned_job"):
                    R.runner_context(self.root,dict(job,**{key:"INERT"}),None)
        self.assertEqual(self.snapshot(),before)

    def test_local_job_missing_mode_never_enters_legacy_intent_finisher(self):
        job,plan=self.job();m=self.runner();m.LOCAL_ONLY=False
        args=["runner","--item",job["item"],"--param",job["param_id"],"--stage",job["stage"],"--timerange",job["timerange"]]
        with patch.object(S,"jobs",side_effect=AssertionError("legacy intent writer called")),patch.object(sys,"argv",args):
            with self.assertRaisesRegex(ValueError,"local_job_cannot_fall_back_to_legacy"):m.main()

    def test_legacy_pending_intent_is_readonly_reconciliation_not_completion(self):
        job,plan=self.job();state=S.state_locked(self.root);state["supply"]["pending_batch"]={"fixture":"UNKNOWN_DO_NOT_FINISH"};S.save_state(self.root,state)
        before=self.snapshot()
        with patch.object(R,"loaded_execution",return_value={}),patch.object(R,"engine_metadata",return_value={}):
            with self.assertRaisesRegex(ValueError,"local_legacy_pending_intent_requires_reconciliation"):
                R.runner_context(self.root,job,None)
        self.assertEqual(self.snapshot(),before)

    def test_stage_wrong_window_config_or_extra_strategy_refuses_before_spawn(self):
        job,plan=self.job();m=self.runner();self.inert_run(m,job,plan);context=self.context(job,plan);m.LOCAL_EXECUTION=context
        with patch.object(R,"runner_context",return_value=context):
            with self.assertRaisesRegex(ValueError,"local_stage_frozen_arguments"):
                m.run_freqtrade(m.bt_args(m.BASE_CFG,"QFThin"+job["param_id"],"20260301-20260731"),"main",self.root/"items/96")
            cfg=Path(m.BASE_CFG);raw=cfg.read_bytes();cfg.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError,"local_stage_frozen_execution_config"):
                m.run_freqtrade(m.bt_args(m.BASE_CFG,"QFThin"+job["param_id"],job["timerange"]),"main",self.root/"items/96")
            cfg.write_bytes(raw);(self.root/"items/96/execution/strategies/unbound.py").write_text("# INERT")
            with self.assertRaisesRegex(ValueError,"local_stage_only_frozen_strategy"):
                m.run_freqtrade(m.bt_args(m.BASE_CFG,"QFThin"+job["param_id"],job["timerange"]),"main",self.root/"items/96")


if __name__ == "__main__":unittest.main()
