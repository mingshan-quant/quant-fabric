"""Bounded, pinned research input GETs. No generic Worker HTTP changes."""
import errno
import hashlib
import http.client
import json
import math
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
OBS_PHASES = ('prepare', 'open', 'headers', 'read', 'write', 'hash', 'fsync', 'verified')


def safe_code(code):
    fixed = {'unexpected_response', 'byte_limit_or_length_invalid', 'content_encoding_not_identity',
             'byte_limit_exceeded', 'body_truncated', 'sha256_mismatch', 'socket_timeout',
             'connection_interrupted', 'tls_verification_or_protocol_failed', 'dns_temporary_failure',
             'download_failed', 'local_io_failed', 'download_child_input_invalid',
             'download_child_failed', 'download_child_result_invalid', 'attempt_deadline_exceeded',
             'total_deadline_exceeded', 'partial_cleanup_failed', 'download_budget_invalid',
             'download_contract_invalid', 'private_auth_contract_invalid'}
    local = {'path_not_found', 'permission_denied', 'sharing_violation', 'path_exists', 'no_space',
             'path_invalid', 'path_too_long', 'not_directory', 'is_directory', 'read_only',
             'device_error', 'invalid_argument', 'failed'}
    return code if type(code) is str and (code in fixed or code in {'local_io_' + x for x in local}
                                        or re.fullmatch(r'http_[1-5][0-9]{2}', code)) else None


def safe_observation(value):
    """Finite scalar projection only: no URLs, headers, paths or exception text."""
    if type(value) is not dict or value.get('schema') != 'qf_artifact_attempt_observation_v1':
        return None
    result = {'schema': value['schema']}
    for key in ('bytes_received', 'bytes_written', 'declared_content_length'):
        x = value.get(key)
        result[key] = x if type(x) is int and 0 <= x <= 2**53 else None
    x = value.get('http_status')
    result['http_status'] = x if type(x) is int and 100 <= x <= 599 else None
    for key in ('api_source_sha256', 'content_sha256'):
        x = value.get(key)
        result[key] = x if type(x) is str and re.fullmatch(r'[0-9a-f]{64}', x) else None
    x = value.get('transfer_id')
    result['transfer_id'] = x if type(x) is str and re.fullmatch(r'[0-9a-f]{32}', x) else None
    result['identity_basis'] = 'OBSERVED_RESPONSE_HEADERS_NOT_INDEPENDENT_RUNTIME_ATTESTATION'
    for key in ('response_headers_received', 'response_complete', 'integrity_verified', 'fsync_completed'):
        x = value.get(key)
        result[key] = x if type(x) is bool else None
    for key, allowed in {'phase': OBS_PHASES,
                         'content_length_state': ('not_observed', 'absent', 'valid', 'invalid', 'over_limit'),
                         'content_encoding': ('not_observed', 'identity', 'non_identity')}.items():
        x = value.get(key)
        result[key] = x if type(x) is str and x in allowed else None
    def seconds(x):
        return round(x, 6) if type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 86400 else None
    result['child_elapsed_seconds'] = seconds(value.get('child_elapsed_seconds'))
    times = value.get('phase_seconds')
    result['phase_seconds'] = {k: seconds(times.get(k)) for k in OBS_PHASES} if type(times) is dict else None
    return result


def transport_diagnostic(detail):
    """Project even malformed child/error data without echoing arbitrary strings."""
    if type(detail) is not dict:
        return {'schema': 'qf_artifact_transport_diagnostic_v1', 'observation': None}
    result = {'schema': 'qf_artifact_transport_diagnostic_v1'}
    result['code'] = safe_code(detail.get('code'))
    for key, allowed in {'stage': ('manifest', 'bundle'),
                         'phase': OBS_PHASES + ('preflight', 'spawn', 'activate', 'cleanup', 'open_or_read'),
                         'family': ('transport', 'policy', 'integrity', 'local_io')}.items():
        x = detail.get(key)
        result[key] = x if type(x) is str and x in allowed else None
    for key in ('attempts', 'attempt', 'max_attempts', 'bytes'):
        x = detail.get(key)
        result[key] = x if type(x) is int and 0 <= x <= 2**53 else None
    for key, limit in (('errno', 4095), ('winerror', 65535)):
        x = detail.get(key)
        result[key] = x if type(x) is int and 0 <= x <= limit else None
    for key in ('parent_integrity_verified', 'activation_completed'):
        x = detail.get(key)
        result[key] = x if type(x) is bool else None
    x = detail.get('cache_hit')
    result['cache_hit'] = x if type(x) is bool else None
    x = detail.get('mode')
    result['mode'] = x if type(x) is str and x in ('DOWNLOADED_VERIFIED', 'EXISTING_CUSTODY_REVERIFIED_NO_REQUEST') else None
    x = detail.get('sha256')
    result['sha256'] = x if type(x) is str and re.fullmatch(r'[0-9a-f]{64}', x) else None
    for key in ('elapsed_seconds', 'attempt_elapsed_seconds', 'attempt_budget_seconds',
                'total_budget_seconds', 'remaining_budget_seconds'):
        x = detail.get(key)
        result[key] = round(x, 6) if type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 86400 else None
    result['observation'] = safe_observation(detail.get('observation'))
    result['child_observation_available'] = result['observation'] is not None
    events = detail.get('events')
    if type(events) is list:
        result['events'] = [transport_diagnostic({k: v for k, v in event.items() if k != 'events'})
                            for event in events[:3] if type(event) is dict]
    return result


def child_result(raw, max_bytes):
    """The pinned child emits this small protocol; never relay arbitrary JSON."""
    if type(raw) is not str or len(raw) > 16384:
        raise ValueError('child_result_size')
    value = json.loads(raw)
    if type(value) is not dict:
        raise ValueError('child_result_object')
    observation = safe_observation(value.get('observation'))
    if value.get('ok') is True:
        if (type(value.get('bytes')) is not int or not 0 <= value['bytes'] <= max_bytes
                or value.get('phase') != 'verified'):
            raise ValueError('child_success_invalid')
        return dict(ok=True, bytes=value['bytes'], phase='verified', observation=observation)
    code = value.get('code')
    if safe_code(code) is None:
        raise ValueError('child_code_invalid')
    if (value.get('family') not in ('transport', 'policy', 'integrity', 'local_io') or
            value.get('phase') not in OBS_PHASES + ('preflight',) or type(value.get('transient')) is not bool):
        raise ValueError('child_failure_invalid')
    result = dict(failure(value['family'], code, value['phase'], value['transient']), observation=observation)
    for key, limit in (('errno', 4095), ('winerror', 65535)):
        x = value.get(key)
        if type(x) is int and 0 <= x <= limit:
            result[key] = x
    return result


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
    phase = 'prepare'
    received = 0
    started = tick = time.monotonic()
    deadline = started + job['attempt_seconds']
    observation = dict(schema='qf_artifact_attempt_observation_v1',
        bytes_received=0, bytes_written=0, response_headers_received=False,
        http_status=None, declared_content_length=None, content_length_state='not_observed',
        api_source_sha256=None, content_sha256=None, transfer_id=None,
        content_encoding='not_observed', response_complete=False,
        integrity_verified=False, fsync_completed=False)
    timings = {name: 0.0 for name in OBS_PHASES}

    def enter(name):
        nonlocal phase, tick
        current = time.monotonic()
        timings[phase] += max(0, current - tick)
        phase, tick = name, current

    def finish(result):
        current = time.monotonic()
        measured = dict(timings)
        measured[phase] += max(0, current - tick)
        result['observation'] = safe_observation(dict(observation, phase=phase,
            child_elapsed_seconds=max(0, current - started), phase_seconds=measured))
        return result

    def identity_headers(headers):
        for key, header, size in (('api_source_sha256', 'X-QF-API-Source-SHA256', 64),
                                  ('transfer_id', 'X-QF-Transfer-ID', 32),
                                  ('content_sha256', 'X-Content-SHA256', 64)):
            value = headers.get(header)
            credential = job.get('authorization', '').removeprefix('Bearer ')
            if (type(value) is str and re.fullmatch(r'[0-9a-f]{' + str(size) + '}', value)
                    and not (credential and (credential in value or value in credential))):
                observation[key] = value

    try:
        context = ssl.create_default_context(cafile=job['ca_file'])
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
        req = Request(job['url'], method='GET', headers=request_headers(
            job['url'], job['user_agent'], job.get('authorization'), job.get('auth_origin')))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return finish(failure('transport', 'attempt_deadline_exceeded', phase, True))
        enter('open')
        # urllib open includes DNS/connect/TLS/request AND response headers.
        # These are not separately measurable with this existing transport.
        with opener.open(req, timeout=min(30, remaining)) as response:
            enter('headers')
            observation.update(response_headers_received=True, http_status=response.status)
            identity_headers(response.headers)
            if response.status != 200 or response.geturl() != job['url']:
                return finish(failure('policy', 'unexpected_response', phase))
            length = response.headers.get('Content-Length')
            observation['content_length_state'] = 'absent' if length is None else 'invalid'
            if length is not None:
                if not re.fullmatch(r'[0-9]{1,20}', length):
                    return finish(failure('policy', 'byte_limit_or_length_invalid', phase))
                observation['declared_content_length'] = int(length)
                observation['content_length_state'] = 'over_limit' if int(length) > job['max_bytes'] else 'valid'
                if int(length) > job['max_bytes']:
                    return finish(failure('policy', 'byte_limit_or_length_invalid', phase))
            observation['content_encoding'] = 'identity' if response.headers.get('Content-Encoding', 'identity') == 'identity' else 'non_identity'
            if response.headers.get('Content-Encoding', 'identity') != 'identity':
                return finish(failure('policy', 'content_encoding_not_identity', phase))
            # read1 performs at most one underlying read, so a trickling peer
            # cannot reset a full-buffer read indefinitely. Parent bounds all I/O.
            sock = response.fp.raw._sock
            digest = hashlib.sha256()
            enter('write')
            with open(job['temporary'], 'xb') as output:
                while True:
                    enter('read')
                    if response.isclosed() is True:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return finish(failure('transport', 'attempt_deadline_exceeded', phase, True))
                    sock.settimeout(min(30, remaining))
                    block = response.read1(min(CHUNK, job['max_bytes'] - received + 1))
                    if not block:
                        break
                    received += len(block)
                    observation['bytes_received'] = received
                    if received > job['max_bytes']:
                        return finish(failure('policy', 'byte_limit_exceeded', phase))
                    enter('write')
                    written = output.write(block)
                    observation['bytes_written'] += written
                    if written != len(block):
                        raise OSError(errno.EIO, 'short_write')
                    digest.update(block)
                if length is not None and received != int(length):
                    return finish(failure('transport', 'body_truncated', 'read', True))
                observation['response_complete'] = True
                enter('hash')
                if digest.hexdigest() != job['sha256']:
                    return finish(failure('integrity', 'sha256_mismatch', phase))
                observation['integrity_verified'] = True
                enter('fsync')
                output.flush()
                os.fsync(output.fileno())
                observation['fsync_completed'] = True
        enter('verified')
        return finish(dict(ok=True, bytes=received, phase='verified'))
    except Exception as exc:
        if isinstance(exc, HTTPError):
            enter('headers')
            observation.update(response_headers_received=True, http_status=exc.code)
            if exc.headers is not None:
                identity_headers(exc.headers)
        return finish(classify(exc, 'write' if phase == 'fsync' else phase))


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
    if (type(total_seconds) not in (int, float) or not math.isfinite(total_seconds) or total_seconds <= 0
            or type(max_bytes) is not int or max_bytes <= 0):
        raise ArtifactDownloadError(failure('policy', 'download_budget_invalid', 'preflight'))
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
        parent_integrity_verified = False
        activation_completed = False
        observation = None
        attempt_started = clock()
        try:
            # Job construction/observers also consume the existing total budget.
            attempt_seconds = min(attempt_seconds, deadline - clock())
            if attempt_seconds <= 0:
                last = failure('transport', 'total_deadline_exceeded', 'spawn', True)
                break
            job['attempt_seconds'] = attempt_seconds
            event['attempt_budget_seconds'] = attempt_seconds
            proc = run([sys.executable, str(Path(__file__).resolve()), '--fetch'],
                       input=json.dumps(job), capture_output=True, text=True,
                       timeout=attempt_seconds)
            last = child_result(proc.stdout, max_bytes) if proc.returncode == 0 else failure(
                'policy', 'download_child_failed', 'open')
            observation = last.get('observation')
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
                        parent_integrity_verified = True
                        local_phase = 'activate'
                        os.replace(temporary, dest)
                        activation_completed = True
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
        event['observation'] = observation
        event['elapsed_seconds'] = round(clock() - started, 3)
        event['attempt_elapsed_seconds'] = round(max(0, clock() - attempt_started), 6)
        event['remaining_budget_seconds'] = max(0, deadline - clock())
        event['child_observation_available'] = observation is not None
        event['parent_integrity_verified'] = parent_integrity_verified
        event['activation_completed'] = activation_completed
        events.append(event)
        if observe:
            observe(dict(event))
        if last.get('ok'):
            return dict(stage=stage, attempts=attempt, events=events,
                        mode='DOWNLOADED_VERIFIED', cache_hit=False,
                        sha256=sha256, bytes=verified_bytes,
                        elapsed_seconds=max(0, clock() - started),
                        total_budget_seconds=total_seconds)
        if not last.get('transient'):
            break
    detail = dict(last, stage=stage, attempts=len(events), events=events,
                  elapsed_seconds=max(0, clock() - started),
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
