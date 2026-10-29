"""Public egress policy/state proof; VM/network proof is a separate original."""
from datetime import datetime, timezone, timedelta
import hashlib
import http.client
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.parse
import urllib.request
import urllib.error

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("r53_public", HERE/"core/producer/public_market_proxy_v1.py")
P = importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
URL = "https://fapi.binance.com/fapi/v1/exchangeInfo"


class Response(io.BytesIO):
    status = 200
    def __init__(self, raw):
        super().__init__(raw);self.headers = {"Content-Length": str(len(raw))}


class Opener:
    def __init__(self):self.calls = 0
    def open(self, request, timeout):
        self.calls += 1
        if request.full_url != URL or request.get_method() != "GET":raise AssertionError("unapproved upstream")
        return Response(b'{"symbols":[],"public_synthetic_only":true}')


class PublicPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name);self.opener = Opener()
        self.service = P.PublicEgress(self.root, "a"*64, "http://host.lima.internal:1082", opener=self.opener)

    def test_only_four_get_paths_and_closed_numeric_queries(self):
        self.assertEqual(P.target("/"+URL), URL)
        closed = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        query = {"symbol":"BTCUSDT","interval":"1h","startTime":str(int((closed-timedelta(days=1)).timestamp()*1000)),"endTime":str(int(closed.timestamp()*1000)),"limit":"100"}
        url = "https://fapi.binance.com/fapi/v1/klines?"+urllib.parse.urlencode(query)
        self.assertIn("/fapi/v1/klines?", P.target("/"+urllib.parse.quote(url, safe="")))
        for bad in (URL.replace("fapi.binance.com", "127.0.0.1"), URL.replace("exchangeInfo", "order"),
                    URL+"?signature=FICTIONAL", URL.replace("https://", "http://"),
                    URL.replace("fapi.binance.com", "fapi.binance.com:443"),
                    URL.replace("fapi.binance.com", "x@fapi.binance.com"), URL+"#x", url+"&limit=2"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):P.target("/"+urllib.parse.quote(bad, safe=""))
        with self.assertRaises(ValueError):P.target("/"+urllib.parse.quote(urllib.parse.quote(URL, safe=""), safe=""))

    def test_same_plan_metadata_is_original_cached_and_durable(self):
        first, cached = self.service.fetch(URL);self.assertFalse(cached)
        second, cached = self.service.fetch(URL);self.assertTrue(cached);self.assertEqual(first, second)
        restart = P.PublicEgress(self.root, "a"*64, "http://host.lima.internal:1082", opener=self.opener)
        third, cached = restart.fetch(URL);self.assertTrue(cached);self.assertEqual(first, third)
        self.assertEqual(self.opener.calls, 1)
        self.assertEqual(restart.ledger["charged_new_bytes"], len(first))
        self.assertEqual(restart.ledger["observed_new_bytes"], len(first))
        self.assertEqual(restart.ledger["cache_hits"], 2)
        (self.root/"exchangeInfo.json").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "CACHE_CHANGED"):restart.fetch(URL)
        self.assertEqual(self.opener.calls, 1)

    def test_failed_or_unknown_request_keeps_reservation_and_has_backoff(self):
        with patch.object(self.opener, "open", side_effect=TimeoutError("synthetic")) as request:
            with self.assertRaises(TimeoutError):self.service.fetch(URL)
            self.assertEqual(self.service.ledger["charged_new_bytes"], P.MAX_RESPONSE)
            with self.assertRaisesRegex(BlockingIOError, "BACKOFF"):self.service.fetch(URL)
            self.assertEqual(request.call_count, 1)
        restart = P.PublicEgress(self.root, "a"*64, "http://host.lima.internal:1082", opener=self.opener)
        self.assertEqual(restart.ledger["charged_new_bytes"], P.MAX_RESPONSE)
        with self.assertRaisesRegex(ValueError, "LEDGER_IDENTITY"):
            P.PublicEgress(self.root, "b"*64, "http://host.lima.internal:1082", opener=self.opener)

    def test_two_gigabyte_capacity_precedes_upstream(self):
        self.service.ledger["charged_new_bytes"] = P.MAX_NEW_BYTES-P.MAX_RESPONSE+1
        P.atomic(self.service.path, self.service.ledger)
        with self.assertRaisesRegex(BlockingIOError, "CAPACITY"):self.service.fetch(URL)
        self.assertEqual(self.opener.calls, 0)

    def test_hard_wall_timeout_kills_only_new_worker_and_keeps_full_reservation(self):
        service = P.PublicEgress(self.root/"hard", "b"*64, "http://host.lima.internal:1082")
        worker = SimpleNamespace(communicate=lambda **_: (_ for _ in ()).throw(subprocess.TimeoutExpired("synthetic",60)),
                                 kill=lambda: None, wait=lambda **_: 0)
        with patch.object(P.subprocess, "Popen", return_value=worker),patch.object(worker,"kill") as kill:
            with self.assertRaisesRegex(TimeoutError,"HARD_WALL"):service.fetch(URL)
            kill.assert_called_once()
        self.assertEqual(service.ledger["charged_new_bytes"],P.MAX_RESPONSE)
        self.assertEqual(service.ledger["observed_new_bytes"],0)

    def test_orphan_metadata_never_silently_refetches(self):
        (self.root/"exchangeInfo.json").write_bytes(b'{"symbols":[]}')
        with self.assertRaisesRegex(ValueError,"ORPHAN_RESPONSE_RECONCILE"):
            self.service.fetch(URL)
        self.assertEqual(self.opener.calls,0)
        self.assertEqual(self.service.ledger["attempts"],0)

    def test_http_denials_do_not_reach_upstream(self):
        server = P.Server(("127.0.0.1", 0), self.service)
        thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
        self.addCleanup(lambda: (server.shutdown(),server.server_close(),thread.join(3)))
        port = server.server_address[1]
        cases = [("POST", "/"+URL, {}, 405), ("CONNECT", "fapi.binance.com:443", {}, 405),
                 ("GET", "/"+URL, {"Authorization":"FICTIONAL"},403),
                 ("GET", "/"+URL, {"X-MBX-APIKEY":"FICTIONAL"},403),
                 ("GET", "/"+URL, {"Cookie":"FICTIONAL"},403),
                 ("GET", "/https://fapi.binance.com/fapi/v1/order", {},403),
                 ("GET", "/https://example.com/", {},403)]
        for method,path,headers,expected in cases:
            connection = http.client.HTTPConnection("127.0.0.1",port,timeout=3)
            connection.request(method,path,headers=headers);response=connection.getresponse()
            self.assertEqual(response.status,expected);response.read();connection.close()
        self.assertEqual(self.opener.calls,0)
        self.assertEqual(self.service.ledger["rejected"],len(cases))


if __name__ == "__main__":unittest.main(verbosity=2)
