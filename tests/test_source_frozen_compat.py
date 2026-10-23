"""R36 exact received P1 and synthetic P2-P5 mapping; no strategy import."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from unittest.mock import patch
import unittest
import zipfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_freqtrade_consumer import HERE, NOW, IntakeFixture, mod, canonical, identity_hash
import test_freqtrade_runtime_candidate as peer
from executor.source_frozen_parameters import FrozenMetadataError, projection, check_loaded

FIXTURE = json.loads((HERE / "tests/received_p1_fixture.json").read_text())
PARAMS = FIXTURE["params.json"].encode()
SOURCE = FIXTURE["strategy.py"].encode()


def loaded(**patches):
    attrs = {"timeframe": "1h", "can_short": False, "minimal_roi": {0: 0.015},
             "stoploss": -0.03, "startup_candle_count": 30, "_ft_params_from_file": {},
             "INTERFACE_VERSION": 3, "process_only_new_candles": True, **patches}
    return type("QFThinP1", (), attrs)()


class FrozenTests(unittest.TestCase):
    def test_exact_received_p1_and_all_five_supported_family_ids(self):
        p = json.loads(PARAMS)
        result = projection(PARAMS, SOURCE, "QFThinP1")
        self.assertEqual(result, p)
        for i in range(1, 6):
            q = {**p, "param_id": f"P{i}", "strategy_class": f"QFThinP{i}"}
            source = SOURCE.replace(b"QFThinP1", f"QFThinP{i}".encode())
            self.assertEqual(projection(json.dumps(q), source, f"QFThinP{i}")["param_id"], f"P{i}")
        self.assertEqual(mod.parameter_mode(PARAMS, "QFThinP1", SOURCE), "SOURCE_FROZEN_METADATA")

    def test_every_runtime_metadata_field_must_match_source_ast(self):
        p = json.loads(PARAMS)
        for change in ({"ema_fast": 9}, {"ema_slow": 25}, {"minimal_roi": "0.016"},
                       {"stoploss": "-0.04"}, {"timeframe": "4h"}, {"startup_candle_count": 31}):
            with self.subTest(change=change), self.assertRaises(FrozenMetadataError):
                projection(json.dumps({**p, **change}), SOURCE, "QFThinP1")

    def test_unknown_keys_family_stages_types_and_provenance_rejected(self):
        p = json.loads(PARAMS)
        for change in ({"extra": 1}, {"param_id": "P6"}, {"stage": "OOS"},
                       {"ema_fast": True}, {"can_short": True}, {"timerange": "bad"},
                       {"minimal_roi": "NaN"}, {"strategy_class": "Different"}):
            with self.subTest(change=change), self.assertRaises(FrozenMetadataError):
                projection(json.dumps({**p, **change}), SOURCE, "QFThinP1")
        with self.assertRaises(FrozenMetadataError):
            projection(PARAMS.replace(b'"ema_fast": 8', b'"ema_fast": 8, "ema_fast": 8'), SOURCE, "QFThinP1")

    def test_ast_rejects_hidden_calls_reassignment_decorators_and_signal_change(self):
        for source in (SOURCE+b"\nraise RuntimeError('DO_NOT_IMPORT')\n",
                       SOURCE.replace(b"span=8", b"span=int('8')"),
                       SOURCE.replace(b"process_only_new_candles = True", b"process_only_new_candles = True\n    stoploss = -0.03"),
                       SOURCE.replace(b"> dataframe[\"ema_slow\"]", b">= dataframe[\"ema_slow\"]")):
            with self.subTest(source=source[-70:]), self.assertRaises(FrozenMetadataError):
                projection(PARAMS, source, "QFThinP1")

    def test_actual_loaded_class_constants_not_only_source_checked(self):
        meta = projection(PARAMS, SOURCE, "QFThinP1")
        check_loaded(loaded(), meta)
        for values in ({"timeframe": "4h"}, {"can_short": True}, {"startup_candle_count": 20},
                       {"minimal_roi": {0: 0.02}}, {"stoploss": -0.05},
                       {"_ft_params_from_file": {"buy": {"ema_fast": 8}}}):
            with self.subTest(values=values), self.assertRaises(FrozenMetadataError):
                check_loaded(loaded(**values), meta)


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.tmp.name)
        self.intake = IntakeFixture(self.root / "intake.sqlite3")
        self.consumer = mod.Consumer(self.intake, self.root / "consumer")
        self.mock = patch.object(mod, "verify", return_value=None)
        self.mock.start()

    def tearDown(self):
        self.mock.stop(); self.tmp.cleanup()

    def add(self, *, timeframe=None):
        digest, manifest, files = self.intake.add(params=PARAMS, strategy=SOURCE)
        files["config_fragment.json"] = FIXTURE["config_fragment.json"].encode()
        if timeframe:
            frag = json.loads(files["config_fragment.json"]); frag["timeframe"] = timeframe
            files["config_fragment.json"] = canonical(frag)
        manifest["strategy_class"] = "QFThinP1"
        manifest["files"] = {n: {"sha256": mod.sha256(raw), "bytes": len(raw)} for n, raw in files.items()}
        new_digest = identity_hash(manifest)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for n, raw in files.items(): z.writestr(n, raw)
            z.writestr("manifest.json", canonical(manifest))
        with self.intake.connect() as c:
            c.execute("DELETE FROM packages WHERE digest=?", (digest,))
            c.execute("INSERT INTO packages VALUES(?,?,?,?)", (new_digest, "VERIFIED", canonical(manifest), out.getvalue()))
        return new_digest

    def test_prepare_preserves_original_params_hash_no_sidecar_and_resumes(self):
        digest = self.add()
        result = self.consumer.prepare(digest, now=NOW)
        self.assertEqual(result["params_mode"], "SOURCE_FROZEN_METADATA")
        self.assertEqual(result["params_sha256"], hashlib.sha256(PARAMS).hexdigest())
        inp = self.consumer.directory / digest / "input"
        self.assertEqual((inp / "params.json").read_bytes(), PARAMS)
        self.assertFalse((inp / "strategies/strategy.json").exists())
        self.assertEqual(self.consumer.prepare(digest, now=NOW)["run_id"], result["run_id"])
        peer.boot.verify_loaded_parameters(result, loaded(), inp / "strategies/strategy.py", input_root=inp)

    def test_prepared_original_metadata_or_validator_tampering_rejected(self):
        digest = self.add()
        self.consumer.prepare(digest, now=NOW)
        inp = self.consumer.directory / digest / "input"
        for name in ("params.json", "qf_source_frozen_params.py"):
            p = inp / name; old = p.read_bytes(); os.chmod(p, 0o600); p.write_bytes(old+b" ")
            with self.subTest(name=name), self.assertRaises(mod.ContractError):
                self.consumer.prepare(digest, now=NOW)
            p.write_bytes(old)

    def test_bootstrap_refuses_changed_constants_sidecar_or_original_metadata(self):
        digest = self.add()
        result = self.consumer.prepare(digest, now=NOW)
        inp = self.consumer.directory / digest / "input"
        with self.assertRaises(RuntimeError):
            peer.boot.verify_loaded_parameters(result, loaded(stoploss=-0.1), inp/"strategies/strategy.py", input_root=inp)
        (inp/"strategies/strategy.json").write_text("{}")
        with self.assertRaises(RuntimeError):
            peer.boot.verify_loaded_parameters(result, loaded(), inp/"strategies/strategy.py", input_root=inp)

    def test_config_timeframe_mismatch_rejected_before_new_input_created(self):
        digest = self.add(timeframe="4h")
        with self.assertRaisesRegex(mod.ContractError, "source_frozen_config_timeframe_mismatch"):
            self.consumer.prepare(digest, now=NOW)
        self.assertFalse((self.consumer.directory/digest).exists())


class NativeFixTests(unittest.TestCase):
    def quotes(self, data):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def read(self, *_): return json.dumps(data).encode()
        class Opener:
            def open(self, *_a, **_kw): return Response()
        with patch.object(peer.sup.urllib.request, "build_opener", return_value=Opener()):
            return peer.sup.public_quotes(["BTC/USDT:USDT"])

    def test_quote_requires_exchange_time_and_preserves_source_collection_time(self):
        now = datetime.now(timezone.utc)
        good = {"symbol": "BTCUSDT", "bidPrice": "60000", "askPrice": "60001", "time": int(now.timestamp()*1000)-1000}
        q = self.quotes(good)["BTC/USDT:USDT"]
        self.assertNotEqual(q["observed_at"], q["collected_at"])
        for value in (1, int((now+timedelta(minutes=1)).timestamp()*1000), "123", None):
            with self.subTest(value=value), self.assertRaises(mod.ContractError):
                self.quotes({**good, "time": value})

    def test_only_private_pid_namespace_empty_string_accepted(self):
        f = peer.DockerInspectionTests(); f.setUp()
        f.supervisor._verify_container(f.row, f.record, {"plan_sha256": "4"*64})
        for value in ("host", "container", "container:another", "private", None):
            row = deepcopy(f.row); row["HostConfig"]["PidMode"] = value
            with self.subTest(value=value), self.assertRaises(mod.ContractError):
                f.supervisor._verify_container(row, f.record, {"plan_sha256": "4"*64})

    def test_observe_missing_evidence_retains_bounded_reason_without_private_path(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            base = Path(tmp); record = {"package_sha256": "1"*64, "run_id": "one"}
            (base/record["package_sha256"]/"control").mkdir(parents=True)
            from types import SimpleNamespace
            consumer = SimpleNamespace(directory=base, _authoritative=lambda r:r)
            f = peer.DockerInspectionTests(); f.setUp()
            result = peer.sup.DockerSupervisor(consumer, f.limits).observe_once(record)
            self.assertFalse(result["control"]["new_entries_allowed"])
            self.assertEqual(result["control"]["reason"], "native_runtime_evidence_missing")
            self.assertNotIn(str(base), json.dumps(result))
            self.assertIn("fault_at", result["control"])


if __name__ == "__main__":
    unittest.main()
