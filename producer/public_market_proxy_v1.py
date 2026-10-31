"""Read-only exchangeInfo replay for one already frozen public input.

The existing proxy's GET/header/connection boundary is retained. There is no
upstream client, downloader, credential, ledger writer or cache-miss fallback.
Host must place this service only on its dedicated internal network without a
published port. Construction/validation does not start a server.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import stat
import threading
import urllib.parse

MAX_RESPONSE = 8_000_000
URL = "https://fapi.binance.com/fapi/v1/exchangeInfo"
ENDPOINT = "http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"
FORBIDDEN_HEADERS = {"authorization","proxy-authorization","x-mbx-apikey","cookie","set-cookie"}


def read_regular(path, maximum):
    path = Path(path)
    if not path.is_absolute() or any(p.is_symlink() for p in (path,*path.parents)):
        raise ValueError("CACHE_PATH")
    fd = os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= maximum:
            raise ValueError("CACHE_REGULAR_BOUND")
        raw = bytearray()
        while len(raw) <= maximum:
            chunk = os.read(fd,min(65536,maximum+1-len(raw)))
            if not chunk:break
            raw.extend(chunk)
        after = os.fstat(fd)
        if (len(raw) != before.st_size or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns or path.stat().st_ino != before.st_ino):
            raise ValueError("CACHE_CHANGED_OR_OVERSIZE")
        return bytes(raw)
    finally:
        os.close(fd)


def document(raw):
    def pairs(rows):
        value = {}
        for key,item in rows:
            if key in value:raise ValueError("CACHE_DUPLICATE_KEY")
            value[key] = item
        return value
    def nonfinite(_):raise ValueError("CACHE_NONFINITE")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=nonfinite)


def target(raw):
    if type(raw) is not str or len(raw) > 2048 or not raw.startswith("/"):
        raise ValueError("PUBLIC_PATH_ONLY")
    value = urllib.parse.unquote(raw[1:],errors="strict")
    if value != URL or "%" in value:raise ValueError("PUBLIC_PATH_ONLY")
    return URL


class FrozenPublicCache:
    def __init__(self, directory, freeze, *, ledger_sha256, freeze_sha256):
        directory = Path(directory)
        frozen_raw = read_regular(freeze,50_000)
        if not re.fullmatch(r"[0-9a-f]{64}",str(freeze_sha256)) or hashlib.sha256(frozen_raw).hexdigest() != freeze_sha256:
            raise ValueError("CACHE_FROZEN_FILE_PIN")
        frozen = document(frozen_raw)
        if type(frozen) is not dict:raise ValueError("CACHE_FROZEN_LEDGER_IDENTITY")
        ledger_raw = read_regular(directory/"ledger.json",50_000)
        if not re.fullmatch(r"[0-9a-f]{64}",str(ledger_sha256)) or hashlib.sha256(ledger_raw).hexdigest() != ledger_sha256:
            raise ValueError("CACHE_ORIGINAL_LEDGER_PIN")
        ledger = document(ledger_raw)
        if type(ledger) is not dict:raise ValueError("CACHE_FROZEN_LEDGER_IDENTITY")
        pin = frozen.get("metadata_sha256")
        if (not re.fullmatch(r"[0-9a-f]{64}",str(pin)) or frozen.get("endpoint") != ENDPOINT
                or not re.fullmatch(r"[0-9a-f]{64}",str(frozen.get("plan_id")))
                or ledger.get("schema_version") != 1 or ledger.get("plan_id") != frozen["plan_id"]
                or ledger.get("max_new_bytes") != 2_000_000_000
                or type(ledger.get("charged_new_bytes")) is not int
                or not 0 <= ledger["charged_new_bytes"] <= ledger["max_new_bytes"]):
            raise ValueError("CACHE_FROZEN_LEDGER_IDENTITY")
        raw = read_regular(directory/"exchangeInfo.json",MAX_RESPONSE)
        if ledger.get("cache") != {"bytes":len(raw),"sha256":pin} or hashlib.sha256(raw).hexdigest() != pin:
            raise ValueError("CACHE_ORIGINAL_BYTES_CHANGED")
        value = document(raw)
        if type(value) is not dict or type(value.get("symbols")) is not list:
            raise ValueError("CACHE_METADATA_SCHEMA")
        self.raw,self.sha256 = raw,pin
        self.freeze_sha256 = hashlib.sha256(frozen_raw).hexdigest()
        self.ledger_sha256 = hashlib.sha256(ledger_raw).hexdigest()

    def fetch(self, url):
        if url != URL:raise ValueError("PUBLIC_PATH_ONLY")
        return self.raw


class Handler(BaseHTTPRequestHandler):
    server_version = "QFPublicCache/1"
    def log_message(self,*args):pass

    def reject(self,status):
        self.send_response(status);self.send_header("Content-Length","0");self.end_headers()

    def do_GET(self):
        if (any(k.lower() in FORBIDDEN_HEADERS for k in self.headers)
                or self.headers.get("Content-Length","0") != "0" or self.headers.get("Transfer-Encoding")):
            return self.reject(403)
        try:raw = self.server.cache.fetch(target(self.path))
        except (ValueError,UnicodeError):return self.reject(403)
        self.send_response(200);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)));self.send_header("X-QF-Public-Cache","HIT")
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
    def __init__(self,address,cache):
        self.cache = cache;self.connections = threading.BoundedSemaphore(8)
        super().__init__(address,Handler)

    def process_request(self,request,address):
        if not self.connections.acquire(blocking=False):return self.shutdown_request(request)
        try:super().process_request(request,address)
        except BaseException:self.connections.release();raise

    def get_request(self):
        request,address = super().get_request();request.settimeout(5)
        return request,address

    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.connections.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir",required=True);parser.add_argument("--freeze",required=True)
    parser.add_argument("--ledger-sha256",required=True);parser.add_argument("--freeze-sha256",required=True)
    args = parser.parse_args()
    if os.environ.get("QF_CACHE_ONLY_INTERNAL_NETWORK") != "1":
        raise ValueError("FIXED_HOST_INTERNAL_NETWORK_REQUIRED")
    cache = FrozenPublicCache(args.cache_dir,args.freeze,ledger_sha256=args.ledger_sha256,freeze_sha256=args.freeze_sha256)
    Server(("0.0.0.0",8080),cache).serve_forever(poll_interval=.5)


if __name__ == "__main__":main()
