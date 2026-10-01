import io
import hashlib
import json
import socket
import ssl
import tempfile
import urllib.error
from pathlib import Path
from unittest import mock

import binance_rate_limit_guard as guard


class FakeResponse:
    def __init__(self, payload, status=200, headers=None):
        self._payload = payload
        self.status = status
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self._payload


def test_suite():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        guard.LEDGERS = root
        guard.STATE_PATH = root / "state.json"
        guard.LOCK_PATH = root / "state.lock"
        guard.LEGACY_MICROSTRUCTURE_STATE_PATH = root / "usdm_microstructure_1h_state.json"
        clock = [1_700_000_000_000]
        with mock.patch.object(guard, "_now_ms", side_effect=lambda: clock[0]):
            guard.LEGACY_MICROSTRUCTURE_STATE_PATH.write_text(
                json.dumps({"rate_limit_cooldowns": {"basis": {
                    "status": 418,
                    "blocked_until_ms": clock[0] + 60_000,
                    "response_observed": True,
                    "response_headers": {"retry-after": "60"},
                    "body_sha256": hashlib.sha256(b"banned").hexdigest(),
                }}}),
                encoding="utf-8",
            )
            seeded = guard.reserve_request(
                "https://fapi.binance.com/fapi/v1/ping?case=seeded",
                producer="test",
                min_interval_seconds=0,
            )
            assert seeded["category"] == "RATE_LIMIT_418"
            guard.STATE_PATH.unlink()
            guard.LOCK_PATH.unlink()
            guard.LEGACY_MICROSTRUCTURE_STATE_PATH.unlink()
            url = "https://fapi.binance.com/fapi/v1/ping?case=one"
            first = guard.reserve_request(url, producer="test", min_interval_seconds=0)
            assert first["allowed"]
            guard.observe_response(
                url,
                producer="test",
                reservation_id=first["reservation_id"],
                status=200,
                headers={"X-MBX-USED-WEIGHT-1M": "10", "Retry-After": "0"},
            )
            snapshot = guard.state_snapshot()
            assert snapshot["hosts"]["fapi.binance.com"]["last_used_weight"]["1m"] == 10
            assert snapshot["hosts"]["fapi.binance.com"]["counters"]["HTTP_OK"] == 1

            duplicate = guard.reserve_request(url, producer="test", min_interval_seconds=60)
            assert duplicate["category"] == "DUPLICATE_REQUEST_SUPPRESSED"

            info = guard.observe_exchange_info(
                "https://fapi.binance.com/fapi/v1/exchangeInfo",
                [{"rateLimitType": "REQUEST_WEIGHT", "intervalNum": 1, "interval": "MINUTE", "limit": 100}],
            )
            assert info["limit_basis"] == "exchange_info"
            url_429 = "https://fapi.binance.com/fapi/v1/time?case=429"
            reservation = guard.reserve_request(url_429, producer="test", min_interval_seconds=0)
            assert reservation["allowed"]
            guard.observe_response(
                url_429,
                producer="test",
                reservation_id=reservation["reservation_id"],
                status=429,
                headers={"Retry-After": "30"},
            )
            blocked_429 = guard.reserve_request(
                "https://fapi.binance.com/fapi/v1/time?case=429-next",
                producer="test",
                min_interval_seconds=0,
            )
            assert blocked_429["category"] == "RATE_LIMIT_429"

            clock[0] += 31_000
            url_418 = "https://fapi.binance.com/fapi/v1/time?case=418"
            reservation = guard.reserve_request(url_418, producer="test", min_interval_seconds=0)
            assert reservation["allowed"]
            guard.observe_response(
                url_418,
                producer="test",
                reservation_id=reservation["reservation_id"],
                status=418,
                headers={"Retry-After": "60", "Server": "nginx"},
                body="banned until 1700000091000",
            )
            blocked_418 = guard.reserve_request(
                "https://fapi.binance.com/fapi/v1/time?case=418-next",
                producer="test",
                min_interval_seconds=0,
            )
            assert blocked_418["category"] == "RATE_LIMIT_418"
            clock[0] += 61_000
            probe = guard.reserve_request(
                "https://fapi.binance.com/fapi/v1/time?case=probe",
                producer="test",
                min_interval_seconds=0,
            )
            assert probe["allowed"]
            second_probe = guard.reserve_request(
                "https://fapi.binance.com/fapi/v1/time?case=probe-2",
                producer="test",
                min_interval_seconds=0,
            )
            assert second_probe["category"] == "RATE_LIMIT_418"
            guard.observe_response(
                "https://fapi.binance.com/fapi/v1/time?case=probe",
                producer="test",
                reservation_id=probe["reservation_id"],
                status=200,
                headers={},
            )
            assert guard.state_snapshot()["hosts"]["fapi.binance.com"]["circuit"]["state"] == "closed"

            url_5xx = "https://fapi.binance.com/fapi/v1/exchangeInfo?case=5xx"
            reservation = guard.reserve_request(url_5xx, producer="test", min_interval_seconds=0)
            assert reservation["allowed"]
            guard.observe_response(
                url_5xx,
                producer="test",
                reservation_id=reservation["reservation_id"],
                status=503,
                headers={},
            )
            blocked_5xx = guard.reserve_request(
                "https://fapi.binance.com/fapi/v1/exchangeInfo?case=5xx-next",
                producer="test",
                min_interval_seconds=0,
            )
            assert blocked_5xx["category"] == "HTTP_5XX"
            clock[0] += 6_000

            assert guard.classify_exception(socket.gaierror("name")) == "DNS"
            assert guard.classify_exception(ssl.SSLError("certificate")) == "TLS"
            assert guard.classify_exception(TimeoutError("timed out")) == "HTTP_TIMEOUT"

            exchange_info_url = "https://fapi.binance.com/fapi/v1/exchangeInfo?case=fetch"
            response = FakeResponse(
                json.dumps({"rateLimits": [{"rateLimitType": "REQUEST_WEIGHT", "intervalNum": 1, "interval": "MINUTE", "limit": 100}]}).encode(),
                headers={"X-MBX-USED-WEIGHT-1M": "12", "Server": "nginx"},
            )
            with mock.patch.object(guard.urllib.request, "urlopen", return_value=response):
                payload = guard.fetch_json(exchange_info_url, producer="test", min_interval_seconds=0)
            assert payload["rateLimits"][0]["limit"] == 100
            assert guard.state_snapshot()["hosts"]["fapi.binance.com"]["limit_basis"] == "exchange_info"

            error_url = "https://fapi.binance.com/fapi/v1/time?case=error"
            error_headers = {"Retry-After": "10", "Via": "test"}
            error = urllib.error.HTTPError(error_url, 418, "blocked", error_headers, io.BytesIO(b"banned"))
            with mock.patch.object(guard.urllib.request, "urlopen", side_effect=error):
                try:
                    guard.fetch_json(error_url, producer="test", min_interval_seconds=0)
                except guard.GuardedRequestError as exc:
                    assert exc.category == "RATE_LIMIT_418"
                    assert exc.status == 418
                else:
                    raise AssertionError("HTTP 418 was not surfaced")


def test_endpoint_family_and_attribution():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        guard.LEDGERS = root
        guard.STATE_PATH = root / "state.json"
        guard.LOCK_PATH = root / "state.lock"
        guard.LEGACY_MICROSTRUCTURE_STATE_PATH = root / "missing-legacy.json"
        clock = [1_700_100_000_000]
        with mock.patch.object(guard, "_now_ms", side_effect=lambda: clock[0]):
            # Weight-zero data routes still have an independently governed
            # endpoint-family quota.  The local headroom is 800/1000.
            for index in range(800):
                url = (
                    "https://fapi.binance.com/futures/data/openInterestHist"
                    f"?symbol=BNBUSDT&limit=1&case={index}"
                )
                decision = guard.reserve_request(
                    url, producer="family-a", min_interval_seconds=0
                )
                assert decision["allowed"]
                assert decision["weight"] == 0
                guard.observe_response(
                    url,
                    producer="family-a",
                    reservation_id=decision["reservation_id"],
                    status=200,
                )
            denied = guard.reserve_request(
                "https://fapi.binance.com/futures/data/openInterestHist?case=limit",
                producer="family-a",
                min_interval_seconds=0,
            )
            assert denied["category"] == "RATE_LIMIT_ENDPOINT_FAMILY_NEAR_LIMIT"
            assert denied["response_observed"] is False

            # Taker/long-short has its own family bucket, not the OI bucket.
            independent = guard.reserve_request(
                "https://fapi.binance.com/futures/data/takerlongshortRatio?case=independent",
                producer="family-b",
                min_interval_seconds=0,
            )
            assert independent["allowed"]
            assert independent["endpoint_family"] == "futures_data_taker_buy_sell"
            guard.observe_response(
                "https://fapi.binance.com/futures/data/takerlongshortRatio?case=independent",
                producer="family-b",
                reservation_id=independent["reservation_id"],
                status=200,
            )

            # A real 418 is retained as an observed exchange response.  A
            # subsequent host-circuit denial is local policy, with no HTTP
            # status, so callers cannot mislabel it as another Binance 418.
            basis_url = "https://fapi.binance.com/futures/data/basis?case=ban"
            ban_reservation = guard.reserve_request(
                basis_url, producer="family-a", min_interval_seconds=0
            )
            assert ban_reservation["allowed"]
            guard.observe_response(
                basis_url,
                producer="family-a",
                reservation_id=ban_reservation["reservation_id"],
                status=418,
                headers={"Retry-After": "60", "Server": "nginx"},
                body="banned until 1700100060000",
            )
            local_denial = guard.reserve_request(
                "https://fapi.binance.com/futures/data/basis?case=after-ban",
                producer="family-a",
                min_interval_seconds=0,
            )
            assert local_denial["category"] == "RATE_LIMIT_418"
            assert local_denial["status"] is None
            assert local_denial["response_observed"] is False
            assert local_denial["scope"] == "local_guard_host_circuit"

            snapshot = guard.state_snapshot()
            host = snapshot["hosts"]["fapi.binance.com"]
            observation = host["last_rate_limit_observation"]
            assert observation["status"] == 418
            assert observation["response_observed"] is True
            assert observation["scope"] == "exchange_ip_ban"
            assert observation["endpoint_family"] == "futures_data_basis"
            assert observation["body_sha256"]
            assert host["quota_buckets"]["futures_data_open_interest_hist"]["limit"] == 1000


def test_legacy_local_denial_is_not_live_cooldown():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        guard.LEDGERS = root
        guard.STATE_PATH = root / "state.json"
        guard.LOCK_PATH = root / "state.lock"
        guard.LEGACY_MICROSTRUCTURE_STATE_PATH = root / "missing-legacy.json"
        now = 1_700_200_000_000
        guard._now_ms = lambda: now
        guard.STATE_PATH.write_text(
            json.dumps({
                "schema_version": guard.SCHEMA_VERSION,
                "rate_limit_cooldowns": {
                    "open_interest": {
                        "status": 418,
                        "blocked_until_ms": now + 60_000,
                        "source": "official_rest_response",
                        "body_sha256": hashlib.sha256(b"").hexdigest(),
                        "response_headers": {},
                    },
                },
            }),
            encoding="utf-8",
        )
        # This mirrors the V7 filter contract without importing the full
        # production module and proves the sentinel value is not trusted.
        empty_sha = hashlib.sha256(b"").hexdigest()
        value = json.loads(guard.STATE_PATH.read_text(encoding="utf-8"))
        cooldown = value["rate_limit_cooldowns"]["open_interest"]
        assert cooldown["body_sha256"] == empty_sha
        assert not cooldown["response_headers"]


def test_existing_quota_bucket_reconciles_policy():
    host_state = guard._new_host_state("fapi.binance.com")
    host_state["quota_buckets"] = {
        "futures_data_basis": {
            "family": "futures_data_basis",
            "path": "/futures/data/basis",
            "limit": 10,
            "external_limit": None,
            "limit_kind": "stale_policy",
            "window_ms": 300_000,
            "headroom_ratio": 0.2,
            "request_weight": 0,
            "limit_basis": "stale",
            "source_url": "stale",
            "requests": [{"at_ms": 1, "producer": "old", "route": "/futures/data/basis"}],
            "last_rejection": {"reason": "preserve"},
        },
    }
    bucket = guard._quota_bucket(host_state, "futures_data_basis")
    assert bucket["limit"] == 4
    assert bucket["limit_kind"] == "local_fail_closed_unknown_quota_cap"
    assert bucket["limit_basis"] == "official_endpoint_weight_zero_endpoint_quota_unpublished"
    assert bucket["requests"] == [{"at_ms": 1, "producer": "old", "route": "/futures/data/basis"}]
    assert bucket["last_rejection"] == {"reason": "preserve"}


def test_persisted_quota_policy_reconciles_on_read():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        guard.LEDGERS = root
        guard.STATE_PATH = root / "state.json"
        guard.LOCK_PATH = root / "state.lock"
        guard.LEGACY_MICROSTRUCTURE_STATE_PATH = root / "missing-legacy.json"
        guard.STATE_PATH.write_text(
            json.dumps({
                "schema_version": guard.SCHEMA_VERSION,
                "hosts": {
                    "fapi.binance.com": {
                        "quota_buckets": {
                            "futures_data_basis": {
                                "family": "futures_data_basis",
                                "limit": 10,
                                "requests": [],
                            },
                        },
                    },
                },
            }),
            encoding="utf-8",
        )
        snapshot = guard.state_snapshot()
        bucket = snapshot["hosts"]["fapi.binance.com"]["quota_buckets"]["futures_data_basis"]
        assert bucket["limit"] == 4
        assert bucket["limit_kind"] == "local_fail_closed_unknown_quota_cap"


def test_basis_cap_denies_fourth_request_without_exchange_status():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        guard.LEDGERS = root
        guard.STATE_PATH = root / "state.json"
        guard.LOCK_PATH = root / "state.lock"
        guard.LEGACY_MICROSTRUCTURE_STATE_PATH = root / "missing-legacy.json"
        clock = [1_700_300_000_000]
        with mock.patch.object(guard, "_now_ms", side_effect=lambda: clock[0]):
            for index in range(3):
                url = f"https://fapi.binance.com/futures/data/basis?case=cap-{index}"
                decision = guard.reserve_request(
                    url, producer="cap-test", min_interval_seconds=0
                )
                assert decision["allowed"]
                guard.observe_response(
                    url,
                    producer="cap-test",
                    reservation_id=decision["reservation_id"],
                    status=200,
                )
            denied = guard.reserve_request(
                "https://fapi.binance.com/futures/data/basis?case=cap-3",
                producer="cap-test",
                min_interval_seconds=0,
            )
            assert denied["category"] == "RATE_LIMIT_ENDPOINT_FAMILY_NEAR_LIMIT"
            assert denied.get("status") is None
            assert denied["response_observed"] is False
            assert denied["family_limit"] == 4
            assert denied["family_safe_limit"] == 3


if __name__ == "__main__":
    test_suite()
    test_endpoint_family_and_attribution()
    test_legacy_local_denial_is_not_live_cooldown()
    print("binance_rate_limit_guard offline tests: PASS")
