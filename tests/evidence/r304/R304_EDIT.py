from pathlib import Path
p=Path('executor/account_native_ordinary.py');s=p.read_text();proto=Path('tests/evidence/r297/R297_BUILD.py')
raw=Path('tests/evidence/r294/R294_TRANSPORT.py').read_text()
helpers=raw[raw.index('class Resolver:'):raw.index('def write_intent(')]
helpers=helpers.replace('class Resolver:', 'class _HistoryResolver:').replace('class DeadlineReader(', 'class _HistoryDeadlineReader(').replace('class SocketAdapter:', 'class _HistorySocketAdapter:').replace('DeadlineReader(self.sock,self.deadline)', '_HistoryDeadlineReader(self.sock,self.deadline)').replace('def strict_chunks(', 'def _history_strict_chunks(')
helpers='import http.client,io,socket,ssl,time\n\n'+helpers+'\n_HISTORY_RESOLVER = _HistoryResolver(ttl=1)\n\n'
needle='class ClosedHistoryPrefetch:'
assert s.count(needle)==1;s=s.replace(needle,helpers+needle)
start=s.index('    @staticmethod\n    def _public_fetch(symbol, since, limit):',s.index(needle));end=s.index('    def collect(self, boundary):',start)
method='''    @staticmethod
    def _public_fetch(symbol, since, limit):
        """One bounded HTTPS fetch; any uncertain failure remains guarded."""
        import urllib.parse
        from email.message import Message
        from urllib.error import HTTPError

        host = 'fapi.binance.com'
        query = urllib.parse.urlencode({'symbol':symbol, 'interval':'1h', 'startTime':since, 'limit':limit})
        path = '/fapi/v1/klines?' + query
        deadline = time.monotonic() + 3
        addresses, problem = _HISTORY_RESOLVER.resolve(host, 443, deadline)
        if problem:
            raise RuntimeError('history_dns_' + problem)
        sock = None
        try:
            for family, kind, proto, _, address in addresses:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('history_connect_deadline')
                candidate = socket.socket(family, kind, proto)
                try:
                    candidate.settimeout(min(2, remaining))
                    candidate.connect(address)
                    sock = candidate
                    break
                except OSError:
                    candidate.close()
            if sock is None:
                raise ConnectionError('history_connect_failed')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('history_tls_deadline')
            sock.settimeout(min(2, remaining))
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('history_send_deadline')
            sock.settimeout(min(2, remaining))
            request = ('GET ' + path + ' HTTP/1.1\\r\\nHost: ' + host
                       + '\\r\\nAccept: application/json\\r\\nConnection: close\\r\\n\\r\\n').encode('ascii')
            sock.sendall(request)
            response = http.client.HTTPResponse(_HistorySocketAdapter(sock, deadline))
            response.begin()
            status, headers = response.status, response.headers
            url = 'https://' + host + path
            if status in (403, 418, 429):
                # The original bank persists these guards directly from headers.
                raise HTTPError(url, status, 'history HTTP status', headers, io.BytesIO())
            limit_bytes = 2_000_000 if status == 200 else 65_536
            lengths = headers.get_all('Content-Length', [])
            encodings = headers.get_all('Transfer-Encoding', [])
            if encodings:
                if (lengths or len(encodings) != 1 or encodings[0].strip().lower() != 'chunked'
                        or response.version != 11 or not response.chunked):
                    raise ValueError('history_framing')
                body = _history_strict_chunks(response.fp, limit_bytes)
            else:
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                        or len(lengths[0]) > 8):
                    raise ValueError('history_framing')
                expected = int(lengths[0])
                if expected > limit_bytes:
                    raise ValueError('history_body_limit')
                body = response.read(limit_bytes + 1)
                if len(body) != expected or response.length != 0:
                    raise ValueError('history_truncated')
            if status != 200:
                normalized = Message()
                normalized['Content-Length'] = str(len(body))
                for retry in headers.get_all('Retry-After', []):
                    normalized['Retry-After'] = retry
                raise HTTPError(url, status, 'history HTTP status', normalized, io.BytesIO(body))
            return json.loads(body, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        finally:
            if sock is not None:
                sock.close()

'''
s=s[:start]+method+s[end:];p.write_text(s)
