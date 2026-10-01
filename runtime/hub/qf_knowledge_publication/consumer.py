"""Existing observer epilogue: bounded Drive publishing, never task admission.

Uses the existing publisher, IDs, credential loader and sole-writer lock.
No OAuth bootstrap, approval automation, canonical write or recursive upload.
"""
import datetime
import json
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from qf_knowledge_publication import native_backend as native
from qf_knowledge_publication import publisher
from qf_knowledge_publication.runtime import snapshot as runtime_snapshot
from qf_knowledge_publication.contract import (
    MISSION, ContractError, bounded_read, load_projection, write_json,
)

BASE = Path('/opt/quant-fabric/04_reports') / MISSION / 'knowledge'
STATE = BASE / 'native-publication'
MANIFEST = BASE / 'publication.json'

# Auth-class failures are NOT time-retryable: with the stored credential unchanged
# they cannot heal, so retries are suspended until the credential file changes
# (credential_generation). Transient/network failures keep bounded backoff below.
AUTH_GAP_REASONS = {'NATIVE_OFFLINE_REFRESH_FAILED'}
NOTIFY_TARGET = 'qqbot:D413397991F47431DAFB1CD67D461DEF'
HERMES_BIN = '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes'
HERMES_HOME_DIR = '/opt/quant-fabric/09_configs/hermes'
SEND_SENTINEL = Path(HERMES_HOME_DIR) / '.knowledge-notices-enabled'
RENEWAL_REMINDER_AFTER_DAYS = 6.0
TEXT_AUTH = ('知识发布链需要续授权：Google 令牌已失效（invalid_grant），发布已按设计安全挂起、待发原件保全。'
             '您准备好时回复本会话，我会提供一条当时有效的授权链接（流程同 R68）。')
TEXT_RECOVERED = '知识发布链已恢复：续授权换码成功，发布与读回通过，无需进一步操作。'
TEXT_RENEWAL = ('提醒（一次性）：Google 刷新令牌预计临近其有效期（按当前适用条件约 7 天，估计 10-01/02 前后失效，'
                '非精确承诺）。若到点失效，发布链会安全挂起、原件保全；您准备操作时回复，我提供当时有效的授权链接。')
_AUTH_MARKERS = re.compile(r'\binvalid_(grant|client)\b')


ISSUED_AT_SOURCE = Path('/opt/quant-fabric/04_reports/knowledge_publication_20260916/publication-state.json')


def _issuance_key():
    """Stable identity of the current refresh-token issuance (the recorded issued_at), so the
    renewal reminder fires once per issuance. The file mtime/generation is volatile (rewritten on
    every access-token refresh) and cannot anchor a once-only marker."""
    try:
        return str(json.loads(ISSUED_AT_SOURCE.read_text())['token_lifecycle']['issued_at'])
    except Exception:
        return None


def _credential_age_days(now):
    """Age of the refresh-token generation for the renewal reminder. The token FILE mtime is
    rewritten by the native skill on every access-token refresh (google_api.get_credentials
    saves after refresh), so mtime cannot anchor renewal timing; use the recorded issuance
    time (publication-state token_lifecycle.issued_at). Fallback: file mtime."""
    try:
        issued = json.loads(ISSUED_AT_SOURCE.read_text())['token_lifecycle']['issued_at']
        return (now - datetime.datetime.fromisoformat(issued.replace('Z', '+00:00')).timestamp()) / 86400.0
    except Exception:
        try:
            return (now - native.TOKEN.stat().st_mtime) / 86400.0
        except OSError:
            return None


def _chain(exc):
    text, names, retryable, auth_gap, e = [], set(), False, False, exc
    for _ in range(6):
        if e is None:
            break
        text.append(str(e)); names.add(type(e).__name__)
        retryable = retryable or bool(getattr(e, 'retryable', False))
        if isinstance(e, native.Gap) and str(e) in AUTH_GAP_REASONS:
            auth_gap = True
        e = e.__cause__ or e.__context__
    return ' '.join(text), names, retryable, auth_gap


def auth_failure(exc):
    # Sustained-transient classes (rate-limit 403, retryable refresh faults) keep
    # bounded retry; only non-transient auth classes suspend.
    if (isinstance(exc, native.ApiFailure)
            and getattr(exc, 'status', None) in (400, 401, 403)
            and not getattr(exc, 'transient', False)):
        return True
    if isinstance(exc, native.Gap) and str(exc) in AUTH_GAP_REASONS:
        return True
    text, names, retryable, auth_gap = _chain(exc)
    if auth_gap:
        return True
    if retryable and not _AUTH_MARKERS.search(text):
        return False
    return bool(_AUTH_MARKERS.search(text)) or 'RefreshError' in names


def _send_notice(text, allow=False):
    """Best-effort single notification via the existing hermes send path (no secrets).

    Hard gates: only production contexts (allow=True) AND the explicit enable
    sentinel may reach the real channel; simulated/test flows are structurally
    unable to send even if they call this function directly.
    """
    if not allow or not SEND_SENTINEL.exists():
        return False
    path = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='qf-notice-',
                                         suffix='.txt', delete=False) as handle:
            handle.write(text)
            path = handle.name
        env = dict(os.environ)
        env['HERMES_HOME'] = HERMES_HOME_DIR
        proc = subprocess.run([HERMES_BIN, 'send', '--to', NOTIFY_TARGET, '--file', path, '--json'],
                              capture_output=True, text=True, timeout=20, env=env)
        try:
            payload = json.loads(proc.stdout or '{}')
        except Exception:
            payload = {}
        return proc.returncode == 0 and payload.get('success') is True
    except Exception:
        return False
    finally:
        if path:
            try:
                os.unlink(path)
            except Exception:
                pass


def _maybe_notices(result, last, now):
    """Marker-driven notices: due until CONFIRMED (retry across ticks); observation
    markers (suspended_gen) persist immediately; no repeats once confirmed."""
    gen = result.get('credential_generation')
    gen_key = str(gen) if gen else None
    known = dict(last.get('notices') or {})
    status = result.get('status')
    shots = []
    if gen_key:
        if status == 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED':
            if known.get('suspended_gen') != gen_key:
                known['suspended_gen'] = gen_key
            if known.get('auth_notice_confirmed_for') != gen_key:
                shots.append(('auth_suspended', 'auth_notice_confirmed_for', gen_key, TEXT_AUTH))
        if (status == 'VERIFIED' and known.get('suspended_gen')
                and known.get('suspended_gen') != gen_key
                and known.get('recovery_confirmed_for') != gen_key):
            shots.append(('recovered', 'recovery_confirmed_for', gen_key, TEXT_RECOVERED))
        age_days = _credential_age_days(now)
        renew_key = _issuance_key() or gen_key
        if (age_days is not None and age_days >= RENEWAL_REMINDER_AFTER_DAYS
                and status != 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED'
                and known.get('renewal_reminder_for') != renew_key):
            shots.append(('renewal_reminder', 'renewal_reminder_for', renew_key, TEXT_RENEWAL))
    result['notices'] = known
    return shots


def _confirm_auth_failure():
    """Real read-only refresh probe: True only if the SAME stored credential really
    fails with an auth-class error right now (never notify on state inference alone)."""
    try:
        api = publisher.NativePublicationDrive()
        api.refresh_readonly()
        return False
    except native.Gap as exc:
        return str(exc) == 'NATIVE_OFFLINE_REFRESH_FAILED'
    except Exception:
        return False


def _apply_notices(result, last, now, allow_send=False):
    """Send due notices; confirmation markers persist only on successful send, so an
    unconfirmed notice keeps retrying on later ticks (existing 10-minute cadence).

    allow_send is True only for the production state dir (see tick); combined with
    the per-state single-writer flock, an event is sent at most once across
    concurrent processes, and simulated flows cannot reach the channel at all.
    """
    fired = _maybe_notices(result, last, now)
    notices = dict(result.get('notices') or {})
    for kind, marker, value, text in fired:
        if not allow_send:
            continue
        if kind == 'auth_suspended' and not _confirm_auth_failure():
            result.setdefault('notice_results', {})['auth_suspended_probe_not_failing'] = True
            continue
        if _send_notice(text, allow=allow_send):
            notices[marker] = value
            result.setdefault('notice_results', {})[kind] = True
    result['notices'] = notices
    return bool(fired)


def credential_generation():
    # Stat metadata only: the existing native loader validates private contents.
    try:
        s = native.TOKEN.lstat()
        return [s.st_ino, s.st_mtime_ns, s.st_size]
    except FileNotFoundError:
        return None


def tick(directory=STATE, manifest_path=MANIFEST, now=None, generation=credential_generation,
         api_factory=publisher.NativePublicationDrive, allow_send=None, environment_probe=None):
    now = time.time() if now is None else now
    if allow_send is None:
        allow_send = Path(directory).resolve() == Path(STATE).resolve()
    with publisher.writer(directory):
        last_path = directory / 'consumer-state.json'
        last = json.loads(bounded_read(last_path)) if last_path.exists() else {}
        if last and (last.get('schema') != 'knowledge-consumer/v1' or last.get('mission') != MISSION):
            raise ContractError('CONSUMER_STATE_IDENTITY_REJECTED')
        gen = generation()
        result = {'schema': 'knowledge-consumer/v1', 'mission': MISSION,
                  'observed_at': now, 'canonical': False, 'published': False,
                  'readback_verified': False, 'credential_generation': gen,
                  'attempts': last.get('attempts', 0), 'failures': 0,
                  'next_check_at': now + 600, 'owner_notification': False}
        # Missing packages cannot heal by refreshing OAuth or waiting an hour.
        # Re-evaluate locally each tick; no network attempt until repaired.
        environment = (environment_probe() if environment_probe is not None else
                       runtime_snapshot(native.NATIVE) if api_factory is publisher.NativePublicationDrive else
                       {'fingerprint': 'isolated-api-fixture', 'unavailable': []})
        result['runtime'] = environment
        runtime_changed = last.get('runtime', {}).get('fingerprint') != environment['fingerprint']
        if (environment.get('unavailable')
                and not (last.get('status') == 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED'
                         and last.get('credential_generation') == gen)):
            result.update(status='DEPENDENCY_BLOCKED', auth_state='NOT_PROBED',
                          failures=last.get('failures', 0), next_check_at=None,
                          resume_condition='publication_runtime_dependencies_available')
            result['notices'] = dict(last.get('notices') or {})
            result['auth_events'] = list(last.get('auth_events') or [])
            write_json(last_path, result)
            return result
        if gen is None:
            result['status'] = 'WAIT_GOOGLE_OFFLINE_GRANT'
        elif (last.get('status') == 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED'
              and last.get('credential_generation') == gen):
            held = dict(last, status='AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                        observed_at=now, published=False, readback_verified=False)
            held['auth_state'] = 'CREDENTIAL_INVALID'
            if _apply_notices(held, last, now, allow_send=allow_send):
                write_json(last_path, held)
            return held
        elif (last.get('credential_generation') == gen
              and not runtime_changed
              and now < (last.get('retry_after') or 0)):
            return dict(last, status='BACKOFF', observed_at=now,
                        published=False, readback_verified=False,
                        prior_status=last.get('status'))
        else:
            result['attempts'] += 1
            try:
                # A coherent, explicit snapshot; later source changes wait one tick.
                manifest, docs = load_projection(manifest_path)
                if len(docs) != 1 or docs[0]['drive_file_id'] != '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg':
                    raise ContractError('FIXED_PUBLICATION_BINDING_REQUIRED')
                api = api_factory()
                publisher.authenticated_preflight(api, docs)
                path = directory / 'publication-state.json'
                state = json.loads(bounded_read(path)) if path.exists() else {}
                proof = publisher.publish_projection(api, manifest, docs, state,
                                                      lambda value: write_json(path, value))
                write_json(directory / 'publication-last-verified.json', proof)
                result.update(status='VERIFIED', readback_verified=True,
                              published=any(x['outcome'] == 'UPDATED' for x in proof['documents']),
                              revision=manifest['revision'],
                              documents=proof['documents'])
            except Exception as exc:
                # Never log SDK responses or credential-bearing exception strings.
                result['error_class'] = type(exc).__name__
                if isinstance(exc, native.Gap):
                    result['error_reason'] = str(exc)[:120]
                result['failures'] = min(8, int(last.get('failures', 0)) + 1)
                if auth_failure(exc):
                    result['status'] = 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED'
                    result['resume_condition'] = 'credential_generation_change'
                    result['next_check_at'] = None
                else:
                    result['status'] = 'PUBLISH_FAILED'
                    delay = min(3600, 600 * 2 ** (result['failures'] - 1))
                    result['retry_after'] = now + delay
                    result['next_check_at'] = now + delay
        result['auth_state'] = ('AUTHENTICATED' if result.get('status') == 'VERIFIED'
                                else result.get('auth_state') or 'UNKNOWN')
        events = list(last.get('auth_events') or [])
        new_state = result['auth_state']
        prev_state = last.get('auth_state') or ('AUTHENTICATED' if last.get('status') == 'VERIFIED' else None)
        if new_state != prev_state:
            events.append({'at': now, 'auth_state': new_state,
                           'generation': result.get('credential_generation')})
            result['auth_events'] = events[-10:]
        _apply_notices(result, last, now, allow_send=allow_send)
        write_json(last_path, result)
        return result


def main():
    def deadline(_signal, _frame):
        raise ContractError('BOUNDED_PUBLICATION_DEADLINE')
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(25)
    try:
        result = tick()
    except Exception as exc:
        result = {'status': 'CONSUMER_FAILED', 'error_class': type(exc).__name__,
                  'canonical': False, 'published': False, 'readback_verified': False}
    finally:
        signal.alarm(0)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
