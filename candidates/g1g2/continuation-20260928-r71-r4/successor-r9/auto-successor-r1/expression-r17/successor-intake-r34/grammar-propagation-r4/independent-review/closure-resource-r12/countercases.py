"""Read-only structural countercases for the R12 bounded review candidate."""

import ast
import hashlib
import json
from pathlib import Path
import unittest


GRAMMAR = Path(__file__).resolve().parents[2]
INTAKE = GRAMMAR.parent
AUTO = INTAKE.parents[2]
DRIVER = GRAMMAR / "closure-r12/scoped_review_r12.py"
CONSUMER = GRAMMAR / "closure-r12/consume_review_r12.py"
UPPER = INTAKE / "receiver-freeze/active-config.preimage.json"
PRIOR = GRAMMAR / (
    "independent-review/r7-postdeploy/snapshot/opt/quant-fabric/"
    "09_configs/research_settlement_receiver_state/resource-revisions/"
    "successor11-terminal-r7-20261001/revision.json"
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def function(path, name):
    source = path.read_text()
    tree = ast.parse(source, filename=str(path))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(source, node)


class BoundedReviewCountercases(unittest.TestCase):
    def test_reviewed_candidate_identity(self):
        self.assertEqual(digest(DRIVER), "5f479f8c2bceb7eacf1429fdcbb8bbb659bb5b9d3e5d0a6b9cc38efe4d8d6a4f")
        self.assertEqual(digest(CONSUMER), "dc5f29b8cedb907bd61c64e240b7368c0e1bb8f9c21210df689696257e7a1292")

    def test_original_pins_and_expiry(self):
        self.assertEqual(digest(UPPER), "a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e")
        self.assertEqual(digest(PRIOR), "ffe152ce203c9dc56c977b8a9bbf1f0c19cc7d7d45bc5f4c583290e0fc31ce8d")
        upper = json.loads(UPPER.read_text())
        prior = json.loads(PRIOR.read_text())
        self.assertEqual(upper["expires_at"], "2026-10-02T07:27:28.466267+00:00")
        self.assertEqual(prior["limits"]["global_total"], 63)
        self.assertEqual(prior["upper_config"]["sha256"], digest(UPPER))

    def test_original_helper_pins(self):
        refs = {
            INTAKE / "bounded_receiver_resource34_r2.py": "84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee",
            INTAKE / "relay-continuation-r37/research_settlement_relay_r37.py": "3cdd5e05e80b36623bee8263ab8714e1fcc1bcdd5ac0816a6a78a9022f2f16d1",
            INTAKE / "runner-fresh-process-r36/research_settlement_runner_r36.py": "798245536b904c13b25ce047eaf7617093563f94bfef33d876adf0e229991c1a",
        }
        for path, expected in refs.items():
            with self.subTest(path=path.name):
                self.assertEqual(digest(path), expected)

    def test_resource_is_bounded_and_never_paid_retry(self):
        source = DRIVER.read_text()
        self.assertIn("historical_debits=63, additional_calls=2, global_total=65", source)
        self.assertIn("paid_retries=0", source)
        self.assertIn("automatic_retry=False,economic_allocation=False,refund=False,refill=False", source)
        self.assertIn("require(not intent(phase).exists(),'never_paid_retry')", source)

    def test_runtime_can_pass_without_prior_qualification_receipt(self):
        validation = function(DRIVER, "validate")
        self.assertNotIn("intent('qualification')", validation)
        self.assertNotIn("qualification_manifest", validation)
        self.assertNotIn("registry_readback", validation)
        self.assertNotIn("_accepted(", validation)

    def test_consumer_does_authenticate_own_signature_but_not_prior_phase(self):
        consume = function(CONSUMER, "main")
        self.assertIn("accepted_reader._accepted", consume)
        self.assertIn("signature_checked=False", function(DRIVER, "run"))
        self.assertNotIn("intent('qualification')", consume)
        self.assertNotIn("qualification_manifest", consume)

    def test_no_durable_failure_record_if_native_ends_without_receipt(self):
        run = function(DRIVER, "run")
        self.assertIn("native_ended_no_capture", run)
        self.assertNotIn("except ", run)
        self.assertLess(run.index("native_ended_no_capture"), run.index("g.freeze(folder/'outcome.json'"))

    def test_upper_literal_runtime_limit_is_not_enforced(self):
        upper = json.loads(UPPER.read_text())
        self.assertEqual(upper["authorization"]["per_native_seconds"], 240)
        self.assertIn("run_seconds=300, timeout=330", DRIVER.read_text())
        self.assertNotIn("per_native_seconds", function(DRIVER, "validate"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
