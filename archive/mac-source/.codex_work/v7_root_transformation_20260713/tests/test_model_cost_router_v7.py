#!/usr/bin/env python3

import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "working" / "scripts" / "v6_model_cost_router.py"
SPEC = importlib.util.spec_from_file_location("v7_model_cost_router", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class ModelCostRouterV7Test(unittest.TestCase):
    def test_parses_official_table_shape(self):
        body = """<table>
        <tr><td>模型</td><td>deepseek-v4-flash(1)</td><td>deepseek-v4-pro</td></tr>
        <tr><td>价格</td><td>百万tokens输入（缓存命中）</td><td>0.02元</td><td>0.025元</td></tr>
        <tr><td>百万tokens输入（缓存未命中）</td><td>1元</td><td>3元</td></tr>
        <tr><td>百万tokens输出</td><td>2元</td><td>6元</td></tr>
        <tr><td>并发限制(2)</td><td>2500</td><td>500</td></tr>
        </table>""".encode()
        parsed = MODULE.parse_cny_pricing(body)
        self.assertEqual(parsed["deepseek-v4-flash"]["input_cache_hit"], 0.02)
        self.assertEqual(parsed["deepseek-v4-pro"]["input_cache_miss"], 3.0)
        self.assertEqual(parsed["deepseek-v4-pro"]["output"], 6.0)
        self.assertEqual(parsed["deepseek-v4-flash"]["concurrency"], 2500)


if __name__ == "__main__":
    unittest.main()
