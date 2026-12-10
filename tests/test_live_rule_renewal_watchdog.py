from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class LiveRuleRenewalWatchdogTest(unittest.TestCase):
    def test_frozen_wrapper_rejects_changed_reader_before_execution(self):
        hub = Path(__file__).resolve().parents[1] / "runtime" / "hub"
        wrapper = (hub / "qf-live-rule-renewal.py").read_bytes()
        self.assertEqual(
            sha256(wrapper).hexdigest(),
            "314e8e166f3d4cdbb8748ae41adfb4668dd818f7ad90f2104a650ebc61f5f03e",
        )

        with TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "qf-live-rule-renewal.py"
            script.write_bytes(wrapper)
            (root / "horizon.py").write_text(
                'raise RuntimeError("changed reader was executed")\n', encoding="utf-8"
            )
            result = subprocess.run(
                [sys.executable, "-EB", str(script)], capture_output=True, check=False
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"AssertionError", result.stderr)
        self.assertNotIn(b"changed reader was executed", result.stderr)
