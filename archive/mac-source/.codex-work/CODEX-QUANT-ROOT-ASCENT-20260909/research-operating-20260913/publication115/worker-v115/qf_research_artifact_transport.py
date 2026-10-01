"""Bounded, pinned research input GETs. No generic Worker HTTP changes."""
import errno
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener

RETRY_HTTP = {500, 502, 503, 504}
CHUNK = 64 * 1024


class ArtifactDownloadError(RuntimeError):
    def __init__(self, detail):
        self.detail = detail
        super().__init__(detail['code'])


def failure(family, code, phase, transient=False):
    return dict(family=family, code=code, phase=phase, transient=transient)


def classify_local_oserror(exc, phase):
    """Finite local codes plus bounded numeric OS evidence, never exception text."""
    number = getattr(exc, 'errno', None)
    native = getattr(exc, 'winerror', None)
    number = number if type(number) is int and 0 <= number <= 4095 else None
    native = native if type(native) is int and 0 <= native <= 65535 else None
    native_codes = {2: 'path_not_found', 3: 'path_not_found', 5: 'permission_denied',
                    32: 'sharing_violation', 33: 'sharing_violation',
                    80: 'path_exists', 183: 'path_exists', 112: 'no_space',
                    123: 'path_invalid', 206: 'path_too_long', 267: 'not_directory'}
    posix_codes = {errno.ENAMETOOLONG: 'path_too_long', errno.ENOENT: 'path_not_found',
                   errno.EACCES: 'permission_denied', errno.EPERM: 'permission_denied',
                   errno.EEXIST: 'path_exists', errno.ENOSPC: 'no_space',
                   errno.ENOTDIR: 'not_directory', errno.EISDIR: 'is_directory',
                   errno.EROFS: 'read_only', errno.EIO: 'device_error',
                   errno.EINVAL: 'invalid_argument'}
    reason = native_codes.get(native, posix_codes.get(number, 'failed'))
    return dict(failure('local_io', 'local_io_' + reason, phase),
                os_error=reason, errno=number, winerror=native)


def classify(exc, phase):
    if isinstance(exc, OSError) and phase in {'write', 'activate', 'cleanup', 'hash', 'spawn'}:
        return classify_local_oserror(exc, phase)
    if isinstance(exc, HTTPError):
        return failure('transport' if exc.code in RETRY_HTTP else 'policy',
                       'http_' + str(exc.code), phase, exc.code in RETRY_HTTP)
    if isinstance(exc, URLError):
        return classify(exc.reason, phase)
    if isinstance(exc, ssl.SSLError):
        return failure('integrity', 'tls_verification_or_protocol_failed', phase)
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return failure('transport', 'socket_timeout', phase, True)
    if isinstance(exc, (ConnectionError, http.client.IncompleteRead,
                        http.client.RemoteDisconnected)):
        return failure('transport', 'connection_interrupted', phase, True)
    if isinstance(exc, socket.gaierror) and exc.errno == socket.EAI_AGAIN:
        return failure('transport', 'dns_temporary_failure', phase, True)
    return failure('local_io' if phase in {'write', 'activate'} else 'policy',
                   'local_io_failed' if phase in {'write', 'activate'} else 'download_failed', phase)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_headers(url, user_agent, authorization=None, auth_origin=None):
    """Private credentials stay on this pinned Hub route, never generic GETs."""
    headers = {'User-Agent': user_agent, 'Accept-Encoding': 'identity'}
    actual = urlsplit(url)
    private = actual.path.startswith('/api/research-artifact/private/')
    if private or authorization is not None or auth_origin is not None:
        expected = urlsplit(auth_origin or '')
        valid = (
            private and actual.scheme == expected.scheme == 'https'
            and actual.hostname and actual.hostname == expected.hostname
            and (actual.port or 443) == (expected.port or 443)
            and not actual.username and not actual.password and not actual.query and not actual.fragment
            and not expected.username and not expected.password and not expected.query and not expected.fragment
            and expected.path in {'', '/'}
            and re.fullmatch(r'/api/research-artifact/private/[0-9a-f]{64}/qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.json', actual.path)
            and isinstance(authorization, str) and len(authorization) <= 4096
            and re.fullmatch(r'Bearer [\x21-\x7e]+', authorization)
        )
        if not valid:
            raise ValueError('private_auth_contract')
        headers['Authorization'] = authorization
    return headers


def fetch_once(job):
    """Isolated child: the parent kills/reaps stalled DNS, TLS or body reads."""
    phase = 'open'
    received = 0
    try:
        context = ssl.create_default_context(cafile=job['ca_file'])
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
        req = Request(job['url'], method='GET', headers=request_headers(
            job['url'], job['user_agent'], job.get('authorization'), job.get('auth_origin')))
        deadline = time.monotonic() + job['attempt_seconds']
        with opener.open(req, timeout=min(30, job['attempt_seconds'])) as response:
            if response.status != 200 or response.geturl() != job['url']:
                return failure('policy', 'unexpected_response', phase)
            length = response.headers.get('Content-Length')
            if length is not None and (not re.fullmatch(r'[0-9]+', length)
                                       or int(length) > job['max_bytes']):
                return failure('policy', 'byte_limit_or_length_invalid', phase)
            if response.headers.get('Content-Encoding', 'identity') != 'identity':
                return failure('policy', 'content_encoding_not_identity', phase)
            # read1 performs at most one underlying read, so a trickling peer
            # cannot reset a full-buffer read indefinitely. Parent bounds all I/O.
            sock = response.fp.raw._sock
            digest = hashlib.sha256()
            phase = 'write'
            with open(job['temporary'], 'xb') as output:
                while True:
                    phase = 'read'
                    if response.isclosed() is True:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError()
                    sock.settimeout(min(30, remaining))
                    block = response.read1(min(CHUNK, job['max_bytes'] - received + 1))
                    if not block:
                        break
                    received += len(block)
                    if received > job['max_bytes']:
                        return failure('policy', 'byte_limit_exceeded', phase)
                    phase = 'write'
                    output.write(block)
                    digest.update(block)
                if length is not None and received != int(length):
                    return failure('transport', 'body_truncated', 'read', True)
                phase = 'hash'
                if digest.hexdigest() != job['sha256']:
                    return failure('integrity', 'sha256_mismatch', phase)
                phase = 'write'
                output.flush()
                os.fsync(output.fileno())
        return dict(ok=True, bytes=received, phase='verified')
    except Exception as exc:
        return classify(exc, phase)


def download_atomic(url, dest, sha256, *, stage, ca_file, user_agent,
                    max_bytes, total_seconds, observe=None, _run=None, _clock=None,
                    authorization=None, auth_origin=None):
    """At most 3 byte-identical GETs; hash/policy/local failures never retry.

    subprocess.run kills AND waits on timeout; no future, background fetch or
    abandoned socket survives the budget. Only the parent activates a verified file.
    """
    run = _run or subprocess.run
    clock = _clock or time.monotonic
    started = clock()
    deadline = started + total_seconds
    events = []
    dest = Path(dest)
    if not re.fullmatch(r'[0-9a-f]{64}', sha256) or stage not in {'manifest', 'bundle'}:
        raise ArtifactDownloadError(failure('policy', 'download_contract_invalid', 'preflight'))
    try:
        request_headers(url, user_agent, authorization, auth_origin)
    except (ValueError, TypeError):
        raise ArtifactDownloadError(failure('policy', 'private_auth_contract_invalid', 'preflight')) from None
    last = failure('transport', 'total_deadline_exceeded', 'open', True)
    for attempt in range(1, 4):
        remaining = deadline - clock()
        if remaining <= 0:
            break
        temporary = dest.with_name('.' + dest.name + '.' + uuid.uuid4().hex + '.partial')
        attempt_seconds = min(remaining, 45 if stage == 'manifest' else 120)
        event = dict(stage=stage, attempt=attempt, phase='open', max_attempts=3)
        if observe:
            observe(dict(event))
        job = dict(url=url, temporary=str(temporary), sha256=sha256,
                   ca_file=ca_file, user_agent=user_agent, max_bytes=max_bytes,
                   attempt_seconds=attempt_seconds)
        if authorization is not None:
            # stdin only: no credential in argv, receipts, observer events or disk.
            job.update(authorization=authorization, auth_origin=auth_origin)
        local_phase = 'spawn'
        verified_bytes = 0
        try:
            proc = run([sys.executable, str(Path(__file__).resolve()), '--fetch'],
                       input=json.dumps(job), capture_output=True, text=True,
                       timeout=attempt_seconds)
            last = json.loads(proc.stdout) if proc.returncode == 0 else failure(
                'policy', 'download_child_failed', 'open')
            local_phase = 'hash'
            if last.get('ok'):
                if clock() >= deadline:
                    last = failure('transport', 'total_deadline_exceeded', 'read', True)
                elif temporary.stat().st_size > max_bytes:
                    last = failure('policy', 'byte_limit_exceeded', 'hash')
                else:
                    digest = hashlib.sha256()
                    with temporary.open('rb') as handle:
                        for block in iter(lambda: handle.read(CHUNK), b''):
                            digest.update(block)
                    if digest.hexdigest() != sha256:
                        last = failure('integrity', 'sha256_mismatch', 'hash')
                    elif clock() >= deadline:
                        last = failure('transport', 'total_deadline_exceeded', 'hash', True)
                    else:
                        verified_bytes = temporary.stat().st_size
                        local_phase = 'activate'
                        os.replace(temporary, dest)
        except subprocess.TimeoutExpired:
            last = failure('transport', 'attempt_deadline_exceeded', 'open_or_read', True)
        except (ValueError, TypeError):
            last = failure('policy', 'download_child_result_invalid', 'open')
        except OSError as exc:
            last = classify_local_oserror(exc, local_phase)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as exc:
                last = classify_local_oserror(exc, 'cleanup')
                last['code'] = 'partial_cleanup_failed'
        event.update(last)
        event['elapsed_seconds'] = round(clock() - started, 3)
        events.append(event)
        if observe:
            observe(dict(event))
        if last.get('ok'):
            return dict(stage=stage, attempts=attempt, events=events,
                        sha256=sha256, bytes=verified_bytes,
                        total_budget_seconds=total_seconds)
        if not last.get('transient'):
            break
    detail = dict(last, stage=stage, attempts=len(events), events=events,
                  total_budget_seconds=total_seconds, engine_started=False,
                  economic_outcome=False,
                  retryable_same_economic_intent_only=bool(last.get('transient')))
    raise ArtifactDownloadError(detail)


if __name__ == '__main__':
    if sys.argv[1:] != ['--fetch']:
        raise SystemExit(2)
    try:
        result = fetch_once(json.loads(sys.stdin.read(16384)))
    except Exception:
        result = failure('policy', 'download_child_input_invalid', 'preflight')
    print(json.dumps(result, sort_keys=True))
