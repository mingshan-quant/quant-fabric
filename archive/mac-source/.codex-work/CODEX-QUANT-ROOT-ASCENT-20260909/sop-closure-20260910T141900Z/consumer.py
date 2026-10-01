"""Existing observer epilogue: bounded Drive publishing, never task admission.

Uses the existing publisher, IDs, credential loader and sole-writer lock.
No OAuth bootstrap, approval automation, canonical write or recursive upload.
"""
import json
import signal
import time
from pathlib import Path

from qf_knowledge_publication import native_backend as native
from qf_knowledge_publication import publisher
from qf_knowledge_publication.contract import (
    MISSION, ContractError, bounded_read, load_projection, write_json,
)

BASE = Path('/opt/quant-fabric/04_reports') / MISSION / 'knowledge'
STATE = BASE / 'native-publication'
MANIFEST = BASE / 'publication.json'


def credential_generation():
    # Stat metadata only: the existing native loader validates private contents.
    try:
        s = native.TOKEN.lstat()
        return [s.st_ino, s.st_mtime_ns, s.st_size]
    except FileNotFoundError:
        return None


def tick(directory=STATE, manifest_path=MANIFEST, now=None, generation=credential_generation,
         api_factory=publisher.NativePublicationDrive):
    now = time.time() if now is None else now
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
        if gen is None:
            result['status'] = 'WAIT_GOOGLE_OFFLINE_GRANT'
        elif (last.get('credential_generation') == gen
              and now < last.get('retry_after', 0)):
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
                result['status'] = ('AUTH_OR_ACCESS_FAILURE' if isinstance(exc, native.ApiFailure)
                                    and exc.status in (400, 401, 403) else 'PUBLISH_FAILED')
                result['error_class'] = type(exc).__name__
                result['failures'] = min(8, int(last.get('failures', 0)) + 1)
                delay = 3600 if result['status'] == 'AUTH_OR_ACCESS_FAILURE' else min(3600, 600 * 2 ** (result['failures'] - 1))
                result['retry_after'] = now + delay
                result['next_check_at'] = now + delay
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
