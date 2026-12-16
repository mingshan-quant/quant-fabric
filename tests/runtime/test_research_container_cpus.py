import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

class ResearchContainerCpus(unittest.TestCase):
    def test_node_runtime_default_is_the_vm_cpu_count(self):
        import qf.runtime.mini.node_runtime_v1 as R
        self.assertEqual(R.container_resources({})["nano_cpus"], 14_000_000_000)

    def test_backup_and_resident_defaults_are_the_vm_cpu_count(self):
        import producer.macos_backup_v1 as B
        import producer.macos_resident_host as H
        self.assertEqual(B.RESEARCH_CONTAINER_NANO_CPUS, 14_000_000_000)
        self.assertEqual(H.RESEARCH_CONTAINER_NANO_CPUS, 14_000_000_000)

if __name__ == "__main__":
    unittest.main()
