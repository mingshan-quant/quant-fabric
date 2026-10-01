"""Offline fixtures. Never send an economic task or alter shared source snapshots."""
import ast
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from artifact_rebind_template import canonical, digest, rebind, sha
from fixture_inputs import HERE, inputs, pinned
from research_development_materializer import build_proposal_package, encoded


def source_module(name):
    """Unchanged local source functions; omit unrelated production imports."""
    path = HERE.parent / "source/10_scripts" / (name+".py")
    tree = ast.parse(path.read_text())
    standard = set(sys.stdlib_module_names) | {"__future__"}
    tree.body = [n for n in tree.body if not isinstance(n, ast.If)
        and not (isinstance(n, ast.ImportFrom) and n.module.split(".")[0] not in standard)
        and not (isinstance(n, ast.Import) and any(a.name.split(".")[0] not in standard for a in n.names))]
    m = types.ModuleType(name)
    m.__file__ = str(path)
    m.active_worker_nodes = lambda root: ["local-01"]
    exec(compile(tree, str(path), "exec"), m.__dict__)
    return m


class MaterializerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix=".fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.args = list(inputs())
        self.proposal, self.template, self.policy, self.parent = self.args
        self.out = self.root / "output"

    def build(self):
        return build_proposal_package(*self.args, self.out)

    def load(self, ref):
        return json.loads((self.out/ref["path"]).read_bytes())

    def test_valid_contract_task_cost_data_and_metadata(self):
        before = copy.deepcopy(self.args)
        result = self.build()
        self.assertEqual(self.args, before)
        task, contract, program = [self.load(result[k]) for k in ("task", "contract", "program")]
        p = task["params"]
        old = json.loads(Path(self.template["task"]["path"]).read_bytes())["params"]
        for key in ("cost_model", "fee", "slippage_assumption", "stress_slippage_assumption", "timerange",
                    "stake_amount", "initial_balance", "leverage", "require_cashflow_worker_identity",
                    "require_native_execution_contract_v1", "require_trade_cashflows", "historical_ranges"):
            self.assertEqual(p[key], old[key], key)
        cash = copy.deepcopy(old["cashflow_evidence_contract"])
        cash["preregistered_stress"]["registration_id"] = p["candidate_id"]
        self.assertEqual(p["cashflow_evidence_contract"],cash)
        for key in ("semantic_lineage_sha256", "mechanism_lineage_id", "mechanism_family_lineage_sha256",
                    "parent_lineage", "parent_candidate_ids", "research_identity", "research_semantic_sha256"):
            self.assertEqual(p[key], contract[key])
        self.assertEqual(program["budget"], {"max_executions":1,"max_task_seconds":1800})
        self.assertEqual(len(program["trials"]),1)
        self.assertNotIn("transport_retry_policy",program)
        self.assertFalse(program["enabled"])
        self.assertFalse(p["independent_mechanism_increment"])
        self.assertEqual(contract["execution_contract"]["schema_version"],"deterministic_hypothesis_dsl_v2")
        self.assertEqual(contract["materialization_normalization"]["input_schema"],"deterministic_hypothesis_dsl_v1")
        self.assertIn("fill_method=None",p["strategy_file_content"])
        for row in result["files"]:
            data = (self.out/row["path"]).read_bytes()
            self.assertEqual(sha(data),row["sha256"])
        artifact = p["research_input_artifact"]
        old_zip = zipfile.ZipFile(self.template["artifact_bundle"]["path"])
        new_zip = zipfile.ZipFile(self.out/"11_packages/research_artifacts"/artifact["bundle_url"].rsplit("/",1)[1])
        with old_zip,new_zip:
            for name in old_zip.namelist():
                if name != "manifest.json": self.assertEqual(old_zip.read(name),new_zip.read(name))
        metadata = p["deterministic_validator_metadata"]
        self.assertEqual((self.out/"11_packages"/metadata["bundle_filename"]).read_bytes(),
                         Path(self.template["metadata_bundle"]["path"]).read_bytes())
        self.assertEqual(metadata["execution_contract_sha256"],digest({k:v for k,v in metadata.items() if k!="execution_contract_sha256"}))
        self.assertEqual(contract["artifact_sha256"],sha(p["strategy_file_content"].encode()))
        self.assertEqual(metadata["strategy_contract_sha256"],result["contract"]["sha256"])

    def test_existing_controller_identity_and_metadata_functions(self):
        result = self.build()
        program = self.load(result["program"])
        controller = source_module("research_program_controller")
        identity = source_module("research_identity_v7")
        ingestion = source_module("safe_task_ingestion")
        controller.validate_program(program,datetime(2026,9,19,20,tzinfo=timezone.utc))
        selection = {"status":"READY", "trial":program["trials"][0],
                     "research_semantic_sha256":digest(program["trials"][0]["research_identity"])}
        task = controller.build_task(program, selection, self.out)
        first = identity.attach_research_identity(task)
        self.assertEqual(first, identity.attach_research_identity(task))
        self.assertEqual(first["status"], "COMPLETE")
        self.assertEqual(first["mechanism_identity_source"],"validated_semantic_lineage_sha256")
        self.assertFalse(first["independent_mechanism_increment"])
        ingestion.ROOT = self.out
        ingestion.VALIDATOR_METADATA_REGISTRY = self.out/result["metadata_registry"]["path"]
        self.assertEqual(ingestion.validate_deterministic_validator_metadata_contract(task),[])
        (self.out/"09_configs").mkdir()
        (self.out/"09_configs/research_programs_v1.json").write_bytes(encoded({"programs":[{"enabled":True,**result["program"]}]}))
        controller.program_runtime = lambda *args,**kwargs: (selection,{})
        with patch.dict(sys.modules,safe_task_ingestion=ingestion):
            controller.validate_registered_task(task,self.out)
            task["params"]["fee"] = 0.0001
            with self.assertRaisesRegex(ValueError,"program_task_parameter_mutation:fee"):
                controller.validate_registered_task(task,self.out)

    def test_equal_bytes_replay_and_fresh_process(self):
        result = self.build()
        self.assertEqual(result,self.build())
        (self.out/"package-manifest.json").unlink()
        self.assertEqual(result,self.build())
        code = "from fixture_inputs import inputs;from research_development_materializer import build_proposal_package;import sys; print(build_proposal_package(*inputs(),sys.argv[1])['manifest_sha256'])"
        env = {**os.environ,"PYTHONDONTWRITEBYTECODE":"1"}
        child = subprocess.run([sys.executable,"-B","-c",code,str(self.root/"restart")],cwd=HERE,env=env,
                               capture_output=True,text=True,check=True)
        self.assertEqual(child.stdout.strip(),result["manifest_sha256"])

    def test_output_conflict_fail_before_mutation(self):
        self.build()
        before = {str(p.relative_to(self.out)):sha(p.read_bytes()) for p in self.out.rglob("*") if p.is_file()}
        self.proposal["hypothesis"] += " changed"
        with self.assertRaisesRegex(ValueError,"output_conflict"):
            self.build()
        self.assertEqual(before,{str(p.relative_to(self.out)):sha(p.read_bytes()) for p in self.out.rglob("*") if p.is_file()})

    def test_failure_before_atomic_link_replays(self):
        original_link = os.link
        calls = []
        def fail_second(source, target):
            calls.append(str(target))
            if len(calls) == 2:
                raise OSError("injected before atomic link")
            return original_link(source,target)
        with patch("research_development_materializer.os.link",side_effect=fail_second):
            with self.assertRaisesRegex(OSError,"injected"):
                self.build()
        self.assertFalse((self.out/"package-manifest.json").exists())
        self.assertFalse(Path(calls[1]).exists())
        self.assertEqual(len(list(self.out.rglob(".materializer-*.tmp"))),0)
        # A killed process may leave an unrelated temp. Replay ignores it, never
        # interprets it as a finished artifact or deletes another writer's file.
        leftover = self.out/".materializer-killed.tmp"
        leftover.write_bytes(b"partial")
        result = self.build()
        self.assertEqual(result,self.build())
        self.assertEqual(leftover.read_bytes(),b"partial")

    def test_output_symlink_rejected(self):
        self.out.symlink_to(self.root)
        with self.assertRaisesRegex(ValueError,"output_symlink"):
            self.build()

    def test_corrupt_dsl(self):
        self.proposal["execution_contract"]["features"][0]["transforms"] = [{"op":"eval","code":"__import__('os')"}]
        with self.assertRaisesRegex(ValueError,"op_not_allowed"):
            self.build()
        self.assertFalse(self.out.exists())

    def test_unknown_candle_column(self):
        self.proposal["execution_contract"]["features"][0]["source"]["column"] = "liquidation_count"
        with self.assertRaisesRegex(ValueError,"source_column_not_available"):
            self.build()

    def test_zero_negative_float_bool_lags(self):
        for lag in (0,-1,1.5,True,"1"):
            with self.subTest(lag=lag):
                self.proposal["execution_contract"]["features"][0]["source"]["lag_buckets"] = lag
                with self.assertRaises(ValueError): self.build()

    def test_overwrite_ohlcv_signal_date_columns(self):
        for name in ("close","volume","enter_long","date","exit_tag"):
            with self.subTest(name=name):
                self.proposal["execution_contract"]["features"][0]["name"] = name
                self.proposal["execution_contract"]["signals"] = {"enter_long":{"op":"gt","feature":name,"value":0}}
                with self.assertRaisesRegex(ValueError,"overwrites_runtime_column"): self.build()

    def test_unknown_dsl_extra_fields(self):
        self.proposal["execution_contract"]["python_code"] = "bad"
        with self.assertRaisesRegex(ValueError,"dsl_unknown_field"): self.build()

    def test_missing_falsifiers(self):
        self.proposal["falsifiers"] = []
        with self.assertRaisesRegex(ValueError,"falsifiers_required"): self.build()

    def test_fill_sidecar_and_not_rejected(self):
        variants = [
            lambda d:d["runtime_inputs"].update(sidecar_fields=["oi"]),
            lambda d:d["runtime_inputs"].update(data_quality={"missing_value_policy":"ffill"}),
            lambda d:d["signals"].update(enter_long={"op":"not","arg":d["signals"]["enter_long"]}),
        ]
        for mutate in variants:
            self.proposal["execution_contract"] = inputs()[0]["execution_contract"]
            mutate(self.proposal["execution_contract"])
            with self.assertRaises(ValueError): self.build()

    def test_risk_startup_and_composed_window_bounds(self):
        variants = [lambda d:d["risk"].update(stoploss=-0.9),
            lambda d:d["risk"].update(minimal_roi={"0":-0.2}),
            lambda d:d.update(startup_candle_count=241),
            lambda d:d["features"][0].update(transforms=[{"op":"rolling_mean","window":240} ,{"op":"difference","periods":1}]),
            lambda d:d["features"][0].update(transforms=[{"op":"rolling_mean","window":24,"min_periods":1}])]
        for mutate in variants:
            self.proposal["execution_contract"] = inputs()[0]["execution_contract"]
            mutate(self.proposal["execution_contract"])
            with self.assertRaises(ValueError): self.build()

    def test_mark_informative_template_only(self):
        d = self.proposal["execution_contract"]
        d["runtime_inputs"] = {"informative_pairs":[{"timeframe":"1h","candle_type":"mark",
            "fmt":"mark_{column}","method_name":"populate_informative_mark"}], "informative_columns":["mark_close"]}
        d["features"][0]["source"].update(kind="informative",column="mark_close")
        self.build()
        d["runtime_inputs"]["informative_pairs"][0]["pair"] = "ETH/USDT:USDT"
        with self.assertRaisesRegex(ValueError,"informative_not_in_template"): self.build()

    def test_informative_method_override_rejected(self):
        d = self.proposal["execution_contract"]
        d["runtime_inputs"] = {"informative_pairs":[{"timeframe":"1h","candle_type":"mark",
            "fmt":"mark_{column}","method_name":"populate_indicators"}], "informative_columns":["mark_close"]}
        with self.assertRaisesRegex(ValueError,"informative_method_collision"): self.build()

    def test_wrong_worker_identity(self):
        self.policy["worker_identity"]["source_hash"] = "0"*64
        with self.assertRaisesRegex(ValueError,"worker_identity_mismatch"): self.build()

    def test_wrong_lineage(self):
        self.parent["semantic_lineage_sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError,"parent_identity_mismatch"): self.build()

    def test_proposal_cannot_replace_parent(self):
        self.proposal["parent_lineage"] = "different-parent"
        with self.assertRaisesRegex(ValueError,"proposal_parent_mismatch"): self.build()

    def test_bad_hash_and_metadata_mutation(self):
        for key in ("artifact_bundle","artifact_manifest","metadata_bundle","dsl_source","task","contract"):
            with self.subTest(key=key):
                before = self.template[key]["sha256"]
                self.template[key]["sha256"] = "0"*64
                with self.assertRaisesRegex(ValueError,"reference_hash"): self.build()
                self.template[key]["sha256"] = before

    def test_wrong_source_reference(self):
        self.proposal["source_refs"] = [{"component":"ohlcv","sha256":"f"*64}]
        with self.assertRaisesRegex(ValueError,"proposal_source_not_in_template"): self.build()

    def test_expiry_and_program_path(self):
        self.policy["expires_at"] = self.policy["created_at"]
        with self.assertRaisesRegex(ValueError,"allocation_expired"): self.build()
        self.policy["expires_at"] = "2026-09-20T20:00:00Z"
        self.policy["program_id"] = "../different-owner"
        with self.assertRaisesRegex(ValueError,"program_id"): self.build()

    def test_rebind_wrong_identity_and_future_duplicate_gap(self):
        result = self.build()
        p = self.load(result["task"])["params"]
        identity = p["research_input_artifact"]["research_identity"]
        raw = Path(self.template["artifact_bundle"]["path"]).read_bytes()
        manifest_raw = Path(self.template["artifact_manifest"]["path"]).read_bytes()
        wrong = {**identity,"pair":"ETH/USDT:USDT"}
        with self.assertRaisesRegex(ValueError,"identity_window_or_asset_mismatch"):
            rebind(raw,manifest_raw,sha(raw),wrong,p["candidate_id"],self.policy["created_at"])
        for mutation in ("future","duplicate","gap"):
            m = json.loads(manifest_raw)
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members = {n:archive.read(n) for n in archive.namelist()}
            component = m["components"][0]
            rows = json.loads(members[component["artifact_path"]])
            if mutation == "future": rows[-1][0] += component["expected_cadence_ms"]
            if mutation == "duplicate": rows[2][0] = rows[1][0]
            if mutation == "gap": rows.pop(2)
            body = canonical(rows)+b"\n"
            component.update(sha256=sha(body),byte_size=len(body))
            members[component["artifact_path"]] = body
            members["manifest.json"] = encoded(m)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf,"w") as archive:
                for n,b in members.items(): archive.writestr(n,b)
            bad = buf.getvalue()
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError,"source_grid_or_protected_boundary"):
                rebind(bad,members["manifest.json"],sha(bad),identity,p["candidate_id"],self.policy["created_at"])

    def test_nonhardcoded_name(self):
        self.policy["program_id"] = "unrelated-safe-program-42"
        self.proposal["mechanism"] = "Different descriptive economic relation"
        result = self.build()
        self.assertEqual(result["program_id"],"unrelated-safe-program-42")
        self.assertNotIn("throttle12",self.load(result["task"])["params"]["strategy_file_content"])

    def test_rebind_template_window_not_global_constant(self):
        # Synthetic small grid only: not an alternative market/economic input.
        result = self.build()
        p = self.load(result["task"])["params"]
        m = json.loads(Path(self.template["artifact_manifest"]["path"]).read_bytes())
        start,end = 1767225600000,1767398400000
        m["requested_window"].update(start_inclusive_ms=start,end_exclusive_ms=end,research_timerange="20260102-20260103")
        m["research_identity"]["timerange"] = "20260102-20260103"
        m["research_identity_sha256"] = digest(m["research_identity"])
        members = {}
        for c in m["components"]:
            times = list(range(start,end,c["expected_cadence_ms"]))
            body = encoded([[t,1,1,1,1,1] for t in times])
            c.update(sha256=sha(body),byte_size=len(body),row_count=len(times),first_timestamp_ms=times[0],last_timestamp_ms=times[-1])
            coverage = {"start_inclusive_ms":start,"end_exclusive_ms":end,
                "requested_window_start_ms":start,"requested_window_end_exclusive_ms":end,
                "first_timestamp_ms":times[0],"last_timestamp_ms":times[-1]}
            c["coverage"] = coverage
            m["actual_coverage"][c["component"]] = coverage
            c["quality"].update(row_count=len(times),expected_rows=len(times),first_timestamp_ms=times[0],last_timestamp_ms=times[-1])
            members[c["artifact_path"]] = body
        manifest_raw = encoded(m)
        members["manifest.json"] = manifest_raw
        buf = io.BytesIO()
        with zipfile.ZipFile(buf,"w") as archive:
            for name,body in members.items(): archive.writestr(name,body)
        raw = buf.getvalue()
        identity = {**p["research_input_artifact"]["research_identity"],"timerange":"20260102-20260103"}
        new,_,_ = rebind(raw,manifest_raw,sha(raw),identity,p["candidate_id"],self.policy["created_at"])
        self.assertEqual(json.loads(new)["requested_window"]["end_exclusive_ms"],end)

    def test_successor_rebases_on_previous_program_not_original_hypothesis(self):
        result = self.build()
        p = self.load(result["task"])["params"]
        self.args[1] = {key:pinned(self.out/result[key]["path"]) for key in
                       ("task","contract","artifact_manifest","artifact_bundle","metadata_bundle")}
        self.args[1]["metadata_registry"] = pinned(self.out/result["metadata_registry"]["path"])
        self.args[1]["dsl_source"] = self.template["dsl_source"]
        self.args[2] = copy.deepcopy(self.policy)
        self.args[2]["program_id"] = "fixture-next-result-driven-round"
        self.args[2]["created_at"] = "2026-09-19T21:00:00Z"
        self.args[3] = copy.deepcopy(self.parent)
        self.args[3]["parent_lineage"] = result["program_id"]
        self.args[3]["parent_candidate_ids"] = [p["candidate_id"]]
        self.proposal["parent_lineage"] = result["program_id"]
        self.proposal["execution_contract"]["features"][0]["transforms"][0]["periods"] = 6
        second = build_proposal_package(*self.args,self.root/"successor")
        next_task = json.loads((self.root/"successor"/second["task"]["path"]).read_bytes())
        self.assertEqual(next_task["params"]["parent_lineage"],result["program_id"])
        self.assertEqual(next_task["params"]["parent_candidate_ids"],[p["candidate_id"]])
        self.assertNotEqual(second["research_semantic_sha256"],result["research_semantic_sha256"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(MaterializerTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    evidence = {"schema_version":"materializer_builder_tests_v1", "tests":result.testsRun,
        "failures":len(result.failures), "errors":len(result.errors), "passed":result.wasSuccessful(),
        "test_cases":[case for case in unittest.defaultTestLoader.getTestCaseNames(MaterializerTests)],
        "scope":"local retained real template bytes + synthetic unadmitted proposal; no model or remote calls",
        "source_functions_exercised":["DSL validate/render", "research_identity_v7.attach_research_identity",
            "research_program_controller.validate_program/build_task/validate_registered_task",
            "safe_task_ingestion.validate_deterministic_validator_metadata_contract"],
        "production_dispatch":False, "economic_evidence":False, "independent_acceptance":False}
    (HERE/"test-results.json").write_bytes(encoded(evidence))
    raise SystemExit(not result.wasSuccessful())
