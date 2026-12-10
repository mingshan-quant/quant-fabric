import re, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

class ResearchContainerCpus(unittest.TestCase):
    def _value(self, rel):
        s = (ROOT / rel).read_text(encoding="utf-8")
        m = re.search(r"^RESEARCH_CONTAINER_NANO_CPUS\s*=\s*([0-9_]+)", s, re.M)
        self.assertIsNotNone(m, rel + ": constant missing")
        return int(m.group(1).replace("_", ""))

    def test_default_is_the_vm_cpu_count_not_two(self):
        for rel in ("producer/macos_backup_v1.py", "producer/macos_resident_host.py"):
            self.assertEqual(self._value(rel), 14_000_000_000, rel)
            self.assertNotIn("2_000_000_000", (ROOT / rel).read_text(encoding="utf-8").split("def container_resources")[1][:400])

if __name__ == "__main__":
    unittest.main()
