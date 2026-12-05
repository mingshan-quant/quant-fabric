"""Source-exact guard tests; full SDK parity/performance is a separate gate."""
import ast
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

source = Path(__file__).resolve().parents[1] / "producer/expression_panel_strategy.py"
tree = ast.parse(source.read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "QFExpressionPanel")
method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_cacheable_frame")
method.decorator_list = []
scope = {"np": np, "pd": pd}
exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), "exec"), scope)
cacheable = scope["_cacheable_frame"]


def frame(dtype):
    out = pd.DataFrame({"quote_volume": pd.array(["1", "2", None], dtype=dtype),
                        "taker_quote": pd.array(["3", "4", "5"], dtype=dtype),
                        "close": [1., 2., 3.]})
    out.columns = pd.Index(out.columns, dtype=dtype)
    return out


class StringDtypeGuardTest(unittest.TestCase):
    def test_cells_and_axis_with_supported_string_dtypes(self):
        dtypes = [pd.StringDtype(storage="python")]
        try:
            pd.array(["x"], dtype=pd.StringDtype(storage="pyarrow"))
        except ImportError:
            pass
        else:
            dtypes.append(pd.StringDtype(storage="pyarrow"))
        if type(pd.array(["x"], dtype="str").dtype) is pd.StringDtype:
            dtypes.append(pd.array(["x"], dtype="str").dtype)
        for dtype in dtypes:
            with self.subTest(dtype=repr(dtype)):
                original = frame(dtype)
                self.assertTrue(cacheable(original))
                snapshot = original.copy(deep=True)
                snapshot.index = original.index.copy(deep=True)
                snapshot.columns = original.columns.copy(deep=True)
                self.assertTrue(original.equals(snapshot))
                original.iloc[0, 0] = "8"
                self.assertFalse(original.equals(snapshot))
                original = snapshot.copy(deep=True)
                original.iloc[0, 0] = pd.NA
                self.assertFalse(original.equals(snapshot))
                original = snapshot.copy(deep=True)
                original.columns = pd.Index(["changed", "taker_quote", "close"], dtype=dtype)
                self.assertFalse(original.equals(snapshot))

    def test_existing_guards_and_corrupt_backing(self):
        dtype = pd.StringDtype(storage="python")
        original = frame(dtype)
        original.iloc[0, 2] = -0.
        self.assertFalse(cacheable(original))
        original = frame(dtype)
        original["mutable"] = [[1], [2], [3]]
        self.assertFalse(cacheable(original))
        original = frame(dtype)
        original.attrs["unknown"] = 1
        self.assertFalse(cacheable(original))
        original = frame(dtype)
        original["quote_volume"].array._ndarray[0] = [1]
        self.assertFalse(cacheable(original))
        original = frame(dtype)
        original["quote_volume"].array._ndarray[0] = type("StrSubclass", (str,), {})("1")
        self.assertFalse(cacheable(original))


if __name__ == "__main__":
    unittest.main()
