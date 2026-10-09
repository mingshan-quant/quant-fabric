"""One fixed current governance wire request, not a grant/financial ledger.

Subclasses the byte-pinned original final-wire guard. Main must supply real
authorization/CNY-account/runtime qualification; no future target acceptance.
No reset/refund/automatic recovery exists. All persisted rows contain hashes only.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import threading
import time
from datetime import datetime, timezone, timedelta

OLD_SHA = '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'
path = Path(__file__).with_name('outbound_budget_20261005.py')
if hashlib.sha256(path.read_bytes()).hexdigest() != OLD_SHA:
    raise RuntimeError('old_guard_pin')
spec = importlib.util.spec_from_file_location('_fixed_original_budget_guard', path)
old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)

ROOT = Path('/opt/quant-fabric')
STATE = ROOT / '04_reports/governance-receiving-20261009-r1/offpeak-owner-0745'
# Same Owner approval, not a new ticket or a refreshed engineering window.
START = datetime(2026, 10, 8, 23, 45, 34, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 10, 10, 0, 0, tzinfo=timezone.utc)
END = EXPIRES
MAX_SECONDS = 420
# Discount timing/server cancellation are unproven. Full-context PEAK bound is
# the only admitted bound in this version; it exceeds this owner's actual cap.
RESERVED_MICRO_CNY = 2162688
OWNER_CAP_MICRO_CNY = 1600000
OWNER_SOURCE_SHA = '6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c'


def cost_qualification():
    return {'status': 'HELD_PEAK_INPUT_BOUND_EXCEEDS_OWNER_CAP',
        'input_token_bound': 1048576, 'output_token_bound': 8192,
        'peak_input_micro_cny_per_token': 2, 'peak_output_micro_cny_per_token': 8,
        'reserved_micro_cny': RESERVED_MICRO_CNY, 'owner_cap_micro_cny': OWNER_CAP_MICRO_CNY,
        'discount_timing_proven': False, 'server_cancel_proven': False,
        'owner_approval_expires_utc': EXPIRES.isoformat(),
        'obsolete_offpeak_engineering_window_required': False,
        'exact_final_wire_api_token_bound_proven': False, 'provider_send_permitted': False}


def check(ok, why):
    if not ok:
        raise RuntimeError('offpeak_once:' + why)


def strict(raw):
    def unique(pairs):
        value = {}
        for k, v in pairs:
            check(k not in value, 'duplicate_key'); value[k] = v
        return value
    def invalid(value):
        raise RuntimeError('offpeak_once:nonfinite')
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def plain(path, directory=False):
    check(path.is_absolute() and path.resolve() == path, 'physical_path')
    for p in list(reversed(path.parents)) + [path]:
        info = p.lstat()
        check(not stat.S_ISLNK(info.st_mode), 'symlink')
    info = path.lstat()
    check(info.st_uid == os.getuid() and not info.st_mode & 0o077, 'private_owner_mode')
    check(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'type_or_links')
    return info


def read_private(path, maximum):
    before = plain(path)
    with path.open('rb') as stream:
        current = os.fstat(stream.fileno())
        check((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
              (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns), 'opened_identity')
        raw = stream.read(maximum + 1)
    after = plain(path)
    check(len(raw) <= maximum and len(raw) == before.st_size and
        (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
        (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), 'read_changed')
    return raw


def exclusive(directory, name, value):
    raw = (json.dumps(value, sort_keys=True, allow_nan=False) + '\n').encode()
    exclusive_bytes(directory, name, raw)


def exclusive_bytes(directory, name, raw):
    plain(directory, True)
    check(type(raw) is bytes and len(raw) <= 131072, 'artifact_bound')
    fd = os.open(directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def clock_window(now):
    check(now.tzinfo is not None, 'clock_timezone')
    check(now < EXPIRES, 'authorization_expired')
    check(START <= now, 'authorization_not_started')
    # Inspection sends nothing. Any future send needs a PEAK bound, independent
    # of discounts and whether a local timeout can stop server-side generation.


class BudgetGuard(old.BudgetGuard):
    def __init__(self, directory, marker, binding, inspect_only=False):
        check(Path(directory) == STATE, 'fixed_state_directory')
        super().__init__(directory, marker, maximum=1, inspect_only=inspect_only)
        self.binding, self.wall = binding, lambda: datetime.now(timezone.utc)
        self.monotonic_deadline = None
        check(binding.get('schema') == 'main_governance_qualification_20261009_v1', 'qualification_schema')
        check(binding.get('authorization_scope') == 'CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY', 'scope')
        check(binding.get('currency') == 'CNY' and binding.get('provider') == 'deepseek' and
            binding.get('model') == 'deepseek-flash', 'account_route_currency')
        check(binding.get('owner_cap_micro_cny') == OWNER_CAP_MICRO_CNY and
            binding.get('available_micro_cny', -1) >= OWNER_CAP_MICRO_CNY, 'existing_balance')
        check(binding.get('maximum_physical_api') == 8 and binding.get('concurrency') == 1 and
            binding.get('auto_retry') is False and binding.get('auto_recovery') == 0 and
            binding.get('expires_utc') == EXPIRES.isoformat(), 'original_limits')
        check(binding.get('main_verdict') == 'VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME', 'qualification_missing')
        self.refs = []
        check(binding['authorization']['sha256'] == OWNER_SOURCE_SHA, 'current_owner_source')
        for key in ('authorization', 'cny_account', 'runtime', 'resource_binding'):
            ref = binding[key]
            check(set(ref) == {'path', 'sha256'} and isinstance(ref['sha256'], str) and
                len(ref['sha256']) == 64, 'source_ref')
            p = Path(ref['path'])
            check(p.is_relative_to(ROOT), 'source_root')
            raw = read_private(p, 131072)
            check(hashlib.sha256(raw).hexdigest() == ref['sha256'], 'qualification_source_pin')
            self.refs.append((p, ref['sha256']))

    def reserve(self, request):
        clock_window(self.wall())
        check(request.method == 'POST' and request.url.scheme == 'https' and
            request.url.host == 'api.deepseek.com' and request.url.port in (None, 443) and
            request.url.path in ('/chat/completions', '/v1/chat/completions') and
            not request.url.query and not request.url.username and not request.url.password, 'final_route')
        raw = request.read(); check(len(raw) <= 131072, 'input_bytes')
        for p, digest in self.refs:
            check(hashlib.sha256(read_private(p, 131072)).hexdigest() == digest, 'qualification_drift')
        if self.inspect_only:
            # Complete bytes at the final HTTPX seam, including any real SDK
            # additions; no headers/config/env/keys. Private local originals,
            # never automatically exported, truncated or reserialized.
            exclusive_bytes(self.directory, 'final-wire.raw.json', raw)
            exclusive(self.directory, 'final-wire-identity.json', {
                'schema': 'current_governance_final_wire_capture_v1',
                'authorization_sha256': self.binding['authorization']['sha256'],
                'owner_expires_utc': EXPIRES.isoformat(),
                'body_sha256': hashlib.sha256(raw).hexdigest(), 'body_bytes': len(raw),
                'local_private_original': 'final-wire.raw.json',
                'method': request.method, 'host': request.url.host, 'path': request.url.path,
                'physical_send_count': 0, 'provider_send_permitted': False,
                'tokenizer_authenticated': False, 'complete_api_render_verified': False,
                'actual_charge_micro_cny': None,
                'captured_before_compact_profile_validation': True,
                'automatic_retry': False, 'export_body_automatically': False})
        from byte_bpe_bound import compact_wire
        compact_wire(raw, strict)
        body = strict(raw)
        check(isinstance(body, dict) and body.get('model') == 'deepseek-flash', 'model')
        check(body.get('tools') in (None, []) and body.get('tool_choice') in (None, 'none') and
            not any(k in body for k in ('functions', 'function_call')), 'tools')
        limits = [body[k] for k in ('max_tokens', 'max_completion_tokens') if k in body]
        check(len(limits) == 1 and type(limits[0]) is int and 1 <= limits[0] <= 8192, 'output_cap')
        messages = body.get('messages')
        check(isinstance(messages, list) and messages and all(isinstance(m, dict) and
            m.get('role') in ('system', 'user', 'assistant') and not any(k in m for k in
            ('tool_calls', 'function_call', 'tool_call_id')) for m in messages), 'tool_free_messages')
        check(any(m.get('role') == 'user' and isinstance(m.get('content'), str) and
            self.marker in m['content'] for m in messages), 'request_marker')
        check(type(body.get('n', 1)) is int and body.get('n', 1) == 1 and not any(k in body for k in ('best_of', 'suffix')), 'auxiliary_outputs')
        timeout = request.extensions.get('timeout', {})
        check(set(timeout) == {'connect', 'read', 'write', 'pool'} and all(
            type(v) in (int, float) and 0 < v <= MAX_SECONDS for v in timeout.values()), 'wire_timeout')
        if self.inspect_only:
            exclusive(self.directory, 'inspect-request.json', {'method': request.method,
                'host': request.url.host, 'path': request.url.path, 'model': body['model'],
                'body_sha256': hashlib.sha256(raw).hexdigest(), 'body_bytes': len(raw),
                'max_output_tokens': limits[0], 'provider_sent': False})
            raise old.BudgetInspectionComplete()
        # Main qualification text, a local deadline, byte count, tokenizer demo
        # or an offpeak estimate cannot replace a proved API billing input bound.
        check(RESERVED_MICRO_CNY <= OWNER_CAP_MICRO_CNY, 'HELD_PEAK_INPUT_BOUND_EXCEEDS_OWNER_CAP')
        with self.lock:
            check(self.sent == 0, 'second_send')
            clock_window(self.wall())
            # Fixed directory + O_EXCL makes a new process/session/directory alias
            # unable to refill this approval. Partial/fsync failures remain spent.
            exclusive(self.directory, 'physical-send-reservation.json', {
                'schema': 'current_governance_physical_reservation_v1', 'sequence': 1,
                'authorization_sha256': self.binding['authorization']['sha256'],
                'body_sha256': hashlib.sha256(raw).hexdigest(), 'body_bytes': len(raw),
                'reserved_micro_cny': RESERVED_MICRO_CNY, 'owner_cap_micro_cny': OWNER_CAP_MICRO_CNY,
                'actual_charge_micro_cny': None, 'charge_status': 'UNKNOWN_NOT_REFUNDABLE',
                'created_utc': self.wall().isoformat(), 'refund': False, 'automatic_retry': False})
            self.sent = 1
            self.monotonic_deadline = time.monotonic() + MAX_SECONDS

    def install(self):
        import httpx
        super().install()
        previous = httpx.Client._send_single_request
        guard = self
        def send(client, request):
            transport = client._transport_for_url(request.url)
            inner = getattr(transport, '_inner', transport)
            check(type(inner) is httpx.HTTPTransport and getattr(inner._pool, '_retries', None) == 0, 'transport_retry_or_proxy')
            result = previous(client, request)
            class WireStream(ObservedStream, httpx.SyncByteStream):
                pass
            result.stream = WireStream(result.stream, guard, httpx)
            return result
        httpx.Client._send_single_request = send


class ObservedStream:
    def __init__(self, original, guard, httpx):
        self.original, self.guard, self.buf = original, guard, bytearray()

    def __iter__(self):
        for chunk in self.original:
            check(time.monotonic() < self.guard.monotonic_deadline and self.guard.wall() < END, 'response_deadline')
            check(len(self.buf) + len(chunk) <= 2 * 1024 * 1024, 'response_bound')
            self.buf.extend(chunk)
            yield chunk
        observation = provider_observation(bytes(self.buf))
        exclusive(self.guard.directory, 'provider-observation.json', observation)

    def close(self):
        return self.original.close()


def provider_observation(raw):
    try:
        if raw.lstrip().startswith(b'{'):
            values = [strict(raw)]
        else:
            lines = [line[5:].strip() for line in raw.splitlines() if line.startswith(b'data:')]
            check(lines and lines[-1] == b'[DONE]', 'provider_incomplete')
            values = [strict(line) for line in lines if line != b'[DONE]']
        reasons = [c.get('finish_reason') for v in values for c in v.get('choices', []) if c.get('finish_reason') is not None]
        usage = next((v.get('usage') for v in reversed(values) if isinstance(v.get('usage'), dict)), None)
        return {'schema': 'governance_provider_terminal_v1', 'finish_reason': reasons[0] if reasons == ['stop'] else None,
            'raw_sha256': hashlib.sha256(raw).hexdigest(), 'raw_bytes': len(raw),
            'usage': usage, 'actual_charge_micro_cny': None, 'charge_status': 'UNKNOWN',
            'complete_provider_stop': reasons == ['stop']}
    except (RuntimeError, ValueError, KeyError, TypeError):
        return {'schema': 'governance_provider_terminal_v1', 'finish_reason': None,
            'complete_provider_stop': False, 'raw_sha256': hashlib.sha256(raw).hexdigest(),
            'actual_charge_micro_cny': None, 'charge_status': 'UNKNOWN'}


def terminal_qualified(result, observation):
    return isinstance(result, dict) and result.get('completed') is True and result.get('failed') is False and result.get('turn_exit_reason') in (
        'completed', 'end_turn', 'stop', 'text_response(finish_reason=stop)') and observation.get('complete_provider_stop') is True
