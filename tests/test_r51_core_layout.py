"""Fixed Git fixtures exercise source custody; no host deployment or business run."""
import ast
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

CURRENT_ROOT = Path(__file__).resolve().parents[1]
R51_BASELINE = "9a8a0d9e997aa746c4d4348830675e5ceb3a0f0e"
HISTORY_ROOT = Path(os.environ.get("QF_HISTORY_GIT_ROOT", CURRENT_ROOT))
# R51 promised a pure source move. Later runtime features must keep that proof
# against the frozen R51 tree, rather than pretend the current tree is still a
# pure move. These explicitly named frozen classes are additional history
# checks; CurrentCoreContracts below exercises this working source as well.
_PHASE_FIXTURE = tempfile.TemporaryDirectory()
ROOT = Path(_PHASE_FIXTURE.name)/"r51-frozen"
subprocess.check_call(["git","clone","-q","--no-hardlinks",str(HISTORY_ROOT),str(ROOT)])
subprocess.check_call(["git","-C",str(ROOT),"checkout","-q","--detach",R51_BASELINE])
A0 = "68c059f6326862d508ac7d678f02a425be2e12dc"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


B = module("r51_fixed_builder", CURRENT_ROOT / "tools/build_engineering_delivery.py")
N = module("r51_node_plan", CURRENT_ROOT / "producer/node_runtime_v1.py")
PHASE_N = module("r51_frozen_node_plan", ROOT / "producer/node_runtime_v1.py")


def tearDownModule():
    _PHASE_FIXTURE.cleanup()


class R51FrozenPortableLayout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        for name in ("core", "adapters"):
            shutil.copytree(ROOT / name, self.repo / name,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        paths = set(PHASE_N.SOURCE_FILES)
        paths.update(p for mapping in B.PORTABLE_COST_APPLICATION_MAPS.values()
                     for p in mapping.values())
        paths.update(B.PORTABLE_COST_APPLICATION_UNCHANGED.values())
        for name in paths:
            destination = self.repo / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, destination)
        self.git("init", "-q", "--object-format=sha1")
        self.git("config", "user.name", "R51 synthetic fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.commit = self.save()

    def git(self, *args):
        return subprocess.check_output(["git", "--no-replace-objects", *args],
            cwd=self.repo, stderr=subprocess.PIPE).decode().strip()

    def save(self):
        self.git("add", ".")
        self.git("commit", "-qm", "bounded synthetic source fixture")
        return self.git("rev-parse", "HEAD")

    def artifacts(self):
        return {"producer_core_v1.zip": B.producer_core(self.repo, self.commit),
                "cost_runtime_v1.zip": B.cost_runtime_component(self.repo, self.commit),
                "l0_runtime_component_v1.zip": B.l0_runtime_component(self.repo, self.commit)}

    def test_fixed_candidate_three_packs_keep_pins_and_exclude_windows_startup(self):
        artifacts = self.artifacts()
        observed = {}
        for target, path in B.PORTABLE_COST_APPLICATION_UNCHANGED.items():
            observed[target] = (self.repo / path).read_bytes()
        for kind, name in B.COST_APPLICATION_ARTIFACTS.items():
            self.assertLessEqual(len(artifacts[name]), 50000)
            with zipfile.ZipFile(io.BytesIO(artifacts[name])) as archive:
                self.assertFalse(any(p.endswith((".cmd", ".vbs", ".ps1"))
                                     for p in archive.namelist()))
                self.assertNotIn("STARTUP_ADOPTION.json", archive.namelist())
                meta = "CORE_MANIFEST.json" if kind == "core" else "COMPONENT_MANIFEST.json"
                manifest = json.loads(archive.read(meta))
                self.assertEqual(manifest["release_kind"], B.PORTABLE_COST_APPLICATION_RELEASE_KIND)
                self.assertEqual(manifest["stage"], "SOURCE_LAYOUT_READY_NOT_RUNTIME_ACCEPTED")
                self.assertEqual(manifest["source_commit"], self.commit)
                self.assertFalse(manifest["windows_startup_adapters_included"])
                self.assertEqual(set(manifest["files"]), set(B.PORTABLE_COST_APPLICATION_MAPS[kind]))
                for target in manifest["files"]:
                    observed[target] = archive.read(target)
        view = B.cost_application_install_view(artifacts, observed)
        self.assertFalse(view["field_adoption_authorized"])
        self.assertEqual(set(view["actions"].values()), {"KEEP_IDENTICAL"})
        plan = N.installation_plan(self.repo, self.commit)
        self.assertEqual(plan["installation"], "NOT_PERFORMED")
        self.assertEqual(plan["source_layout"], "R51_CORE_CANDIDATE")
        self.assertIn("dashboard/board.py", plan["files"])
        self.assertIn("dashboard/PIPELINE.md", plan["files"])
        self.assertFalse(any(row["git_path"].startswith("adapters/") for row in plan["files"].values()))
        for target, row in plan["files"].items():
            self.assertEqual(row["sha256"], hashlib.sha256((self.repo / row["git_path"]).read_bytes()).hexdigest())

    def test_dual_layout_cannot_silently_choose_a_template(self):
        path = self.repo / "producer/windows_runtime/release_template.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}")
        self.commit = self.save()
        with self.assertRaisesRegex(ValueError, "ambiguous_source_layout"):
            self.artifacts()

    def test_node_manifest_does_not_expand_to_an_unlisted_core_module(self):
        path = self.repo / "core/producer/unreviewed.py"
        path.write_text("raise RuntimeError('must not execute or install')\n")
        self.commit = self.save()
        plan = N.installation_plan(self.repo, self.commit)
        self.assertNotIn("producer/unreviewed.py", plan["files"])
        required = self.repo / "core/producer/loop.py"
        self.git("rm", str(required.relative_to(self.repo)))
        self.commit = self.save()
        with self.assertRaisesRegex(ValueError, "node_source_set"):
            N.installation_plan(self.repo, self.commit)

    def test_unreviewed_path_and_hash_changes_rejected(self):
        path = self.repo / "core/release_template.json"
        template = json.loads(path.read_bytes())
        template["files"]["producer/loop.py"]["git_relative_path"] = "adapters/windows/runner/loop_once.cmd"
        path.write_text(json.dumps(template))
        self.commit = self.save()
        with self.assertRaisesRegex(ValueError, "fixed_file_policy"):
            self.artifacts()

    def test_source_hash_mutation_is_rejected(self):
        path = self.repo / "core/producer/loop.py"
        path.write_bytes(path.read_bytes() + b"\n# synthetic changed bytes\n")
        self.commit = self.save()
        with self.assertRaisesRegex(ValueError, "source_pin"):
            self.artifacts()

    def test_windows_member_cannot_be_added_to_portable_zip(self):
        artifacts = self.artifacts()
        name = "producer_core_v1.zip"
        for member in ("runner/loop_once.cmd", "STARTUP_ADOPTION.json"):
            data = io.BytesIO(artifacts[name])
            with zipfile.ZipFile(data, "a", compression=zipfile.ZIP_DEFLATED) as archive:
                info = zipfile.ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                archive.writestr(info, b"SYNTHETIC_NOT_INSTALLED")
            with self.assertRaisesRegex(ValueError, "zip_members"):
                B.cost_application_install_view({**artifacts, name: data.getvalue()}, {})

    def test_portable_manifest_cannot_claim_windows_whole_upgrade(self):
        artifacts = self.artifacts()
        name = "producer_core_v1.zip"
        source, data = zipfile.ZipFile(io.BytesIO(artifacts[name])), io.BytesIO()
        with source, zipfile.ZipFile(data, "w") as output:
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename == "CORE_MANIFEST.json":
                    manifest = json.loads(raw)
                    manifest["windows_whole_upgrade_supported"] = True
                    raw = B.raw_json(manifest)
                output.writestr(info, raw)
        with self.assertRaisesRegex(ValueError, "portable_scope"):
            B.cost_application_install_view({**artifacts, name: data.getvalue()}, {})

    def test_installation_whitelist_matches_reviewed_module_and_local_import_closure(self, *, node=PHASE_N, source_root=ROOT, local=False):
        policy = json.loads((self.repo / "producer/node_installation_v1.json").read_bytes())
        required = set(policy["source_files"])
        modules = {str(p.relative_to(self.repo)) for folder in ("core/producer", "core/dashboard", "core/runner")
                   for p in (self.repo / folder).glob("*.py")}
        self.assertEqual(modules, {p for p in required if p.startswith("core/")})
        self.assertEqual(required, set(node.SOURCE_FILES))
        self.assertEqual(set(node.SHARED_SOURCE_FILES), {p for p in required if p.startswith("producer/")})
        targets = {p.removeprefix("core/") if p.startswith("core/") else p for p in required}
        local_stems = {Path(p).stem for p in modules} | {Path(p).stem for p in node.SHARED_SOURCE_FILES if p.endswith(".py")}
        optional = {"runtime_context_v1", "public_market_proxy_v1"}
        # These fixed native TEST entries keep the Host adapter lazy and run
        # its policy/Host admission before touching the queue or RAM signer.
        sites = {"core/producer/loop.py": {"_local_job_binding", "_local_runtime", "_native_bo2_preheat", "native_iteration", "native_resident"},
                 "core/producer/analysis_gate_v1.py": {"_require_native_h9", "configured_original", "select_pending_configured_test"},
                 "core/producer/pack_new.py": {"_native_h9_view", "_package_context", "package"},
                 "producer/node_runtime_v1.py": {"local_backtest_config", "_original_api_stage", "_inside_worker", "validate_local_result", "validate_native_h9_result", "_inside_cache", "_inside_local_once", "_local_refusal_directory", "_record_local_worker_refusal", "local_worker_refusal", "_inside_local_check", "_inside_native_resident"}}
        if local:
            extras = {"producer/__init__.py", "producer/runtime_context_v1.py", "producer/public_market_proxy_v1.py"}
            self.assertEqual(set(node.LOCAL_EXTRAS), extras)
            self.assertEqual(len(required | extras), 41)
            required |= extras; targets |= extras; local_stems |= optional | {"__init__"}
            default = node.installation_plan(self.repo, self.commit)
            installed = node.local_installation_plan(self.repo, self.commit, "r53-mini-r55-inert")
            self.assertEqual(len(default["files"]), 38)
            self.assertEqual(set(installed["files"]), {p.removeprefix("core/") if p.startswith("core/") else "dashboard/PIPELINE.md" if p=="PIPELINE.md" else p for p in required})
            self.assertEqual(len(installed["files"]), 41)
            self.assertEqual(installed["installation"], "NOT_PERFORMED")
            self.assertEqual(installed["engine_profile"], node.LOCAL_ENGINE)
        third_party = {"cryptography", "psutil", "freqtrade", "numpy", "pandas"}
        # The original board loads this separate signed Main artifact from
        # inbox/main, inside its explicit unavailable fallback; it is not a
        # third-party dependency or an implicitly installed core module.
        main_artifacts = {"research_activity_v1"}
        api = ast.parse((source_root / "executor/api_v1.py").read_bytes())
        self.assertTrue(any(isinstance(n, ast.Dict) and any(
            isinstance(k, ast.Constant) and k.value == "research_activity_v1.py"
            and ast.unparse(v) == "release / 'producer/research_activity_v1.py'"
            for k, v in zip(n.keys, n.values)) for n in ast.walk(api)))
        board = ast.parse((self.repo / "core/dashboard/board.py").read_bytes())
        self.assertTrue(any(isinstance(n, ast.Try) and n.handlers and any(
            isinstance(child, ast.Import) and any(a.name == "research_activity_v1" for a in child.names)
            for child in ast.walk(ast.Module(body=n.body, type_ignores=[]))) for n in ast.walk(board)))
        for path in required:
            if not path.endswith(".py"):
                continue
            tree = ast.parse((self.repo / path).read_bytes())
            owners = {id(child): fn.name for fn in tree.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) for child in ast.walk(fn)}
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [n.name for n in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                    used = {n.split(".")[-1] for n in names} | ({a.name for a in node.names} if isinstance(node, ast.ImportFrom) else set())
                    if local and path not in extras and used & optional:
                        self.assertIn(owners.get(id(node)), sites.get(path, set()), (path, used, "optional import outside local-only API"))
                    for name in names:
                        root = name.split(".")[0]
                        if root not in sys.stdlib_module_names | third_party | main_artifacts | {"producer", "core"}:
                            self.assertIn(root, local_stems, (path, name))
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module in {"producer", "core.producer"}:
                        for alias in node.names:
                            self.assertIn(alias.name, local_stems, (path, node.module, alias.name))
                            self.assertIn("producer/" + alias.name + ".py", targets, (path, alias.name))
                    stem = node.module.rsplit(".", 1)[-1]
                    if stem in local_stems:
                        self.assertTrue(any(Path(p).stem == stem for p in targets), (path, stem))

    def test_source_only_candidate_keeps_non_windows_l0_refusal(self):
        tree = ast.parse((self.repo / "core/producer/continuing_l0.py").read_bytes())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_runtime")
        namespace = {"os": types.SimpleNamespace(name="posix")}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "fixed-l0-metadata-gate", "exec"), namespace)
        with self.assertRaisesRegex(ValueError, "l0_windows_runtime_not_verified"):
            namespace["_runtime"]("/synthetic/python")


class R51FrozenHistoryAndSourceCustody(unittest.TestCase):
    def original(self, path):
        return subprocess.check_output(["git", "--no-replace-objects", "show", A0 + ":" + path], cwd=ROOT)

    def test_a0_three_artifacts_remain_identical_to_original_builder(self):
        original = types.ModuleType("r51_a0_builder")
        exec(compile(self.original("tools/build_engineering_delivery.py"), "A0-fixed-builder", "exec"), original.__dict__)
        for name in ("producer_core", "cost_runtime_component", "l0_runtime_component"):
            self.assertEqual(getattr(B, name)(ROOT, A0), getattr(original, name)(ROOT, A0))
        original_node = types.ModuleType("r51_a0_node")
        exec(compile(self.original("producer/node_runtime_v1.py"), "A0-fixed-node", "exec"), original_node.__dict__)
        plan = N.installation_plan(ROOT, A0)
        self.assertEqual(plan, original_node.installation_plan(ROOT, A0))
        self.assertEqual(plan["schema_version"], 1)
        self.assertNotIn("source_layout", plan)

    def test_moved_runtime_bytes_and_research_semantics_are_preserved(self):
        original_names = subprocess.check_output(["git", "--no-replace-objects", "ls-tree", "-r", "--name-only", A0, "producer/windows_runtime"], cwd=ROOT).decode().splitlines()
        for old in original_names:
            if old.endswith(("README.md", "release_template.json")):
                continue
            prefix = "adapters/windows/" if old.endswith(("STARTUP_ADOPTION.json", ".cmd", ".vbs")) else "core/"
            new = ROOT / old.replace("producer/windows_runtime/", prefix, 1)
            before, after = self.original(old), new.read_bytes()
            if old.endswith("/continuing_l0.py"):
                def semantics(raw):
                    tree = ast.parse(raw)
                    tree.body = [n for n in tree.body if not (isinstance(n, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id in {"DOWNSTREAM_SELECTOR_SHA256", "PAIR_SELECTOR_SHA256"}
                        for t in n.targets))]
                    return ast.dump(tree, include_attributes=False)
                self.assertEqual(semantics(before), semantics(after))
            else:
                self.assertEqual(before, after, old)
        self.assertFalse(any(p.is_file() and "__pycache__" not in p.parts
                             for p in (ROOT / "producer/windows_runtime").rglob("*")))


class R51FrozenCommittedCandidateAndLegacyBuilders(unittest.TestCase):
    """Real Git trees, full A0 history and unaliased production builders."""
    builders = ("producer_core", "feedback_state_component", "history_runtime_component",
                "continuing_runtime_component", "l0_runtime_component", "state_runtime_component",
                "cost_runtime_component", "l0_downstream_runtime_component", "cost_quote_runtime_component")

    @classmethod
    def setUpClass(cls):
        # A missing baseline is a broken history checkout, never a skipped test.
        subprocess.check_call(["git", "--no-replace-objects", "cat-file", "-e", A0 + "^{commit}"], cwd=ROOT)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.tmp.name).resolve() / "candidate"
        subprocess.check_call(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(cls.repo)])
        old = cls.repo / "producer/windows_runtime"
        if old.exists():
            shutil.rmtree(old)
        for directory in ("core", "adapters"):
            destination = cls.repo / directory
            if destination.exists():
                shutil.rmtree(destination)
            shutil.copytree(ROOT / directory, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for path in (*PHASE_N.SHARED_SOURCE_FILES, "tools/build_engineering_delivery.py"):
            shutil.copyfile(ROOT / path, cls.repo / path)
        def git(*args):
            return subprocess.check_output(["git", "--no-replace-objects", "-c", "core.hooksPath=/dev/null",
                "-c", "user.name=R51 isolated fixture", "-c", "user.email=fixture@example.invalid", *args],
                cwd=cls.repo, stderr=subprocess.PIPE).decode().strip()
        git("add", "-A")
        git("commit", "--allow-empty", "-qm", "isolated committed portable candidate")
        cls.commit = git("rev-parse", "HEAD")
        cls.legacy = types.ModuleType("r51_original_all_builders")
        raw = subprocess.check_output(["git", "--no-replace-objects", "show", A0 + ":tools/build_engineering_delivery.py"], cwd=ROOT)
        exec(compile(raw, "A0-all-fixed-builders", "exec"), cls.legacy.__dict__)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def artifacts(self):
        return {name: getattr(B, function)(self.repo, self.commit) for name, function in (
            ("producer_core_v1.zip", "producer_core"), ("cost_runtime_v1.zip", "cost_runtime_component"),
            ("l0_runtime_component_v1.zip", "l0_runtime_component"))}

    def a0_observed(self):
        closure = {target: path for mapping in B.PORTABLE_COST_APPLICATION_MAPS.values()
                   for target, path in mapping.items()}
        closure.update(B.PORTABLE_COST_APPLICATION_UNCHANGED)
        return {target: subprocess.check_output(["git", "--no-replace-objects", "show", A0 + ":" +
            path.replace("core/", "producer/windows_runtime/", 1) if path.startswith("core/") else A0 + ":" + path],
            cwd=self.repo) for target, path in closure.items()}

    def test_every_actual_component_builds_from_committed_portable_tree(self):
        sizes = {}
        for function in self.builders:
            with self.subTest(function=function):
                raw = getattr(B, function)(self.repo, self.commit)
                sizes[function] = len(raw)
                self.assertLessEqual(len(raw), 50000)
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    name = "CORE_MANIFEST.json" if function == "producer_core" else "COMPONENT_MANIFEST.json"
                    manifest = json.loads(archive.read(name))
                    self.assertEqual(manifest["source_commit"], self.commit)
                    self.assertEqual(manifest["release_kind"], B.PORTABLE_COST_APPLICATION_RELEASE_KIND)
                    self.assertFalse(manifest["windows_whole_upgrade_supported"])
                    self.assertEqual(manifest["absent_members_policy"], "LEAVE_UNMENTIONED_FILES_UNCHANGED")
                    for target, row in manifest["files"].items():
                        source = subprocess.check_output(["git", "show", self.commit + ":" + row["git_relative_path"]], cwd=self.repo)
                        self.assertEqual(archive.read(target), source)
                        self.assertEqual(row["sha256"], hashlib.sha256(source).hexdigest())
        output = self.repo.parent / "client"
        if output.exists():
            shutil.rmtree(output)
        assets = B.build(self.repo, output, self.commit, B.raw_json({"schema_version": 1, "no_order_sent": True}))
        self.assertEqual(set(assets), {"engineering_client_v1.zip", "source_file_policy.json",
                                     "execution_compatibility_v1.json", "CLIENT_MANIFEST.json"})
        self.assertTrue(all(0 < row["bytes"] <= 50000 for row in assets.values()))
        print("PORTABLE_ARTIFACT_BYTES=" + json.dumps(sizes, sort_keys=True))

    def test_flattened_installation_loads_real_selectors_without_import_aliases(self):
        plan = N.installation_plan(self.repo, self.commit)
        installation = self.repo.parent / "mini-source-only"
        for target, row in plan["files"].items():
            destination = installation / target
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(subprocess.check_output(
                ["git", "show", self.commit + ":" + row["git_path"]], cwd=self.repo))
        code = """import pathlib,sys
sys.path.insert(0,sys.argv[1])
import continuing_plan,input_versions,l0_downstream_selector_v2,l0_pair_selector_v1
expected=pathlib.Path(sys.argv[1])
for module in (continuing_plan,input_versions,l0_downstream_selector_v2,l0_pair_selector_v1):
    assert pathlib.Path(module.__file__).parent==expected
for module,kwargs in ((l0_downstream_selector_v2,{'actual_parent_plan_id':'','seen_native_pair_keys':set(),'supply':None,'history':None,'basis':{}}),
                      (l0_pair_selector_v1,{'actual_parent_plan_id':'','seen_native_pair_keys':set(),'supply':None,'history':None,'basis_by_pair':{},'pair_context_refs':{}})):
    try: module.propose(expected,{}, {}, **kwargs)
    except (KeyError,ValueError): pass
    else: raise AssertionError('invalid frozen state accepted')
"""
        subprocess.check_call([sys.executable, "-I", "-B", "-c", code,
                               str(installation / "producer")], cwd=installation)

    def test_old_fixed_builders_preserve_bytes_or_the_same_existing_refusal(self):
        def result(builder, function):
            try:
                return "bytes", getattr(builder, function)(self.repo, A0)
            except (ValueError, subprocess.CalledProcessError) as error:
                return "refusal", type(error).__name__, str(error)
        for function in self.builders:
            with self.subTest(function=function):
                self.assertEqual(result(B, function), result(self.legacy, function))

    def test_real_a0_preimages_accept_only_three_reviewed_selector_replacements(self):
        artifacts, observed = self.artifacts(), self.a0_observed()
        view = B.cost_application_install_view(artifacts, observed)
        replacements = {target for target, action in view["actions"].items() if action == "REPLACE_CAS"}
        self.assertEqual(replacements, {"producer/continuing_l0.py", "producer/l0_downstream_selector_v2.py",
                                        "producer/l0_pair_selector_v1.py"})
        with zipfile.ZipFile(io.BytesIO(artifacts["l0_runtime_component_v1.zip"])) as archive:
            manifest = json.loads(archive.read("COMPONENT_MANIFEST.json"))
            self.assertIn("producer/l0_downstream_selector_v2.py", manifest["files"])
            self.assertNotIn("producer/l0_downstream_selector_v2.py", manifest["unchanged_dependencies"])
            for target in replacements:
                row = manifest["files"][target]
                self.assertEqual(row["old_sha256"], hashlib.sha256(observed[target]).hexdigest())
                self.assertEqual(row["old_bytes"], len(observed[target]))
        self.assertFalse(view["field_adoption_authorized"])
        self.assertFalse(view["windows_whole_upgrade_supported"])

    def test_unknown_a0_selector_preimage_or_incomplete_view_cannot_pass_cas(self):
        artifacts, observed = self.artifacts(), self.a0_observed()
        target = "producer/l0_downstream_selector_v2.py"
        with self.assertRaisesRegex(ValueError, "unknown_field_preimage"):
            B.cost_application_install_view(artifacts, {**observed, target: observed[target] + b"\n"})
        del observed[target]
        with self.assertRaisesRegex(ValueError, "complete_field_view_required"):
            B.cost_application_install_view(artifacts, observed)

    def test_legacy_and_portable_artifacts_cannot_form_one_release(self):
        artifacts = self.artifacts()
        artifacts["cost_runtime_v1.zip"] = B.cost_runtime_component(self.repo, A0)
        with self.assertRaisesRegex(ValueError, "mixed_layout"):
            B.cost_application_install_view(artifacts, {})


class CurrentCoreContracts(unittest.TestCase):
    """Current working source and its committed clone; no historical substitution."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.tmp.name).resolve() / "current"
        subprocess.check_call(["git", "clone", "-q", "--no-hardlinks", str(CURRENT_ROOT), str(cls.repo)])
        names = subprocess.check_output(["git", "-C", str(CURRENT_ROOT), "ls-files", "-z"]).split(b"\0")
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
        cls.files = module("r53_current_l0_files", CURRENT_ROOT / "producer/l0_run_files_v1.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_current_installation_whitelist_and_imports_are_observed(self):
        # The source-only R contract has no Host entry. Once any Host entry
        # exists, require the complete interface and its actual 41-file product.
        # This is a source API shape, never an environment-controlled test skip.
        host = [hasattr(N, name) for name in ("local_installation_plan", "start_local_once",
                                             "_inside_local_once", "_inside_worker")]
        self.assertIn(sum(host), (0, len(host)), "partial Host API cannot fall back to default38")
        R51FrozenPortableLayout.test_installation_whitelist_matches_reviewed_module_and_local_import_closure(
            self, node=N, source_root=self.repo, local=all(host))

    def test_current_native_entries_refuse_before_queue_or_signer_work(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("queue, worker or signer touched before native admission")
        def policy_denied(*args):
            raise ValueError("native_fixed_policy_required")
        runtime = types.SimpleNamespace(native_policy=policy_denied, native_mode=lambda: False)
        producer = types.ModuleType("producer"); producer.runtime_context_v1 = runtime
        tree = ast.parse((self.repo / "core/producer/loop.py").read_bytes())
        namespace = {"PY": "unused", "run_research": forbidden, "Path": Path,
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

    def test_current_three_fixed_r51_builders_refuse_changed_source_pins(self):
        # The R51 templates are frozen contracts. Do not re-sign those packages
        # for new R53 source merely to turn this current-tree check green.
        for name in ("producer_core", "cost_runtime_component", "l0_runtime_component"):
            with self.subTest(builder=name), self.assertRaisesRegex(ValueError, "cost_application_source_(pin|bound)"):
                getattr(B, name)(self.repo, self.commit)

    def test_current_l0_pins_and_scientific_functions_match_current_bytes(self):
        for name, expected in self.files.PINS.items():
            self.assertEqual(hashlib.sha256((self.repo / "core/producer" / name).read_bytes()).hexdigest(), expected, name)
        current = self.files._science_ast((self.repo / "core/producer/supply_core.py").read_bytes(),
            self.files._S_FUNCTIONS, self.files._S_CONSTANTS)
        self.assertEqual(current, self.files._CURRENT_SCIENCE_S)
        self.assertNotEqual(current, self.files._SCIENCE_S)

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
        self.assertEqual(len(N.SOURCE_FILES), 38)
        self.assertEqual(PHASE_N.execution_plan(value)["producer_id"], "local-01-qfthin")

    def test_current_installed_l0_modules_load_and_old_history_stays_fail_closed(self):
        plan = N.installation_plan(self.repo, self.commit)
        root = self.repo.parent / "installed-current"
        for target, row in plan["files"].items():
            path = root / target; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(subprocess.check_output(["git", "-C", str(self.repo), "show", self.commit + ":" + row["git_path"]]))
        code = """import pathlib,sys,json
root=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(root/'producer'))
import l0_run_files_v1 as F
S,H,T=F.load_native(root)
assert all(pathlib.Path(m.__file__).parent==root/'producer'for m in (S,H,T))
try:F._legacy_science(root)
except ValueError as e:assert str(e)=='l0_legacy_native_mapping_changed'
else:raise AssertionError('current AST identities silently re-signed old71')
import history_runtime as HR,l0_pair_selector_v1 as P
identity={'source_module_sha256':S.file_hash(pathlib.Path(HR.__file__)),
 'strategy_module_sha256':F.LEGACY_71_IDENTITY['runtime_sources']['historical_research_v1.py']}
version=S.digest(identity);manifest={'version':version,'identity':identity}
p=root/'freeze/history'/(''+version+'.json');S.atomic(p,manifest)
state={'historical_research':{'version':version,'manifest_sha256':S.file_hash(p)}}
S.atomic(root/'state/continuation.json',state)
before=p.read_bytes()
try:HR.manifest(root,version)
except ValueError as e:assert str(e)=='history_loaded_source_changed'
else:raise AssertionError('old R41 history source silently rebound')
try:P._history(root,state,H,S)
except ValueError as e:assert str(e)=='pair_selector_original_H_manifest_binding'
else:raise AssertionError('old R41 pair history source silently rebound')
assert p.read_bytes()==before
print(json.dumps({'current_l0_native_modules_loaded':True,'old71_and_old_R41_source_rebind':False}))
"""
        subprocess.check_call([sys.executable, "-I", "-B", "-c", code, str(root)], cwd=root)

    def runtime(self, *, platform, system, local, launcher, actual, name="posix"):
        tree = ast.parse((self.repo / "core/producer/continuing_l0.py").read_bytes())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_runtime")
        calls = []
        value = {"version": "2026.9", "executable": launcher, "base_executable": actual,
                 "actual_executable": actual, "machine": "aarch64", "system": system}
        def probe(argv, **kwargs):
            calls.append((argv, kwargs))
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(value).encode())
        namespace = {"os": types.SimpleNamespace(name=name, environ={"QF_LOCAL_RESEARCH_ONLY": local},
                        path=types.SimpleNamespace(samefile=lambda a, b: a == b)),
                     "sys": types.SimpleNamespace(platform=platform), "json": json,
                     "subprocess": types.SimpleNamespace(run=probe),
                     "F": types.SimpleNamespace(FT_LAUNCHER=launcher)}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "current-l0-metadata-gate", "exec"), namespace)
        process = types.SimpleNamespace(Process=lambda: types.SimpleNamespace(exe=lambda: "/parent/python"))
        with patch.dict(sys.modules, {"psutil": process}):
            return namespace["_runtime"](launcher), calls

    def test_current_source_only_l0_refuses_non_windows_before_probe(self):
        for platform,local in (("darwin","1"),("linux","1"),("linux","0")):
            with self.subTest(platform=platform,local=local),self.assertRaisesRegex(ValueError,"l0_windows_runtime_not_verified"):
                self.runtime(platform=platform,system="Linux",local=local,launcher="/base/python",actual="/base/python")

    def test_current_windows_probe_preserves_venv_launcher_distinct_from_base(self):
        value, calls = self.runtime(platform="win32", system="Windows", local="0", name="nt",
            launcher="C:/ft/.venv/Scripts/python.exe", actual="C:/uv/base/python.exe")
        self.assertEqual(value["launcher_executable"], "C:/ft/.venv/Scripts/python.exe")
        self.assertEqual(value["base_executable"], "C:/uv/base/python.exe")
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
