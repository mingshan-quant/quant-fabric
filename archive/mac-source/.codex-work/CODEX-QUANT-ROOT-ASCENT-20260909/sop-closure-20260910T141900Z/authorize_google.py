"""Operator-attended Drive-only OAuth bootstrap; default is NO login or listener.

Use only after the Owner elects to attend Google consent. No Hermes approval
automation. Token stays on Hub; no code/token goes into reports or chat.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import stat

from qf_knowledge_publication import native_backend as native, publisher
from qf_knowledge_publication.contract import ContractError, atomic_write, bounded_read, load_projection
from qf_knowledge_publication.consumer import MANIFEST, STATE
from qf_knowledge_publication.reader import identity

SCOPE = 'https://www.googleapis.com/auth/drive'


def client_config(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise ContractError('CLIENT_FILE_MUST_BE_OWNED_PRIVATE_REGULAR_FILE')
    data = json.loads(bounded_read(path))
    d = data.get('installed', {})
    if (not d.get('client_id', '').endswith('.apps.googleusercontent.com')
            or not d.get('client_secret')
            or d.get('auth_uri') != 'https://accounts.google.com/o/oauth2/auth'
            or d.get('token_uri') != 'https://oauth2.googleapis.com/token'):
        raise ContractError('OFFICIAL_DESKTOP_CLIENT_REQUIRED')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-drive', action='store_true',
                        help='Attended consent for Drive read/write, NOT folder-scoped OAuth')
    args = parser.parse_args()
    identity()
    if not native.CLIENT.exists():
        print(json.dumps({'status': 'DESKTOP_OAUTH_CLIENT_REQUIRED',
                          'consent_url_ready': False, 'listening': False,
                          'client_path': str(native.CLIENT)}))
        return 3
    config = client_config(native.CLIENT)
    if not args.authorize_drive:
        print(json.dumps({'status': 'CLIENT_VALID_WAIT_OWNER_ATTENDANCE',
                          'listening': False, 'scope': SCOPE}))
        return 0
    if native.TOKEN.exists() or native.TOKEN.is_symlink():
        raise ContractError('EXISTING_GRANT_NOT_OVERWRITTEN_USE_EXPLICIT_RECOVERY')
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    import google_auth_httplib2
    import httplib2
    def deadline(_signum, _frame):
        raise ContractError('CONSENT_TIMEOUT_NO_AUTOMATIC_RETRY')
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(300)
    with publisher.writer(STATE):
        flow = InstalledAppFlow.from_client_config(config, [SCOPE], autogenerate_code_verifier=True)
        credentials = flow.run_local_server(
            host='127.0.0.1', port=8765, open_browser=False, timeout_seconds=240,
            access_type='offline', prompt='consent', login_hint=native.ACCOUNT,
            authorization_prompt_message='Google Drive consent (read/write, not folder-only): {url}',
            success_message='Google callback received. Close this tab. Hub verification is still required.')
        if not credentials.refresh_token or not credentials.has_scopes([SCOPE]):
            raise ContractError('OFFLINE_DRIVE_GRANT_NOT_PROVEN')
        api = publisher.NativePublicationDrive.__new__(publisher.NativePublicationDrive)
        api.credentials = credentials
        api.service = build('drive', 'v3', cache_discovery=False,
            http=google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=15)))
        _manifest, docs = load_projection(MANIFEST)
        proof = publisher.authenticated_preflight(api, docs)
        if native.TOKEN.exists() or native.TOKEN.is_symlink():
            raise ContractError('GRANT_APPEARED_DURING_CONSENT')
        # atomic_write creates private 0600 files. Only a validated grant is retained.
        atomic_write(native.TOKEN, credentials.to_json().encode())
        print(json.dumps({'status': 'OFFLINE_GRANT_AND_EXISTING_IDS_READ_VERIFIED',
                          'account': native.ACCOUNT, 'scope': SCOPE,
                          'write_tested': False, 'published': False,
                          'next_consumer': 'existing observer qf_knowledge_publication.consumer',
                          'read_proof': proof}, sort_keys=True))
    signal.alarm(0)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({'status': 'AUTH_SETUP_STOPPED', 'error_class': type(exc).__name__,
                          'credential_body_emitted': False, 'automatic_retry': False}))
        raise SystemExit(3)
