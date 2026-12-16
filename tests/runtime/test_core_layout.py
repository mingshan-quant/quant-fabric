"""Current Core source custody and pre-business admission; no deployment."""
import ast,hashlib,importlib.util,json,os,shutil,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
CURRENT_ROOT=Path(__file__).resolve().parents[1]
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
N=module("current_node_plan",CURRENT_ROOT/"producer/node_runtime_v1.py")

class CurrentCoreContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.tmp.name).resolve() / "current"
        subprocess.check_call(["git", "clone", "-q", "--no-hardlinks", str(CURRENT_ROOT), str(cls.repo)])
        # In the CI-shaped legacy view the bytes on disk are untracked, so list them too.
        names = subprocess.check_output(["git", "-C", str(CURRENT_ROOT), "ls-files", "-z", "--cached",
                                         "--others", "--exclude-standard"]).split(b"\0")
        # A fresh committed copy includes current working edits. The real Main
        # source commit is frozen and rebound separately before model review.
        for raw in names:
            if not raw:
                continue
            relative = raw.decode(); source = CURRENT_ROOT / relative
            target = cls.repo / relative
            if source.is_file() and not source.is_symlink():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            elif target.exists():
                target.unlink()
        git = ["git", "-C", str(cls.repo), "-c", "core.hooksPath=/dev/null",
               "-c", "user.name=Current Core fixture", "-c", "user.email=fixture@example.invalid"]
        subprocess.check_call(git + ["add", "-A"])
        subprocess.check_call(git + ["commit", "-q", "--allow-empty", "-m", "current Core source fixture"])
        cls.commit = subprocess.check_output(git + ["rev-parse", "HEAD"]).decode().strip()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_current_installation_whitelist_and_imports_are_observed(self):
        policy=json.loads((self.repo/"producer/node_installation_v1.json").read_bytes())
        # The reviewed policy file is the pin; a fixed count went stale at #662 (47) and every
        # merged growth since (#691 ... #1102, now 89) was reviewed with the policy itself.
        self.assertIn("producer/native_daily_summary.py", N.SOURCE_FILES)
        self.assertEqual(policy["source_files"],list(N.SOURCE_FILES))
        plan=N.local_installation_plan(self.repo,self.commit,"r53-mini-retirement-inert")
        expected={N.installed_source_name(p) for p in N.SOURCE_FILES}|set(N.LOCAL_EXTRAS)
        self.assertEqual(set(plan["files"]),expected)
        self.assertFalse(any("l0_"in p or "continuing_l0"in p or p.startswith("dashboard/")for p in plan["files"]))
        self.assertIn("runner/research_item.py",plan["files"])
        for target,pin in plan["files"].items():
            raw=(self.repo/pin["git_path"]).read_bytes()
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(pin["bytes"],pin["sha256"]))
        self.assertEqual(plan["installation"],"NOT_PERFORMED")

    def test_current_native_entries_refuse_before_queue_or_signer_work(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("queue, worker or signer touched before native admission")
        def policy_denied(*args):
            raise ValueError("native_fixed_policy_required")
        runtime = types.SimpleNamespace(native_policy=policy_denied, native_mode=lambda: False)
        producer = types.ModuleType("producer"); producer.runtime_context_v1 = runtime
        producer.native_daily_summary = types.ModuleType("native_daily_summary")  # imported, never called
        tree = ast.parse((self.repo / "core/producer/loop.py").read_bytes())
        namespace = {"PY": "unused", "run_research": forbidden, "Path": Path, "os": os, "threading": __import__("threading"),
                     "S": types.SimpleNamespace(jobs=forbidden, lock=forbidden)}
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name in {"native_iteration", "native_resident"}]
        self.assertEqual({n.name for n in functions}, {"native_iteration", "native_resident"})
        exec(compile(ast.Module(body=functions, type_ignores=[]), "fixed-native-admission", "exec"), namespace)
        with patch.dict(sys.modules, {"producer": producer,
                "input_versions": types.ModuleType("input_versions"),
                "result_delivery": types.ModuleType("result_delivery")}):
            with self.assertRaisesRegex(ValueError, "^native_fixed_policy_required$"):
                namespace["native_iteration"]("/not-opened")
            with self.assertRaisesRegex(ValueError, "^native_explicit_TEST_node_entry_required$"):
                namespace["native_resident"]("/not-opened", signer=object(), opener=forbidden, stop=object())
        node_tree = ast.parse((self.repo / "producer/node_runtime_v1.py").read_bytes())
        entry = next(n for n in node_tree.body if isinstance(n, ast.FunctionDef)
                     and n.name == "_inside_native_resident")
        host = {"_inside_local_check": policy_denied}
        exec(compile(ast.Module(body=[entry], type_ignores=[]), "fixed-native-Host-admission", "exec"), host)
        with self.assertRaisesRegex(ValueError, "^native_fixed_policy_required$"):
            host["_inside_native_resident"]("/not-opened", "/not-opened-ca")

    def test_current_node_plan_keeps_identity_and_adoption_unknown(self):
        # A schema1 node shape is only a source preparation input. It does not
        # supply a registration/freeze receipt or authorize any launch.
        runtime = self.repo.parent / "synthetic-runtime-not-started"
        value = {"schema_version": 1, "node_id": "r7-source-only-unknown", "platform": "darwin",
                 "root": str(runtime), "python": sys.executable, "data_dir": str(runtime / "data")}
        path = self.repo.parent / "synthetic-node-config.json"
        path.write_text(json.dumps(value))
        plan = N.execution_plan(N.load_node(path))
        self.assertEqual(plan["execution"], "NOT_STARTED")
        self.assertEqual(plan["producer_id"], "UNKNOWN")
        self.assertEqual(plan["required_producer_id"], "research-01")
        self.assertEqual(plan["pairing"], "RESEARCH_01_REQUIRED")
        self.assertEqual(plan["research_01_registration_receipt"], "UNKNOWN")
        self.assertEqual(plan["old_producer_new_writes_frozen_receipt"], "UNKNOWN")
        self.assertFalse(plan["old_worker214_migrated"])
        self.assertFalse(plan["accounts_or_private_keys_copied"])

if __name__=="__main__":unittest.main(verbosity=2)
