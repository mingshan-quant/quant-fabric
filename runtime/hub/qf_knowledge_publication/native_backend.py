#!/usr/bin/env python3
"""Bounded synthetic-marker candidate. Default is read-only preflight.

No general upload input, folder creation, sharing, queue or canonical changes.
Apply is for the main integrator after independent Hub auth acceptance only.
"""
import argparse
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import signal
import sys
import tempfile
import time
sys.dont_write_bytecode = True
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
FOLDER = '19r4lwCLfx6p9HggPqLWTmXv1kClrU70V'
FILE = '1VrB8Z_DMYEVcqKjXLO1aYx9jph_llpYF'
NAME = 'session-auth-marker.txt'
ACCOUNT = 'aba415319@gmail.com'
HERMES_HOME = Path('/opt/quant-fabric/09_configs/hermes')
NATIVE = Path('/opt/quant-fabric/06_services/hermes/hermes-agent/skills/productivity/google-workspace/scripts/google_api.py')
TOKEN = HERMES_HOME / 'google_token.json'
CLIENT = HERMES_HOME / 'google_client_secret.json'

_AUTH_MARKERS = __import__('re').compile(r'\binvalid_(grant|client)\b')


def _exc_chain(exc):
    text, names, retryable, e = [], set(), False, exc
    for _ in range(6):
        if e is None:
            break
        text.append(str(e)); names.add(type(e).__name__)
        retryable = retryable or bool(getattr(e, 'retryable', False))
        e = e.__cause__ or e.__context__
    return ' '.join(text), names, retryable


class Gap(Exception):
    pass

class ApiFailure(Exception):

    def __init__(self, status, transient=False):
        self.status = status
        self.transient = transient
        super().__init__('DRIVE_HTTP_' + str(status))

def marker(revision):
    if type(revision) is not int or not 1 <= revision <= 1000:
        raise Gap('INVALID_REVISION')
    return (MISSION + '\nSynthetic private Drive publication marker.\nRevision: ' + str(revision) + '\nContains no project records, conversation text, credentials or trading data.\n' + 'This is a session connector test, not evidence of unattended Hub authorization.\n').encode('ascii')

def revision_of(content):
    if not isinstance(content, bytes) or len(content) > 512:
        raise Gap('REMOTE_CONTENT_OUT_OF_SCOPE')
    try:
        revision = int(content.decode('ascii').splitlines()[2].removeprefix('Revision: '))
        if marker(revision) == content:
            return revision
    except (ValueError, UnicodeError, IndexError):
        pass
    raise Gap('REMOTE_CONTENT_OUT_OF_SCOPE')

def private_metadata(meta, expected_id, is_folder):
    permissions = meta.get('permissions')
    if meta.get('id') != expected_id or meta.get('shared') is not False or meta.get('driveId') or (meta.get('trashed') is not False) or (meta.get('capabilities', {}).get('canShare') is not True) or (not isinstance(permissions, list)) or (len(permissions) != 1) or (permissions[0].get('type') != 'user') or (permissions[0].get('role') != 'owner'):
        raise Gap('PRIVATE_ACCESS_NOT_VERIFIED')
    if is_folder:
        if meta.get('mimeType') != 'application/vnd.google-apps.folder' or meta.get('name') != MISSION:
            raise Gap('FOLDER_IDENTITY_MISMATCH')
    elif meta.get('parents') != [FOLDER] or meta.get('name') != NAME or meta.get('mimeType') != 'text/plain' or (int(meta.get('size', 513)) > 512):
        raise Gap('FILE_IDENTITY_MISMATCH')

def retry(fn, sleep, attempts=3):
    for attempt in range(attempts):
        try:
            return fn()
        except ApiFailure as exc:
            if not exc.transient or attempt == attempts - 1:
                raise
            sleep(min(4, 2 ** attempt) + random.random() / 10)

def publish(api, revision, sleep=time.sleep):
    """Caller must hold the sole-writer lock. Remote state is authoritative here
    only for this disposable marker, never for project/acceptance authority.
    """
    desired = marker(revision)
    if retry(api.account, sleep) != ACCOUNT:
        raise Gap('ACCOUNT_IDENTITY_MISMATCH')

    def guard():
        private_metadata(retry(lambda: api.metadata(FOLDER), sleep), FOLDER, True)
        private_metadata(retry(lambda: api.metadata(FILE), sleep), FILE, False)
        rows = retry(api.siblings, sleep)
        if rows.get('nextPageToken') or [x.get('id') for x in rows.get('files', [])] != [FILE]:
            raise Gap('DUPLICATE_OR_INCOMPLETE_LIST')

    def current():
        content = retry(api.read, sleep)
        return (revision_of(content), content)
    guard()
    previous, content = current()
    if previous > revision:
        raise Gap('STALE_SOURCE')
    if revision > previous + 1:
        raise Gap('NON_INCREMENTAL_REVISION')
    writes = 0
    for attempt in range(3):
        if content == desired:
            guard()
            if retry(api.read, sleep) != desired:
                raise Gap('READBACK_MISMATCH')
            return {'mission': MISSION, 'file_id': FILE, 'folder_id': FOLDER, 'revision': revision, 'sha256': hashlib.sha256(desired).hexdigest(), 'readback_verified': True, 'outcome': 'UPDATED' if writes else 'DEDUP_NOOP', 'write_attempts': writes, 'payload_class': 'SYNTHETIC_MARKER_ONLY'}
        guard()
        observed, observed_content = current()
        if observed > revision:
            raise Gap('STALE_SOURCE')
        if observed_content == desired:
            content = observed_content
            continue
        writes += 1
        try:
            api.update(desired)
        except ApiFailure as exc:
            if not exc.transient:
                raise
        previous, content = current()
        if previous > revision:
            raise Gap('STALE_SOURCE')
        if content != desired and attempt < 2:
            sleep(min(4, 2 ** attempt) + random.random() / 10)
    if content == desired:
        guard()
        if retry(api.read, sleep) == desired:
            return {'mission': MISSION, 'file_id': FILE, 'folder_id': FOLDER, 'revision': revision, 'sha256': hashlib.sha256(desired).hexdigest(), 'readback_verified': True, 'outcome': 'UPDATED', 'write_attempts': writes, 'payload_class': 'SYNTHETIC_MARKER_ONLY'}
    raise Gap('READBACK_MISMATCH')

def preflight():
    dependencies = {}
    for name in ('googleapiclient', 'google.auth', 'google_auth_httplib2', 'httplib2'):
        try:
            dependencies[name] = importlib.util.find_spec(name) is not None
        except ImportError:
            dependencies[name] = False
    paths = {str(p): p.is_file() for p in (NATIVE, TOKEN, CLIENT)}
    return {'mission': MISSION, 'mode': 'READ_ONLY_PREFLIGHT', 'paths': paths, 'dependencies': dependencies, 'background_auth_verified': False, 'status': 'AUTH_CANDIDATE_REQUIRES_LIVE_REFRESH_AND_READBACK' if TOKEN.is_file() else 'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT'}

class HermesDrive:
    """Use the existing native Google skill and installed Google client libraries.
    Does not bootstrap OAuth or widen stored scopes. Never emits SDK error bodies.
    """

    def __init__(self):
        if not TOKEN.is_file() or not NATIVE.is_file():
            raise Gap('EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT')
        if TOKEN.is_symlink() or TOKEN.stat().st_mode & 63 or TOKEN.stat().st_uid != os.getuid():
            raise Gap('CREDENTIAL_STORAGE_NOT_PRIVATE')
        if TOKEN.stat().st_size > 65536:
            raise Gap('CREDENTIAL_SHAPE_INVALID')
        with TOKEN.open() as stream:
            data = json.load(stream)
        if not all((data.get(k) for k in ('refresh_token', 'client_id', 'client_secret'))):
            raise Gap('REFRESH_CREDENTIAL_INCOMPLETE')
        if data.get('token_uri') != 'https://oauth2.googleapis.com/token':
            raise Gap('TOKEN_ENDPOINT_NOT_APPROVED')
        scopes = data.get('scopes', [])
        if not isinstance(scopes, list) or not set(scopes).intersection({'https://www.googleapis.com/auth/drive', 'https://www.googleapis.com/auth/drive.file'}):
            raise Gap('EXISTING_DRIVE_WRITE_SCOPE_NOT_VERIFIED')
        os.environ['HERMES_HOME'] = str(HERMES_HOME)
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                spec = importlib.util.spec_from_file_location('native_google_api', str(NATIVE))
                native = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(native)
                if native.TOKEN_PATH != TOKEN:
                    raise Gap('NATIVE_AUTH_PATH_MISMATCH')
        except (Exception, SystemExit):
            raise Gap('NATIVE_AUTH_OR_DEPENDENCY_FAILED') from None
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                credentials = native.get_credentials()
        except SystemExit:
            raise Gap('NATIVE_AUTH_OR_DEPENDENCY_FAILED') from None
        except Exception as exc:
            # Distinguish a dead/revoked offline grant (auth, not time-retryable)
            # from dependency faults; scan locally, never log the text.
            text, names, retryable = _exc_chain(exc)
            if _AUTH_MARKERS.search(text) or ('RefreshError' in names and not retryable):
                raise Gap('NATIVE_OFFLINE_REFRESH_FAILED') from None
            if retryable:
                raise Gap('NATIVE_OFFLINE_REFRESH_TRANSIENT') from None
            raise Gap('NATIVE_AUTH_OR_DEPENDENCY_FAILED') from None
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.credentials = credentials
                import httplib2
                from google_auth_httplib2 import AuthorizedHttp
                from googleapiclient.discovery import build
                self.service = build('drive', 'v3', http=AuthorizedHttp(credentials, http=httplib2.Http(timeout=15)), cache_discovery=False)
        except (Exception, SystemExit):
            raise Gap('NATIVE_AUTH_OR_DEPENDENCY_FAILED') from None

    def refresh_readonly(self):
        """Prove the stored offline grant works; never copy it into a receipt."""
        try:
            from google.auth.transport.requests import Request
            request = Request()

            def bounded_request(*args, **kwargs):
                kwargs['timeout'] = 15
                return request(*args, **kwargs)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.credentials.refresh(bounded_request)
            if not self.credentials.valid:
                raise ValueError('not valid')
        except Exception as exc:
            # Transients stay retryable: network-class faults, and google-marked
            # retryable refresh faults (5xx/internal_failure/temporarily_unavailable)
            # that carry no auth marker. Non-transient auth/invalidity stops.
            name = type(exc).__name__
            text, names, retryable = _exc_chain(exc)
            markers = bool(_AUTH_MARKERS.search(text))  # class name alone is not auth here
            networkish = (isinstance(exc, (TimeoutError, OSError))
                          or 'Timeout' in name or 'Transport' in name or 'Connection' in name)
            if (networkish or retryable) and not markers:
                raise Gap('NATIVE_OFFLINE_REFRESH_TRANSIENT') from None
            raise Gap('NATIVE_OFFLINE_REFRESH_FAILED') from None

    def execute(self, request):
        try:
            return request.execute(num_retries=0)
        except Exception as exc:
            status = getattr(getattr(exc, 'resp', None), 'status', 0)
            reason = None
            try:
                reason = json.loads(exc.content)['error']['errors'][0]['reason']
            except Exception:
                pass
            transient = status in {429, 500, 502, 503, 504} or (status == 403 and reason in {'rateLimitExceeded', 'userRateLimitExceeded'})
            if isinstance(exc, (TimeoutError, OSError)):
                transient = True
            raise ApiFailure(status, transient) from None

    def account(self):
        return self.execute(self.service.about().get(fields='user(emailAddress)'))['user']['emailAddress']

    def metadata(self, file_id):
        return self.execute(self.service.files().get(fileId=file_id, fields='id,name,mimeType,size,parents,driveId,shared,trashed,permissions(type,role),capabilities(canShare)'))

    def siblings(self):
        return self.execute(self.service.files().list(q="'%s' in parents and name = '%s' and trashed = false" % (FOLDER, NAME), pageSize=100, fields='files(id),nextPageToken'))

    def read(self):
        return self.execute(self.service.files().get_media(fileId=FILE))

    def update(self, content):
        from googleapiclient.http import MediaIoBaseUpload
        return self.execute(self.service.files().update(fileId=FILE, media_body=MediaIoBaseUpload(io.BytesIO(content), mimetype='text/plain', resumable=False), fields='id'))

@contextmanager
def single_writer(directory):
    if not directory.is_dir() or directory.is_symlink():
        raise Gap('STATE_DIRECTORY_MUST_EXIST')
    lock = directory / 'marker-writer.lock'
    fd = os.open(str(lock), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 384)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Gap('WRITER_BUSY') from None
        yield
    finally:
        os.close(fd)

def receipt(directory, result):
    fd, path = tempfile.mkstemp(prefix='.receipt-', dir=str(directory))
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(result, stream, sort_keys=True, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, str(directory / 'marker-last-verified.json'))
        dirfd = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(path):
            os.unlink(path)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--revision', type=int)
    parser.add_argument('--state-dir', type=Path)
    args = parser.parse_args()
    if not args.apply:
        result = preflight()
        print(json.dumps(result, indent=2))
        return 3 if result['status'].startswith('EXTERNAL') else 0

    def deadline(_signum, _frame):
        raise Gap('RUN_DEADLINE_EXCEEDED')
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(90)
    try:
        if args.state_dir is None:
            raise Gap('EXPLICIT_STATE_DIRECTORY_REQUIRED')
        marker(args.revision)
        with single_writer(args.state_dir):
            result = publish(HermesDrive(), args.revision)
            receipt(args.state_dir, result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (Gap, ApiFailure) as exc:
        print(json.dumps({'status': str(exc), 'readback_verified': False}))
        return 3
    except Exception:
        print(json.dumps({'status': 'UNEXPECTED_FAILURE_REDACTED', 'readback_verified': False}))
        return 4
    finally:
        signal.alarm(0)
if __name__ == '__main__':
    raise SystemExit(main())
