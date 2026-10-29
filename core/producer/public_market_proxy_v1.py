"""One-purpose public Binance GET egress; no credentials, trading or CONNECT API.

Run separately from the factory on an internal Docker network. Only this
process has an outbound network. Official CCXT proxyUrl directs public requests
here; it does not change Freqtrade/CCXT code or TLS verification.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import uuid
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_RESPONSE = 8_000_000
MAX_NEW_BYTES = 2_000_000_000
MAX_SECONDS = 60
PATHS = {"/fapi/v1/exchangeInfo", "/fapi/v1/klines", "/fapi/v1/markPriceKlines", "/fapi/v1/fundingRate"}
SYMBOLS = {"BTCUSDT", "ETHUSDT", "BNBUSDT"}
FORBIDDEN_HEADERS = {"authorization", "proxy-authorization", "x-mbx-apikey", "cookie", "set-cookie"}


def target(raw):
    if not isinstance(raw, str) or len(raw) > 2048 or not raw.startswith("/"):
        raise ValueError("TARGET_SHAPE")
    value = urllib.parse.unquote(raw[1:], errors="strict")
    if "%" in value or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ValueError("TARGET_ENCODING")
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != "https" or parsed.netloc != "fapi.binance.com" or parsed.fragment or parsed.path not in PATHS:
        raise ValueError("PUBLIC_PATH_ONLY")
    rows = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
    if len(rows) != len({key for key, _ in rows}):
        raise ValueError("DUPLICATE_QUERY")
    query = dict(rows)
    if parsed.path == "/fapi/v1/exchangeInfo":
        if query:
            raise ValueError("MARKET_METADATA_QUERY")
    else:
        expected = {"symbol", "startTime", "endTime", "limit"}
        if parsed.path != "/fapi/v1/fundingRate":
            expected.add("interval")
        if set(query) != expected or query["symbol"] not in SYMBOLS or query.get("interval", "1h") != "1h":
            raise ValueError("FROZEN_DATA_QUERY")
        for key in ("startTime", "endTime", "limit"):
            if not re.fullmatch(r"[1-9][0-9]{0,12}", query[key]):
                raise ValueError("QUERY_INTEGER")
        start, end, limit = (int(query[key]) for key in ("startTime", "endTime", "limit"))
        closed = int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()*1000)
        if not (1 <= limit <= 1000 and start < end <= closed and end-start <= 31*86400000):
            raise ValueError("CLOSED_BOUNDED_RANGE")
    return "https://fapi.binance.com" + parsed.path + ("?" + urllib.parse.urlencode(sorted(query.items())) if query else "")


def atomic(path, value):
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    if path.is_symlink() or temporary.is_symlink():
        raise ValueError("STATE_PATH")
    with temporary.open("wb") as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary, path)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("UPSTREAM_REDIRECT_DENIED")


class PublicEgress:
    def __init__(self, directory, plan_id, upstream_proxy, *, opener=None, clock=time.monotonic):
        if not re.fullmatch(r"[0-9a-f]{64}", plan_id):
            raise ValueError("PLAN_ID")
        if upstream_proxy not in {"http://host.lima.internal:1082", "http://192.168.5.2:1082"}:
            raise ValueError("EXISTING_LOOPBACK_PROXY_ONLY")
        self.directory, self.plan_id = Path(directory), plan_id
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory/"ledger.json"
        self.lock = threading.RLock()
        self.active = threading.BoundedSemaphore(1)
        self.clock, self.next_at = clock, 0.0
        self.opener, self.upstream_proxy = opener, upstream_proxy
        if self.path.exists():
            if self.path.is_symlink() or self.path.stat().st_size > 50000:
                raise ValueError("PUBLIC_LEDGER_BOUND")
            self.ledger = json.loads(self.path.read_bytes())
            if (self.ledger.get("schema_version") != 1 or self.ledger.get("plan_id") != plan_id
                    or self.ledger.get("max_new_bytes") != MAX_NEW_BYTES
                    or type(self.ledger.get("charged_new_bytes")) is not int
                    or not 0 <= self.ledger["charged_new_bytes"] <= MAX_NEW_BYTES):
                raise ValueError("PUBLIC_LEDGER_IDENTITY")
        else:
            self.ledger = {"schema_version": 1, "plan_id": plan_id, "max_new_bytes": MAX_NEW_BYTES,
                           "charged_new_bytes": 0, "observed_new_bytes": 0, "attempts": 0,
                           "success": 0, "rejected": 0, "cache_hits": 0, "errors": 0, "retry_after_epoch": 0, "cache": {}}
            atomic(self.path, self.ledger)

    def reject(self):
        with self.lock:
            self.ledger["rejected"] += 1;atomic(self.path, self.ledger)

    def fetch(self, url):
        if not self.active.acquire(blocking=False):
            raise BlockingIOError("PUBLIC_REQUEST_BUSY")
        try:
            return self._fetch(url)
        finally:
            self.active.release()

    def _fetch(self, url):
        metadata = url == "https://fapi.binance.com/fapi/v1/exchangeInfo"
        with self.lock:
            if metadata and self.ledger["cache"]:
                cache = self.ledger["cache"];path = self.directory/"exchangeInfo.json"
                if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_RESPONSE:
                    raise ValueError("PUBLIC_METADATA_CACHE_MISSING")
                raw = path.read_bytes()
                if len(raw) != cache["bytes"] or hashlib.sha256(raw).hexdigest() != cache["sha256"]:
                    raise ValueError("PUBLIC_METADATA_CACHE_CHANGED")
                self.ledger["cache_hits"] += 1;atomic(self.path, self.ledger)
                return raw, True
            if ((metadata and (self.directory/"exchangeInfo.json").exists())
                    or any(self.directory.glob("public-response-*.tmp"))):
                raise ValueError("PUBLIC_ORPHAN_RESPONSE_RECONCILE_NO_REFETCH")
            if time.time() < self.ledger.get("retry_after_epoch", 0):
                raise BlockingIOError("PUBLIC_UPSTREAM_BACKOFF")
            if self.ledger["charged_new_bytes"] + MAX_RESPONSE > MAX_NEW_BYTES:
                raise BlockingIOError("PUBLIC_NEW_DATA_CAPACITY")
            # Unknown process exits retain the full reservation. A crash never
            # turns unobserved network/disk consumption into free quota.
            self.ledger["charged_new_bytes"] += MAX_RESPONSE
            self.ledger["attempts"] += 1
            atomic(self.path, self.ledger)
            wait = max(0.0, self.next_at-self.clock())
        if wait:
            time.sleep(min(wait, .5))
        self.next_at = self.clock()+.5
        start = self.clock();raw = bytearray()
        request = urllib.request.Request(url, method="GET", headers={
            "Accept": "application/json", "Accept-Encoding": "identity", "User-Agent": "quant-fabric-public-readonly-v1"})
        try:
            if self.opener is None:
                temporary = self.directory/("public-response-" + uuid.uuid4().hex + ".tmp")
                child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                    "--state-dir", str(self.directory), "--plan-id", self.plan_id,
                    "--upstream-proxy", self.upstream_proxy, "--fetch-once", "--url", url,
                    "--response-file", str(temporary)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                try:
                    output, _ = child.communicate(timeout=MAX_SECONDS)
                except subprocess.TimeoutExpired:
                    child.kill();child.wait(timeout=5)
                    raise TimeoutError("PUBLIC_HARD_WALL_DEADLINE") from None
                if child.returncode != 0 or len(output) > 1024 or temporary.is_symlink() or not temporary.is_file() or temporary.stat().st_size > MAX_RESPONSE:
                    raise ValueError("PUBLIC_UPSTREAM_CHILD_FAILED")
                info = json.loads(output)
                raw = temporary.read_bytes()
                if info != {"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"status":200}:
                    raise ValueError("PUBLIC_RESPONSE_COPY_CHANGED")
                temporary.unlink()
            else:
                with self.opener.open(request, timeout=10) as response:
                    if response.status != 200 or response.headers.get("Content-Encoding", "identity").lower() != "identity":
                        raise ValueError("PUBLIC_UPSTREAM_RESPONSE")
                    length = response.headers.get("Content-Length")
                    if length is not None and (not length.isdigit() or int(length) > MAX_RESPONSE):
                        raise ValueError("PUBLIC_RESPONSE_BOUND")
                    while True:
                        if self.clock()-start > MAX_SECONDS:
                            raise TimeoutError("PUBLIC_DEADLINE")
                        chunk = response.read(min(65536, MAX_RESPONSE+1-len(raw)))
                        if not chunk:
                            break
                        raw.extend(chunk)
                        if len(raw) > MAX_RESPONSE:
                            raise ValueError("PUBLIC_RESPONSE_BOUND")
            if not raw:
                raise ValueError("PUBLIC_EMPTY_RESPONSE")
            # Require genuine JSON, but return its original bytes unchanged.
            parsed = json.loads(raw)
            if metadata and (not isinstance(parsed, dict) or not isinstance(parsed.get("symbols"), list)):
                raise ValueError("PUBLIC_MARKET_METADATA_SCHEMA")
            raw = bytes(raw)
            with self.lock:
                if metadata:
                    path = self.directory/"exchangeInfo.json";temporary = self.directory/"exchangeInfo.tmp"
                    if path.exists() or temporary.is_symlink():
                        raise ValueError("PUBLIC_METADATA_ALREADY_EXISTS")
                    with temporary.open("wb") as stream:
                        stream.write(raw);stream.flush();os.fsync(stream.fileno())
                    os.replace(temporary, path)
                    self.ledger["cache"] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                self.ledger["charged_new_bytes"] -= MAX_RESPONSE-len(raw)
                self.ledger["observed_new_bytes"] += len(raw)
                self.ledger["success"] += 1;self.ledger["retry_after_epoch"] = 0;atomic(self.path, self.ledger)
            return raw, False
        except Exception:
            with self.lock:
                self.ledger["errors"] += 1
                self.ledger["retry_after_epoch"] = time.time()+min(60, 2**min(self.ledger["errors"], 6))
                atomic(self.path, self.ledger)
            raise


class Handler(BaseHTTPRequestHandler):
    server_version = "QFPublic/1"
    def log_message(self, *args):
        pass  # No headers, query strings, tokens or arbitrary response bodies in logs.

    def reject(self, status):
        self.server.egress.reject()
        self.send_response(status);self.send_header("Content-Length", "0")
        if status == 429:self.send_header("Retry-After", "2")
        self.end_headers()

    def do_GET(self):
        if (any(key.lower() in FORBIDDEN_HEADERS for key in self.headers)
                or self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding")):
            return self.reject(403)
        try:
            url = target(self.path)
        except (ValueError, UnicodeError):
            return self.reject(403)
        try:
            raw, cached = self.server.egress.fetch(url)
        except BlockingIOError:
            return self.reject(429)
        except Exception:
            return self.reject(502)
        self.send_response(200);self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-QF-Public-Cache", "HIT" if cached else "MISS")
        self.end_headers();self.wfile.write(raw)

    def do_POST(self):self.reject(405)
    def do_PUT(self):self.reject(405)
    def do_PATCH(self):self.reject(405)
    def do_DELETE(self):self.reject(405)
    def do_CONNECT(self):self.reject(405)
    def do_HEAD(self):self.reject(405)
    def do_OPTIONS(self):self.reject(405)
    def do_TRACE(self):self.reject(405)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8
    def __init__(self, address, egress):
        self.egress = egress;self.connections = threading.BoundedSemaphore(8)
        super().__init__(address, Handler)

    def process_request(self, request, address):
        if not self.connections.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, address)
        except BaseException:
            self.connections.release();raise

    def get_request(self):
        request, address = super().get_request()
        request.settimeout(5)
        return request, address

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.connections.release()


def fetch_once(args):
    url = target("/" + urllib.parse.quote(args.url, safe=""))
    directory = Path(args.state_dir).resolve()
    destination = Path(args.response_file)
    if (destination.parent.resolve() != directory or destination.exists()
            or not re.fullmatch(r"public-response-[0-9a-f]{32}\.tmp", destination.name)):
        raise ValueError("PUBLIC_RESPONSE_SCRATCH_PATH")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"https": args.upstream_proxy, "http": args.upstream_proxy}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()), NoRedirect())
    request = urllib.request.Request(url, method="GET", headers={"Accept":"application/json",
        "Accept-Encoding":"identity", "User-Agent":"quant-fabric-public-readonly-v1"})
    raw = bytearray()
    with opener.open(request, timeout=10) as response:
        if response.status != 200 or response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("PUBLIC_UPSTREAM_RESPONSE")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdigit() or int(length) > MAX_RESPONSE):
            raise ValueError("PUBLIC_RESPONSE_BOUND")
        while True:
            chunk = response.read(min(65536, MAX_RESPONSE+1-len(raw)))
            if not chunk:break
            raw.extend(chunk)
            if len(raw)>MAX_RESPONSE:raise ValueError("PUBLIC_RESPONSE_BOUND")
    with destination.open("xb") as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    print(json.dumps({"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"status":200}))


def main():
    parser = argparse.ArgumentParser();parser.add_argument("--state-dir", required=True)
    parser.add_argument("--plan-id", required=True);parser.add_argument("--upstream-proxy", required=True)
    parser.add_argument("--fetch-once", action="store_true");parser.add_argument("--url");parser.add_argument("--response-file")
    args = parser.parse_args()
    if args.fetch_once:
        if args.upstream_proxy not in {"http://host.lima.internal:1082", "http://192.168.5.2:1082"}:
            raise ValueError("EXISTING_LOOPBACK_PROXY_ONLY")
        return fetch_once(args)
    # Port exists only on the dedicated internal network; never publish it to
    # a host interface. Docker namespace/egress proof is an adoption requirement.
    service = PublicEgress(args.state_dir, args.plan_id, args.upstream_proxy)
    server = Server(("0.0.0.0", 8080), service)
    print("PUBLIC_PROXY_READY_GET_ONLY", flush=True)
    server.serve_forever(poll_interval=.5)


if __name__ == "__main__":
    main()
