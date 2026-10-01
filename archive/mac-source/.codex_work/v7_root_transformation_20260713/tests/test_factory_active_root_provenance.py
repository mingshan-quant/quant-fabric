#!/usr/bin/env python3

import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "working/scripts/bnb_factory_state_v2.py"
)


class FactoryActiveRootProvenanceTest(unittest.TestCase):
    def test_level_definition_uses_active_root_pointer(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"definition_source": active_root_definition_source()', source)
        self.assertNotIn(
            '"definition_source": "/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v6.txt',
            source,
        )


if __name__ == "__main__":
    unittest.main()
