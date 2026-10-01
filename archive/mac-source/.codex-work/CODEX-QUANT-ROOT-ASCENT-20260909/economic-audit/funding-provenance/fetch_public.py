"""At most four static public archive GETs, stdout only on Hub. No REST fallback."""
import base64
import hashlib
import io
import json
from pathlib import Path
import signal
import socket
import ssl
import time
import urllib.error
import urllib.request
import zipfile

ROOT = Path('/opt/quant-fabric')
MONTHS = ('2026-03', '2026-04', '2026-05', '2026-06')
BASE = 'https://data.binance.vision/data/futures/um/monthly/fundingRate/BNBUSDT/'
MAX_ZIP = 65536
MAX_CSV = 131072


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def guard_read_only():
    path = ROOT / '14_ledgers/binance_futures_rate_limit_state.json'
    assert path.stat().st_size < 4_000_000
    raw = path.read_bytes()
    host = json.loads(raw)['hosts']['data.binance.vision']
    now = time.time() * 1000
    assert host['circuit']['state'] == 'closed', 'archive_host_guard_not_closed'
    assert int(host['circuit'].get('ban_until_ms') or 0) <= now
    assert int(host.get('throttle_until_ms') or 0) <= now
    return {'path': str(path), 'sha256': sha(raw), 'host': 'data.binance.vision',
            'circuit': host['circuit']['state'], 'bookkeeping_writes': False}


def timeout(signum, frame):
    raise TimeoutError('archive_wall_deadline')


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert not urllib.request.getproxies(), 'configured_proxy_not_used_or_bypassed'
    signal.signal(signal.SIGALRM, timeout)
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    report = {'schema': 'bounded_official_funding_archive_fetch_v1',
              'hostname': socket.gethostname(), 'fetched_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
              'max_requests': 4, 'rest_requests': 0, 'hub_file_writes': 0,
              'redirects': False, 'retry': False, 'proxy': False, 'archives': []}
    for month in MONTHS:
        name = 'BNBUSDT-fundingRate-' + month + '.zip'
        url = BASE + name
        entry = {'month': month, 'url': url, 'filename': name, 'status': 'NOT_REQUESTED'}
        report['archives'].append(entry)
        start = time.monotonic()
        try:
            entry['guard'] = guard_read_only()
            signal.alarm(15)
            request = urllib.request.Request(url, headers={'User-Agent': 'quant-fabric-bounded-funding-provenance/1', 'Accept-Encoding': 'identity'})
            entry['status'] = 'REQUESTED'
            with opener.open(request, timeout=6) as response:
                assert response.status == 200 and response.geturl() == url
                entry['http_status'] = response.status
                entry['headers'] = {k: response.headers.get(k) for k in ('Content-Length', 'Content-Type', 'ETag', 'Last-Modified', 'Date')}
                length = int(response.headers['Content-Length'])
                assert 0 < length <= MAX_ZIP, 'zip_content_length_bound'
                buffer = bytearray()
                while True:
                    chunk = response.read(min(4096, MAX_ZIP + 1 - len(buffer)))
                    if not chunk:
                        break
                    buffer.extend(chunk)
                    assert len(buffer) <= MAX_ZIP, 'zip_stream_bound'
                raw = bytes(buffer)
                assert len(raw) == length
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members = archive.infolist()
                assert len(members) == 1
                member = members[0]
                assert member.filename == name[:-4] + '.csv' and not member.flag_bits & 1
                assert 0 < member.file_size <= MAX_CSV
                body = archive.read(member)  # ZipFile validates CRC; no filesystem extraction.
                assert len(body) == member.file_size
                entry['csv'] = {'filename': member.filename, 'bytes': len(body), 'sha256': sha(body), 'crc32': member.CRC}
            entry.update(status='PASS', bytes=len(raw), sha256=sha(raw), zip_base64=base64.b64encode(raw).decode())
        except Exception as exc:
            entry.update(status='STOP_NO_RETRY', error_type=type(exc).__name__, http_status=getattr(exc, 'code', entry.get('http_status')))
            break
        finally:
            signal.alarm(0)
            entry['elapsed_seconds'] = round(time.monotonic() - start, 6)
    report['complete'] = len(report['archives']) == 4 and all(a['status'] == 'PASS' for a in report['archives'])
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
