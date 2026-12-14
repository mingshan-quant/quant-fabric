"""qq_soul_healthcheck.parse_utc honours the offset in the gateway's timestamp (#1220 first screen).

calendar.timegm ignores tm_gmtoff, so a +09:00 stamp read nine hours late; the
age then clamps to zero and a disconnected gateway never looks stale.
"""
import importlib.util
import unittest
from pathlib import Path


def _load():
    for root in Path(__file__).resolve().parents:
        for rel in ("qf/runtime/ops/qq_soul_healthcheck.py", "runtime/ops/qq_soul_healthcheck.py",
                    "runtime/hub/qq_soul_healthcheck.py"):
            if (root / rel).is_file():
                spec = importlib.util.spec_from_file_location("qq_soul_healthcheck_under_test", root / rel)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
    raise FileNotFoundError("qq_soul_healthcheck.py")


H = _load()
UTC_MIDNIGHT = 1797206400  # 2026-12-14T00:00:00Z


class ParseUtc(unittest.TestCase):
    def test_same_instant_in_every_spelling(self):
        for stamp in ("2026-12-14T00:00:00Z", "2026-12-14T00:00:00+00:00", "2026-12-14T00:00:00",
                      "2026-12-14T09:00:00+09:00", "2026-12-13T19:00:00-05:00",
                      "2026-12-14T09:00:00.123456+09:00", "2026-12-13T19:00:00.5-05:00",
                      "2026-12-14T00:00:00.000Z"):
            self.assertEqual(H.parse_utc(stamp), UTC_MIDNIGHT, stamp)

    def test_unreadable_is_none(self):
        for stamp in (None, "", "yesterday", "2026-13-40T00:00:00Z"):
            self.assertIsNone(H.parse_utc(stamp))


if __name__ == "__main__":
    unittest.main()
