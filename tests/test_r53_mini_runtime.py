"""Core38 analysis gate contracts; synthetic originals, not native research."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE/'core/producer'),str(HERE/'producer')]
import supply_core as S
import analysis_gate_v1 as GATE


class AnalysisGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve();self.directory = self.root/"items/1";self.directory.mkdir(parents=True)
        self.result = {"item": "1", "strategy_class": "QFThinP1", "timerange": "20250601-20260228", "input_binding": {"frozen": True}, "attempt_id": "a"*32}
        self.config = self.root/"config.json";S.atomic(self.config,{"datadir":"/qf/data"})
        self.result["input_binding"]["config_sha256"] = S.file_hash(self.config)

    def stage(self, tag, text="", csv_bias="False"):
        argv = ["-m", "freqtrade", tag+"-analysis", "--config", str(self.config), "--datadir", "/qf/data", "--userdir", str(self.directory/"user_data"), "--strategy-path", str(self.root/"strategies"), "--strategy", self.result["strategy_class"], "--timeframe", "1h", "--timerange", self.result["timerange"]]
        artifacts = []
        if tag == "lookahead":
            path = self.directory/"lookahead.csv"
            path.write_text("filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\nqfthin_p1.py,QFThinP1,"+csv_bias+",21,0,0,\n")
            argv += ["--lookahead-analysis-exportfilename", str(path)]
            artifacts.append({"path": str(path), "bytes": path.stat().st_size, "sha256": S.file_hash(path)})
        invocation = {"argv": argv, "python": sys.executable, "input_binding": self.result["input_binding"], "attempt_id": self.result["attempt_id"]}
        binding = S.digest(invocation)
        run = {"exit_code": 0, "timed_out": False, "resource_stop": None, "artifacts": artifacts,
               "invocation_binding": binding, "attempt_id": self.result["attempt_id"]}
        for stream in ("stdout", "stderr"):
            path = self.directory/(tag+"."+stream+".txt");path.write_text(text if stream == "stderr" else "")
            run[stream+"_path"] = str(path);run[stream+"_sha256"] = S.file_hash(path)
        self.result[tag] = run
        S.atomic(self.directory/(tag+".execution.json"), {"status": "EXITED", "binding": binding, "invocation": invocation, "result": run})

    def good(self):
        self.stage("lookahead")
        self.stage("recursive", "No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.")

    def test_only_original_successful_both_analyses_pass(self):
        self.good();self.assertEqual(GATE.require_pass(self.root, self.result)["recursive"], "PASS")

    def test_skipped_or_failed_or_mixed_recursive_output_cannot_sign(self):
        with self.assertRaises(ValueError):GATE.require_pass(self.root, self.result)
        self.good();self.stage("lookahead", csv_bias="True")
        with self.assertRaisesRegex(ValueError, "lookahead_not_passed"):GATE.require_pass(self.root, self.result)
        self.good();self.stage("recursive", "No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\nRecursive Analysis")
        with self.assertRaisesRegex(ValueError, "recursive_not_passed"):GATE.require_pass(self.root, self.result)

    def test_cached_log_csv_or_attempt_changed_is_not_fresh_evidence(self):
        self.good();(self.directory/"lookahead.csv").write_text("cached adjacent result")
        with self.assertRaisesRegex(ValueError, "lookahead_csv_original"):GATE.require_pass(self.root, self.result)
        self.good();self.result["attempt_id"] = "new"
        with self.assertRaisesRegex(ValueError, "analysis_attempt_identity_required"):GATE.require_pass(self.root, self.result)

    def test_post_l1_analysis_sidecar_preserves_original_result_and_is_hash_bound(self):
        self.good()
        original = copy.deepcopy(self.result)
        original.update(lookahead={"status":"UNKNOWN"},recursive={"status":"UNKNOWN"})
        S.atomic(self.directory/"result.json",original)
        before = (self.directory/"result.json").read_bytes()
        sidecar = {"schema_version":1,"research_result_sha256":S.file_hash(self.directory/"result.json"),
                   "input_binding":original["input_binding"],"candidate_hash":original.get("candidate_hash"),
                   "attempt_id":original["attempt_id"],"lookahead":self.result["lookahead"],"recursive":self.result["recursive"]}
        S.atomic(self.directory/"strategy_analysis.json",sidecar)
        self.assertEqual(GATE.require_pass(self.root,original)["lookahead"],"PASS")
        self.assertEqual((self.directory/"result.json").read_bytes(),before)
        sidecar["research_result_sha256"]="0"*64
        S.atomic(self.directory/"strategy_analysis.json",sidecar)
        with self.assertRaisesRegex(ValueError,"strategy_analysis_original_binding"):
            GATE.require_pass(self.root,original)

    def test_invalid_item_refuses_before_any_path_or_read(self):
        for item in ("../x", "/tmp/x", "1/2", "", "0", "01", "1"*13, 1, True, None,
                     "²", "١", "\ud800", "1\x00"):
            result = dict(self.result, item=item)
            with self.subTest(item=repr(item)), \
                 patch.object(GATE, "Path", side_effect=AssertionError("item path reached")), \
                 patch.object(S, "load", side_effect=AssertionError("item read reached")), \
                 patch.object(S, "file_hash", side_effect=AssertionError("item hash reached")):
                with self.assertRaisesRegex(GATE.AnalysisEvidenceRequired, "analysis_item_identity_required"):
                    GATE.require_pass(self.root, result)

    def rebound(self, tag, change):
        receipt = S.load(self.directory/(tag+".execution.json"))
        change(receipt["invocation"])
        receipt["binding"] = S.digest(receipt["invocation"])
        receipt["result"]["invocation_binding"] = receipt["binding"]
        self.result[tag] = receipt["result"]
        S.atomic(self.directory/(tag+".execution.json"), receipt)

    def test_legal_hex_attempt_mismatch_is_not_fresh_evidence(self):
        for width in (32, 64):
            for tag in ("lookahead", "recursive"):
                with self.subTest(width=width, tag=tag):
                    self.result["attempt_id"] = "a"*width
                    self.good()
                    self.assertEqual(GATE.require_pass(self.root,self.result)["lookahead"],"PASS")
                    self.rebound(tag, lambda invocation: invocation.update(attempt_id="b"*width))
                    self.result[tag]["attempt_id"] = "b"*width
                    receipt = S.load(self.directory/(tag+".execution.json"))
                    receipt["result"] = self.result[tag]
                    S.atomic(self.directory/(tag+".execution.json"), receipt)
                    with self.assertRaisesRegex(GATE.AnalysisEvidenceRequired,"analysis_execution_evidence_required:"+tag):
                        GATE.require_pass(self.root,self.result)

    def test_alias_inline_and_duplicate_config_rejected_even_when_hash_bound(self):
        for tag in ("lookahead", "recursive"):
            for extra in (["-c", str(self.config)], ["--config="+str(self.config)],
                          ["--config", str(self.config)], ["--config=/different/frozen.json"]):
                with self.subTest(tag=tag, extra=extra):
                    self.good()
                    self.rebound(tag, lambda invocation: invocation["argv"].extend(extra))
                    with self.assertRaisesRegex(GATE.AnalysisEvidenceRequired,"analysis_canonical_argv_required:"+tag):
                        GATE.require_pass(self.root,self.result)

if __name__=="__main__":unittest.main(verbosity=2)
