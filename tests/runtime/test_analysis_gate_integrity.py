"""Synthetic gate counterexamples; no native analysis or qualification claims."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"core/producer"), str(ROOT/"producer"), str(ROOT/"tests")]
import supply_core as S
import analysis_gate_v1 as G
import continuing_plan as C
import loop as L
import test_r41_continuing_plan as continuing_fixture


class GateIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.directory = self.root/"items/1"; self.directory.mkdir(parents=True)
        self.config = self.root/"config.json"
        S.atomic(self.config, {"datadir": str(self.root/"data"), "timeframe": "1h"})
        self.result = {"item": "1", "strategy_class": "QFThinP1", "timerange": "20250601-20260228",
            "input_binding": {"config_sha256": S.file_hash(self.config)}, "attempt_id": "a"*32}
        self.make_stage("lookahead"); self.make_stage("recursive")

    def argv(self, tag):
        args = ["-m", "freqtrade", tag+"-analysis", "--config", str(self.config),
            "--datadir", str(self.root/"data"), "--userdir", str(self.directory/"user_data"),
            "--strategy-path", str(self.root/"strategies"), "--strategy", "QFThinP1",
            "--timeframe", "1h", "--timerange", self.result["timerange"]]
        if tag == "lookahead": args += ["--lookahead-analysis-exportfilename", str(self.directory/"lookahead.csv")]
        return args

    def make_stage(self, tag, argv=None):
        artifacts = []
        if tag == "lookahead":
            p = self.directory/"lookahead.csv"
            p.write_text("strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\nQFThinP1,False,21,0,0,\n")
            artifacts = [{"path": str(p), "bytes": p.stat().st_size, "sha256": S.file_hash(p)}]
        invocation = {"argv": self.argv(tag) if argv is None else argv,
            "input_binding": self.result["input_binding"], "attempt_id": self.result.get("attempt_id")}
        binding = S.digest(invocation)
        run = {"exit_code": 0, "timed_out": False, "resource_stop": None, "invocation_binding": binding,
            "attempt_id": self.result.get("attempt_id"), "artifacts": artifacts}
        for stream in ("stdout", "stderr"):
            p = self.directory/(tag+"."+stream+".txt")
            p.write_text("No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\n" if tag == "recursive" and stream == "stdout" else "")
            run[stream+"_path"] = str(p); run[stream+"_sha256"] = S.file_hash(p)
        self.result[tag] = run
        S.atomic(self.directory/(tag+".execution.json"), {"status": "EXITED", "binding": binding, "invocation": invocation, "result": run})

    def test_non_dict_result_is_typed_before_deepcopy_paths_or_reads(self):
        class HostileDict(dict):
            def __deepcopy__(self, memo):
                raise AssertionError("nonexact dict must not be copied")
        for value in (None, [], False, True, 0, "result", (), HostileDict()):
            for entry in (G.require_pass, G._require_pass):
                with self.subTest(kind=type(value).__name__, entry=entry.__name__), \
                     patch.object(G, "deepcopy", side_effect=AssertionError("copy reached")), \
                     patch.object(G, "Path", side_effect=AssertionError("path reached")), \
                     patch.object(S, "load", side_effect=AssertionError("read reached")), \
                     patch.object(S, "file_hash", side_effect=AssertionError("hash reached")):
                    with self.assertRaisesRegex(G.AnalysisEvidenceRequired, "analysis_result_identity_required"):
                        entry(self.root, value)

    def full_package_fixture(self):
        import test_windows_supply_core as fixture
        case = fixture.CoreTests("runTest")
        case.setUp()
        self.addCleanup(case.doCleanups)
        # The existing fixture owns a TemporaryDirectory and explicit teardown.
        self.addCleanup(case.tearDown)
        job, result = case.make_result()
        fixture.synthetic_analysis_contract(case.root,result)
        fixture.put(case.root/'items'/job['item']/'result.json',result)
        return fixture, case, job, result

    def test_missing_analysis_is_before_key_sign_and_new_package_creation(self):
        import pack_new as P
        fixture, case, job, result = self.full_package_fixture()
        root = case.root
        (root/'items'/job['item']/'recursive.execution.json').unlink()
        original = (root/'items'/job['item']/'result.json').read_bytes()
        read = Path.read_bytes
        key_reads = []
        def checked_read(path):
            if path == root/'handoff/keys/producer_ed25519.pem':
                key_reads.append(str(path))
                raise AssertionError("signing key read before gate")
            return read(path)
        with patch.object(Path, 'read_bytes', checked_read), \
             patch.object(P.tempfile, 'mkdtemp', side_effect=AssertionError('stage before gate')):
            with self.assertRaisesRegex(G.AnalysisEvidenceRequired, 'analysis_execution_evidence_required'):
                P.package(root, job['item'], job['param_id'], None)
        self.assertEqual(key_reads, [])
        self.assertEqual((root/'items'/job['item']/'result.json').read_bytes(), original)
        self.assertFalse(list((root/'packages').glob('*')))
        self.assertFalse((root/'outbox').exists())

    def test_data_changed_between_resolves_rejects_before_key_or_package(self):
        import input_versions as I
        import pack_new as P
        fixture, case, job, result = self.full_package_fixture()
        root = case.root
        resolve = I.resolve
        seen = []
        def changed_after_first(root, row):
            context = resolve(root, row)
            seen.append(context['data_sha256'])
            if len(seen) == 1:
                (root/'data/futures'/S.DATA_NAMES[0]).write_bytes(b'[1]')
            return context
        read = Path.read_bytes
        def no_key(path):
            if path == root/'handoff/keys/producer_ed25519.pem':
                raise AssertionError('changed data must precede key')
            return read(path)
        with patch.object(I, 'resolve', side_effect=changed_after_first), \
             patch.object(Path, 'read_bytes', no_key), \
             patch.object(P.tempfile, 'mkdtemp', side_effect=AssertionError('stage before data recheck')):
            with self.assertRaisesRegex(ValueError, 'research_data_changed_since_execution'):
                P.package(root, job['item'], job['param_id'], None)
        self.assertEqual(len(seen), 2)
        self.assertNotEqual(seen[0], seen[1])
        self.assertFalse(list((root/'packages').glob('*')))
        self.assertFalse((root/'outbox').exists())

    def test_fixed_legacy_unknown_signed_bytes_recover_without_requalification(self):
        import importlib
        import json
        import pack_new as P
        import r53_fixed_science_fixture as fixed
        fixture, case, job, result = self.full_package_fixture()
        root = case.root
        # Execute only the already frozen published R51 contract in a private
        # synthetic unit tree. This is not a real producer package or E1 proof.
        with fixed.scientific_import_scope():
            # The native flat producer uses its own frozen core contract, not
            # the separate shared producer/contract_v1 (which has no RFC helper).
            # Bind only that original published module inside this test scope.
            contract_path = fixed.root()/'core/producer/contract_v1.py'
            spec = importlib.util.spec_from_file_location('qf_fixed_native_contract', contract_path)
            native_contract = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(native_contract)
            sys.modules['contract_v1'] = native_contract
            old_pack = importlib.import_module('pack_new')
            self.assertTrue(Path(old_pack.__file__).resolve().is_relative_to(fixed.root()))
            receipt = old_pack.package(root, job['item'], job['param_id'], fixture.FakeSigner())
        archive = Path(receipt['zip'])
        package = archive.with_suffix('')
        preserved = {p: p.read_bytes() for p in package.iterdir()}
        original_zip = archive.read_bytes()
        self.assertEqual(json.loads((package/'evidence.json').read_bytes())['lookahead'], 'UNKNOWN')
        with patch.object(G, 'require_pass', side_effect=AssertionError('old bytes must not requalify')), \
             patch.object(P, 'build_files', side_effect=AssertionError('old bytes must not rebuild')):
            recovered = P.package(root, job['item'], job['param_id'], None)
        self.assertEqual(recovered, receipt)
        self.assertEqual(archive.read_bytes(), original_zip)
        self.assertEqual({p: p.read_bytes() for p in preserved}, preserved)
        records = [json.loads(line) for line in (root/'records/qfthin_research.jsonl').read_text().splitlines()]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['lookahead'], 'UNKNOWN')
        self.assertEqual(records[0]['recursive'], 'UNKNOWN')
        self.assertEqual(records[0]['economic_qualification'], 'UNKNOWN')
        moved = package.with_name(package.name+'.preserved-original')
        package.rename(moved)
        try:
            with self.assertRaisesRegex(ValueError, 'existing_package_original_requires_reconciliation'):
                P.package(root, job['item'], job['param_id'], None)
        finally:
            moved.rename(package)
        self.assertEqual(archive.read_bytes(), original_zip)

    def test_canonical_same_attempt_originals_pass(self):
        self.assertEqual(G.require_pass(self.root, self.result)["lookahead"], "PASS")

    def test_alias_override_and_extra_argument_rejected_even_if_receipt_bound(self):
        for extra in (["-c", "override.json"], ["-s", "Other"], ["--strat", "Other"],
                      ["--strategy=Other"], ["-d", "/other"], ["--data-dir", "/other"],
                      ["--timerange=20200101-20200102"], ["--fee", "0"]):
            for tag in ("lookahead", "recursive"):
                with self.subTest(tag=tag, extra=extra):
                    self.make_stage(tag, self.argv(tag)+extra)
                    with self.assertRaisesRegex(ValueError, "analysis_canonical_argv_required"):
                        G.require_pass(self.root, self.result)
                    self.make_stage(tag)

    def test_missing_none_empty_invalid_attempt_never_authorizes_signing(self):
        for attempt in (None, "", "wrong", "a"*31, "g"*32):
            with self.subTest(attempt=attempt):
                self.result["attempt_id"] = attempt
                self.make_stage("lookahead"); self.make_stage("recursive")
                with self.assertRaisesRegex(ValueError, "analysis_attempt_identity_required"):
                    G.require_pass(self.root, self.result)
        self.result.pop("attempt_id")
        self.make_stage("lookahead"); self.make_stage("recursive")
        with self.assertRaisesRegex(ValueError, "analysis_attempt_identity_required"):
            G.require_pass(self.root, self.result)

    def test_run_attempt_must_match_receipt_and_result(self):
        self.result["recursive"].pop("attempt_id")
        receipt = S.load(self.directory/"recursive.execution.json")
        receipt["result"] = self.result["recursive"]
        S.atomic(self.directory/"recursive.execution.json", receipt)
        with self.assertRaisesRegex(ValueError, "analysis_execution_evidence_required"):
            G.require_pass(self.root, self.result)

    def test_missing_attempt_sidecar_cannot_restore_authority(self):
        self.result["attempt_id"] = None
        self.make_stage("lookahead"); self.make_stage("recursive")
        S.atomic(self.directory/"result.json", self.result)
        S.atomic(self.directory/"strategy_analysis.json", {"schema_version": 1,
            "research_result_sha256": S.file_hash(self.directory/"result.json"),
            "input_binding": self.result["input_binding"], "candidate_hash": None,
            "attempt_id": None, "lookahead": self.result["lookahead"], "recursive": self.result["recursive"]})
        with self.assertRaisesRegex(ValueError, "analysis_attempt_identity_required"):
            G.require_pass(self.root, self.result)

    def test_new_signed_package_record_uses_immutable_gate_evidence(self):
        # Isolate record projection: files/signature are a synthetic fixture,
        # never a package for a real candidate or a qualification claim.
        import json
        import input_versions as I
        import pack_new as P
        result = copy.deepcopy(self.result)
        result.update(param_id="P1", stage="IS", main={"metrics": {}, "exit_code": 0},
                      cost2x={"metrics": {}}, walk_forward=[], candidate_hash="b"*64)
        result["input_binding"].update(data_sha256={"data": "c"*64})
        rules = {"keep_rules": {}}
        result["input_binding"]["evaluation_sha256"] = S.digest(rules)
        # Rebind synthetic stage originals to this exact frozen result input.
        self.result = result
        self.make_stage("lookahead"); self.make_stage("recursive")
        S.atomic(self.directory/"result.json", self.result)
        S.atomic(self.root/"handoff/HANDOFF.json", {"producer_id": "synthetic"})
        context = {"rules": rules, "data_sha256": result["input_binding"]["data_sha256"],
                   "config_path": self.config, "input_version": None}
        files = {"strategy.py": b"# synthetic record-only fixture\n", "params.json": b"{}",
                 "config_fragment.json": b"{}", "evidence.json": b'{"lookahead":"PASS","recursive":"PASS"}'}
        class SyntheticSigner:
            def sign(self, _body): return b"x"*64
        with patch.object(P, "validate_result"), patch.object(I, "resolve", return_value=context), \
             patch.object(P, "build_files", return_value=files):
            P.package(self.root, "1", "P1", SyntheticSigner())
        rows = [json.loads(line) for line in (self.root/"records/qfthin_research.jsonl").read_text().splitlines()]
        self.assertEqual(rows[0]["lookahead"], "PASS")
        self.assertEqual(rows[0]["recursive"], "PASS")
        self.assertEqual(rows[0]["economic_qualification"], "UNKNOWN")
        # Recovery reuses immutable bytes and the recorded original analysis.
        package = next((self.root/"packages").glob("*.zip"))
        frozen_archive = package.read_bytes()
        with patch.object(P, "validate_result"), patch.object(I, "resolve", return_value=context), \
             patch.object(G, "require_pass", side_effect=AssertionError("old package must not requalify")), \
             patch.object(P, "build_files", side_effect=AssertionError("old package must not rebuild")):
            P.package(self.root, "1", "P1", None)
        self.assertEqual(package.read_bytes(), frozen_archive)
        self.assertEqual(len((self.root/"records/qfthin_research.jsonl").read_text().splitlines()), 1)

    def test_strict_gate_rejects_virtual_wallet_config_for_either_stage(self):
        # This is a synthetic negative boundary, not an E1 execution or a
        # candidate-equivalence approval. Default Gate still needs original SHA.
        config = S.load(self.config)
        config["available_capital"] = 1000
        S.atomic(self.config, config)
        self.result["input_binding"]["config_sha256"] = S.file_hash(self.config)
        derived = dict(config)
        del derived["available_capital"]
        path = self.directory/"lookahead.virtual-wallet.v1.config.json"
        S.atomic(path, derived)
        for tag in ("lookahead", "recursive"):
            with self.subTest(tag=tag):
                self.make_stage("lookahead"); self.make_stage("recursive")
                argv = self.argv(tag)
                argv[4] = str(path)
                self.make_stage(tag, argv)
                with self.assertRaisesRegex(G.AnalysisEvidenceRequired, "analysis_config_data_binding"):
                    G.require_pass(self.root, self.result)
                self.assertEqual(S.load(self.config)["available_capital"], 1000)

    def test_uninstalled_candidate_sidecar_has_no_strict_gate_authority(self):
        self.result["lookahead"] = {"status": "UNKNOWN"}
        self.result["recursive"] = {"status": "UNKNOWN"}
        S.atomic(self.directory/"analysis.virtual-wallet.v1.candidate.json", {
            "kind": "UNENABLED_CANDIDATE_ONLY", "claimed_lookahead": "PASS", "claimed_recursive": "PASS"})
        with self.assertRaisesRegex(G.AnalysisEvidenceRequired, "analysis_execution_evidence_required"):
            G.require_pass(self.root, self.result)

    def test_analysis_wait_is_not_pack_error_and_does_not_retry(self):
        job = {"status": "RESULT_READY", "item": "1", "param_id": "P1", "candidate_hash": "b"*64}
        updates = []
        def update(_root, _key, **kw): updates.append(kw); job.update(kw)
        def denied(*_args): raise G.AnalysisEvidenceRequired("analysis_attempt_identity_required")
        with patch.object(S, "jobs", side_effect=lambda _root: [copy.deepcopy(job)]), \
             patch.object(S, "update_job", side_effect=update):
            self.assertEqual(L.iteration(self.root, package_fn=denied), "PROGRESS")
            self.assertEqual(job["status"], "WAIT_ANALYSIS_EVIDENCE")
            self.assertEqual(job["analysis_wait_reason"], "analysis_attempt_identity_required")
            with patch.object(S, "control", return_value={"pause_new": True}), patch.object(S, "observe"), \
                 patch.object(L, "guardrails", side_effect=AssertionError("paused")):
                self.assertEqual(L.iteration(self.root, package_fn=lambda *_: self.fail("must not repackage wait")), "WAIT_PAUSE")
        self.assertEqual(len(updates), 1)
        self.assertNotIn("next_pack_attempt_epoch", updates[0])
        self.assertNotEqual(job["status"], "PACKAGED")


class WaitScheduling(unittest.TestCase):
    # Reuse the existing realistic frozen-plan fixture without duplicating tests.
    setUp = continuing_fixture.ContinuingPlanTests.setUp
    options = continuing_fixture.ContinuingPlanTests.options
    attempt = continuing_fixture.ContinuingPlanTests.attempt
    def test_wait_analysis_can_close_research_schedule_without_qualification(self):
        specs = self.options()[0]
        for spec in specs: self.attempt(spec, "WAIT_ANALYSIS_EVIDENCE")
        old = self.state["continuing_research"]["plan_id"]
        self.assertEqual(len(self.options()[0]), 12)
        self.assertNotEqual(self.state["continuing_research"]["plan_id"], old)
        self.assertTrue(all(j["status"] == "WAIT_ANALYSIS_EVIDENCE" for j in self.state["supply"]["jobs"]))


if __name__ == "__main__":
    suite = unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(GateIntegrity))
    suite.addTest(WaitScheduling("test_wait_analysis_can_close_research_schedule_without_qualification"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
