"""Bounded offline tests against exact v6 artifacts; publication only in owned temp roots."""
import contextlib
import ast
import copy
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
from datetime import datetime, timezone
import unittest
from unittest.mock import patch
import zipfile

import build_v7 as builder

HERE = Path(__file__).resolve().parent
PROOF_ROOT = HERE.parents[3] / "economic-audit/funding-provenance"
CREATED = "2026-09-09T12:40:00Z"
WORKER = {"version":"1.1.23.108","package_hash":"a"*64,"source_hash":"b"*64,"manifest_identity_hash":"c"*64}


def inventory(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def native_apis(root):
    ns = builder.pure_api(root,"research_artifact_revision_producer",("read_json","atomic_json","append_once"))
    ns.update(os=os,fcntl=fcntl,LOCK_PATH=root/"native-locks/artifact.lock",
        PUBLICATION_STATE=root/"14_ledgers/research_artifact_publication_state.json",
        PUBLICATION_LEDGER=root/"14_ledgers/research_artifact_publication_ledger.jsonl")
    ms = builder.pure_api(root,"deterministic_validator_metadata_artifact_producer",
        ("read_json","atomic_bytes","atomic_json","append_once","load_contract_registry"))
    ms.update(os=os,fcntl=fcntl,LOCK_PATH=root/"native-locks/metadata.lock",
        CONTRACT_REGISTRY=root/"11_packages/deterministic_validator_metadata_contract_registry_v1.json",
        PUBLICATION_LEDGER=root/"14_ledgers/deterministic_validator_metadata_publication_ledger.jsonl")
    return SimpleNamespace(**ns),SimpleNamespace(**ms)


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE,prefix="offline-builder-test-")
        self.home = Path(self.tmp.name)
        self.root = self.home/"root"
        shutil.copytree(HERE/"fixture_root",self.root)
        self.worker = self.home/"worker-SYNTHETIC-NOT-A-RELEASE.json"
        self.worker.write_bytes(builder.encoded(WORKER))
        self.proof = HERE/"input-proof-pins.json"
        self.worker_sha = builder.sha(self.worker.read_bytes())
        self.proof_sha = builder.sha(self.proof.read_bytes())

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self, **overrides):
        values = dict(root=self.root,worker_path=self.worker,worker_sha=self.worker_sha,
            proof_path=self.proof,proof_sha=self.proof_sha,proof_root=PROOF_ROOT,created_at=CREATED)
        values.update(overrides)
        return builder.prepare(**values)

    def args(self):
        return ["--root",str(self.root),"--worker-identity",str(self.worker),
            "--worker-identity-sha256",self.worker_sha,"--input-proof",str(self.proof),
            "--input-proof-sha256",self.proof_sha,"--proof-root",str(PROOF_ROOT),"--created-at",CREATED]

    def test_default_plan_no_files_no_api_import_or_network(self):
        before = inventory(self.home)
        with patch("socket.socket.connect",side_effect=AssertionError("network forbidden")), \
                patch("importlib.import_module",side_effect=AssertionError("API import during plan")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(builder.main(self.args()),0)
        self.assertEqual(before,inventory(self.home))
        self.assertEqual(json.loads(output.getvalue())["status"],"PLAN_ONLY")

    def test_explicit_plan_single_json_stdout(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            builder.main(self.args()+["--plan"])
        self.assertIs(json.loads(output.getvalue())["writes"],False)

    def test_deterministic_fixed_timestamp(self):
        self.assertEqual(self.prepare()["files"],self.prepare()["files"])

    def test_only_one_baseline_no_old_dependency_or_retry(self):
        p = self.prepare()["program"]
        self.assertEqual(len(p["trials"]),1)
        self.assertEqual(p["trials"][0]["trial_id"],"baseline")
        self.assertEqual(p["trials"][0]["depends_on"],[])
        self.assertEqual(p["budget"]["max_executions"],1)
        self.assertNotIn("transport_retry_policy",p)
        self.assertNotIn("engineering_predecessors",p)
        self.assertEqual(p["continuation_lineage"]["old_attempts_charged"],3)
        self.assertEqual(p["continuation_lineage"]["lineage_max_attempts"],6)

    def test_all_costs_and_execution_params_preserved(self):
        plan = self.prepare()
        old = json.loads((self.root/builder.BASE/builder.OLD/"baseline.task.json").read_text())
        permitted = {"candidate_id","strategy_artifact_id","strategy_contract_sha256","candidate_contract_path",
            "knowledge_cutoff","deterministic_validator_metadata","execution_contract_sha256","research_input_artifact",
            "data_fingerprint","require_cashflow_worker_identity","cashflow_evidence_contract"}
        for key,value in old["params"].items():
            if key not in permitted:
                self.assertEqual(plan["task"]["params"][key],value,key)
        changed_contract = copy.deepcopy(plan["task"]["params"]["cashflow_evidence_contract"])
        changed_contract["preregistered_stress"]["registration_id"] = old["params"]["cashflow_evidence_contract"]["preregistered_stress"]["registration_id"]
        self.assertEqual(changed_contract,old["params"]["cashflow_evidence_contract"])

    def test_strategy_bytes_and_semantic_identity_unchanged(self):
        plan = self.prepare()
        parent = json.loads((self.root/builder.BASE/builder.OLD/"program.json").read_text())
        old = next(t for t in parent["trials"] if t["trial_id"]=="baseline")
        self.assertEqual(plan["program"]["trials"][0]["research_identity"],old["research_identity"])
        self.assertEqual(builder.sha(plan["task"]["params"]["strategy_file_content"].encode()),builder.STRATEGY_SHA)
        self.assertIs(plan["program"]["trials"][0]["independent_mechanism_increment"],False)
        self.assertEqual(plan["program"]["sample_class"],"DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS")

    def test_new_task_contract_cutoff_and_worker_identity(self):
        plan = self.prepare()
        task = plan["task"]
        self.assertEqual(task["task_id"],"root-ascent-20260909-v7-baseline-001")
        self.assertEqual(task["require_worker_version"],"V1.1.23.108")
        self.assertEqual(task["params"]["require_cashflow_worker_identity"],WORKER)
        self.assertEqual(task["params"]["knowledge_cutoff"],CREATED)
        self.assertEqual(plan["program"]["created_at"],CREATED)
        self.assertNotIn("execution_runtime_revision",task["params"])

    def test_native_conformance_flag_and_capability_are_mandatory_fresh_additions(self):
        plan = self.prepare()
        old = json.loads((self.root/builder.BASE/builder.OLD/"baseline.task.json").read_text())
        self.assertNotIn("require_native_execution_contract_v1",old["params"])
        self.assertIs(plan["task"]["params"]["require_native_execution_contract_v1"],True)
        capability = "freqtrade_native_execution_conformance_v1123_108"
        self.assertNotIn(capability,old["required_capabilities"])
        self.assertEqual(plan["task"]["required_capabilities"],old["required_capabilities"]+[capability])
        self.assertEqual(set(plan["task"]["params"])-set(old["params"]),{"require_native_execution_contract_v1"})
        self.assertEqual(plan["task"]["params"]["strategy_file_content"],old["params"]["strategy_file_content"])

    def test_new_manifest_exact_original_input_members(self):
        plan = self.prepare()
        old = json.loads((self.root/builder.BASE/builder.OLD/"baseline.task.json").read_text())["params"]["research_input_artifact"]
        old_manifest, old_members = builder.verify_members(self.root,old)
        new = plan["publication"]
        self.assertNotEqual(new["manifest_sha256"],old["manifest_sha256"])
        self.assertNotEqual(new["bundle_sha256"],old["bundle_sha256"])
        archive = plan["files"][Path("11_packages/research_artifacts")/new["bundle_filename"]]
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            for path,raw in old_members.items():
                self.assertEqual(bundle.read(path),raw)
            new_manifest = json.loads(bundle.read("manifest.json"))
        self.assertEqual(new_manifest["components"],old_manifest["components"])
        self.assertEqual(new_manifest["research_identity"],new["research_identity"])

    def test_invalid_proof_no_write(self):
        before = inventory(self.root)
        with self.assertRaisesRegex(ValueError,"input_pin_mismatch"):
            self.prepare(proof_sha="0"*64)
        self.assertEqual(before,inventory(self.root))

    def test_unapproved_input_refused(self):
        data = json.loads(self.proof.read_text())
        data["approved_for_prospective_control"] = False
        p = self.home/"unapproved.json"
        p.write_bytes(builder.encoded(data))
        with self.assertRaisesRegex(ValueError,"approved_input_proof_required"):
            self.prepare(proof_path=p,proof_sha=builder.sha(p.read_bytes()))

    def test_backdated_cutoff_refused(self):
        with self.assertRaisesRegex(ValueError,"prospective_cutoff_precedes_input_approval"):
            self.prepare(created_at="2026-09-09T05:50:00Z")

    def test_wrong_worker_pin_refused(self):
        with self.assertRaisesRegex(ValueError,"input_pin_mismatch"):
            self.prepare(worker_sha="0"*64)

    def test_old107_cannot_silently_be_used(self):
        value = dict(WORKER,version="1.1.23.107")
        self.worker.write_bytes(builder.encoded(value))
        with self.assertRaisesRegex(ValueError,"explicit_108_or_newer_worker_required"):
            self.prepare(worker_sha=builder.sha(self.worker.read_bytes()))

    def test_corrupt_v6_input_refused(self):
        path = self.root/builder.BASE/builder.OLD/"baseline.task.json"
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"input_pin_mismatch"):
            self.prepare()

    def test_no_program_activation_reference(self):
        plan = self.prepare()
        self.assertTrue(all(not str(p).startswith(("09_configs/","14_ledgers/tasks","03_evidence/")) for p in plan["files"]))
        ref = next(json.loads(v) for p,v in plan["files"].items() if p.name=="program_reference.json")
        self.assertNotIn("enabled",ref)
        self.assertEqual(ref["activation"],"NOT_ENABLED")

    def test_cli_publish_rejects_nonhub_root_without_writes(self):
        before = inventory(self.root)
        with self.assertRaisesRegex(ValueError,"main_publish_requires_exact_hub_root"):
            builder.main(self.args()+["--publish"])
        self.assertEqual(before,inventory(self.root))

    def test_native_api_publication_is_idempotent_and_preserves_v6(self):
        plan = self.prepare()
        old_dir = self.root/builder.BASE/builder.OLD
        before = inventory(old_dir)
        native,meta = native_apis(self.root)
        receipt = builder.publish_candidate(plan,native,meta)
        after = inventory(self.root)
        self.assertEqual(builder.publish_candidate(self.prepare(),native,meta),receipt)
        self.assertEqual(inventory(self.root),after)
        self.assertEqual(inventory(old_dir),before)
        self.assertIs(receipt["registry_enable"],False)
        self.assertIs(receipt["task_enqueue"],False)
        self.assertEqual(len(native.PUBLICATION_LEDGER.read_text().splitlines()),1)

    def test_changed_plan_collision_does_not_mutate_published_files(self):
        native,meta = native_apis(self.root)
        builder.publish_candidate(self.prepare(),native,meta)
        before = inventory(self.root)
        changed = self.prepare(created_at="2026-09-09T12:41:00Z")
        with self.assertRaisesRegex(ValueError,"immutable_candidate_collision"):
            builder.publish_candidate(changed,native,meta)
        self.assertEqual(inventory(self.root),before)

    def test_preimage_race_refused_before_publication(self):
        plan = self.prepare()
        path = self.root/builder.BASE/builder.OLD/"baseline.task.json"
        path.write_bytes(path.read_bytes()+b" ")
        native,meta = native_apis(self.root)
        with self.assertRaisesRegex(ValueError,"input_pin_mismatch"):
            builder.publish_candidate(plan,native,meta)
        self.assertFalse((self.root/builder.BASE/builder.NEW).exists())

    def test_no_live_module_outcome_reader_in_publication_surface(self):
        source = (HERE/"build_v7.py").read_text()
        for forbidden in ("ensure_contracts(","worker_runtime_evidence(","read_tasks(","enqueue(","fetch_json("):
            self.assertNotIn(forbidden,source)

    def test_published_fixture_loads_via_existing_controller_builder(self):
        plan = self.prepare()
        builder.publish_candidate(plan,*native_apis(self.root))
        path = HERE.parent/"source/candidate/research_program_controller.py"
        names = {"digest","file_sha","load","timestamp","resolve","validate_program","build_task"}
        nodes = [n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]
        ns = dict(hashlib=hashlib,json=json,datetime=datetime,timezone=timezone,ROOT=self.root,
            SCHEMA="governed_research_program_v1",KINDS={"MECHANISM","MECHANISM_IMPROVEMENT","EVALUATOR_CALIBRATION","REPLICATION","BASELINE"},
            apply_runtime_successor=lambda task,program,root:task)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),"exec"),ns)
        ns["validate_program"](plan["program"],builder.stamp(CREATED))
        trial = plan["program"]["trials"][0]
        task = ns["build_task"](plan["program"],{"trial":trial,"research_semantic_sha256":builder.digest(trial["research_identity"])},self.root)
        self.assertEqual(task["params"]["research_program_id"],builder.NEW)
        self.assertEqual(task["params"]["research_semantic_sha256"],plan["summary"]["research_semantic_sha256"])
        self.assertIs(task["params"]["independent_mechanism_increment"],False)
        self.assertIs(task["params"]["require_native_execution_contract_v1"],True)
        self.assertIn("freqtrade_native_execution_conformance_v1123_108",task["required_capabilities"])

    def test_recovery_after_metadata_registry_commit_repairs_receipt(self):
        plan = self.prepare()
        native,meta = native_apis(self.root)
        original = meta.append_once
        meta.append_once = lambda *args: (_ for _ in ()).throw(RuntimeError("synthetic_interruption"))
        with self.assertRaisesRegex(RuntimeError,"synthetic_interruption"):
            builder.publish_candidate(plan,native,meta)
        self.assertFalse((self.root/builder.BASE/builder.NEW/"program.json").exists())
        meta.append_once = original
        builder.publish_candidate(self.prepare(),native,meta)
        self.assertTrue(meta.PUBLICATION_LEDGER.exists())
        self.assertEqual(len(meta.PUBLICATION_LEDGER.read_text().splitlines()),1)

    def test_unrelated_native_publication_state_preserved(self):
        plan = self.prepare()
        native,meta = native_apis(self.root)
        previous = {"schema_version":"research_artifact_publication_state_v1","unrelated_marker":42,
                    "bindings":{"existing":{"latest":{"opaque":"retained"},"published":True}}}
        native.atomic_json(native.PUBLICATION_STATE,previous)
        builder.publish_candidate(plan,native,meta)
        after = json.loads(native.PUBLICATION_STATE.read_text())
        self.assertEqual(after["bindings"]["existing"],previous["bindings"]["existing"])
        self.assertEqual(after["unrelated_marker"],42)

    def test_symlink_input_refused(self):
        path = self.home/"worker-link.json"
        path.symlink_to(self.worker)
        with self.assertRaisesRegex(ValueError,"regular_file_without_symlink_required"):
            self.prepare(worker_path=path)


if __name__ == "__main__":
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BuilderTests))
    print(output.getvalue())
    (HERE/"TEST_RESULTS.json").write_bytes(builder.encoded({"status":"PASS" if result.wasSuccessful() else "FAIL",
        "tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),"output":output.getvalue(),
        "scope":"Synthetic Worker108 identity, exact public frozen v6 inputs, native API primitives, owned local temp publication only; no deployment/engine/canonical acceptance"}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
