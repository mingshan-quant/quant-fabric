from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest import TestCase
from unittest.mock import patch

from executor import live_venue_v1 as venue
from tools import account_wallet_source as wallet


DAY = wallet.DAY_MS
TODAY = (1_800_000_000_000 // DAY) * DAY
START = TODAY - 3 * DAY


def snapshot(at, wallet_type="spot"):
    return dict(type=wallet_type, updateTime=at, data=dict(totalAssetOfBtc="0.012345678"))


class SpotSnapshotTest(TestCase):
    def test_one_get_in_same_account_saves_original_and_discloses_only_coverage(self):
        requests = []
        body = {"code": 200, "snapshotVos": [snapshot(TODAY - 1), snapshot(START + DAY - 1)]}

        def respond(request, timeout):
            url = urlsplit(request.full_url)
            params = {k: v for k, v in parse_qs(url.query).items()
                      if k not in {"timestamp", "recvWindow", "signature"}}
            requests.append((request.method, url.hostname, url.path, params))
            response = BytesIO(json.dumps(body).encode())
            response.status = 200
            return response

        def bind(selected, *, reader_type):
            reader = reader_type("/fixture", opener=SimpleNamespace(open=respond), clock=lambda: TODAY / 1000)
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                reader.read("/sapi/v1/asset/transfer")
            return reader, {"run_id": "fixture-run"}, lambda root: (None, None, "bound"), "bound", "f" * 64

        with TemporaryDirectory() as folder, patch.object(wallet, "PRIVATE_ROOT", Path(folder)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), patch.object(wallet.time, "time", return_value=TODAY / 1000), \
                patch.object(wallet, "_reader_for", side_effect=bind), \
                patch.object(venue, "load_protected", return_value={"key": "fixture", "secret": "synthetic"}):
            output = wallet.collect_spot_history("a" * 64, START, TODAY)
            proof = Path(output["private_original"]["path"]).read_bytes()
            self.assertEqual(sha256(proof).hexdigest(), output["private_original"]["sha256"])
            reply = json.loads(b64decode(json.loads(proof)["sources"][0]["body_base64"]))
            self.assertEqual(reply, body)
            with self.assertRaisesRegex(ValueError, "ACCOUNT_REPORT_WALLET_DETAIL_EXISTS"):
                wallet.collect_spot_history("b" * 64, START, TODAY)
        self.assertEqual(requests, [("GET", "api.binance.com", wallet.ACCOUNT_SNAPSHOT,
                                      {"type": ["SPOT"], "startTime": [str(START)],
                                       "endTime": [str(TODAY - 1)], "limit": ["30"]})])
        self.assertEqual(len(output["covered_utc_days"]), 2)
        self.assertEqual(len(output["missing_utc_days"]), 1)
        self.assertEqual(output["whole_account_valuation"], "UNKNOWN")
        self.assertNotIn("0.012345678", json.dumps(output))

    def test_response_and_clock_failures_do_not_prove_coverage(self):
        cases = [
            {"code": 200},
            {"code": True, "snapshotVos": []},
            {"code": 200, "snapshotVos": [snapshot(TODAY)]},
            {"code": 200, "snapshotVos": [snapshot(START, "margin")]},
            {"code": 200, "snapshotVos": [snapshot(START), snapshot(START + 1)]},
        ]
        for response in cases:
            with self.subTest(response=response), self.assertRaisesRegex(ValueError, "ACCOUNT_REPORT_SPOT_SNAPSHOT"):
                wallet._spot_history_days(response, START, TODAY)
        self.assertEqual(wallet._spot_history_days({"code": 200, "snapshotVos": []}, START, TODAY), set())
