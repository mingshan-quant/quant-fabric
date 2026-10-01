def sanitize_worker_reported_http_health(value):
    """Bound untrusted diagnostics; neither health nor validity grants authority."""
    result = {'provenance': 'SELF_REPORTED', 'validation_status': 'NOT_PROVIDED',
              'reported_status': 'unknown'}
    if value is None:
        return result
    result['validation_status'] = 'INVALID'
    if type(value) is not dict:
        return dict(result, invalid_fields=['payload_type'])
    if len(value) > 16:
        return dict(result, invalid_fields=['payload_size'])
    paths = {path: path for path in (
        '/api/node/register', '/api/node/heartbeat', '/api/task/claim', '/api/task/result')}
    paths.update({path + ':tls_fallback': path for path in (
        '/api/node/register', '/api/node/heartbeat')})
    failure_types = {'', 'TimeoutError', 'URLError', 'HTTPError', 'ConnectionError',
        'ConnectionResetError', 'ConnectionAbortedError', 'ConnectionRefusedError',
        'BrokenPipeError', 'SSLError', 'SSLCertVerificationError', 'RemoteDisconnected',
        'IncompleteRead', 'OSError', 'JSONDecodeError', 'ValueError'}
    allowed = {'status', 'last_success_at', 'last_failure_at', 'last_success_path',
        'last_failure_path', 'last_failure_type', 'consecutive_failures', 'api_timeout_sec',
        'last_failure'}
    invalid = set()
    if any(type(key) is not str or key not in allowed for key in value):
        invalid.add('unknown_fields')
    status = value.get('status')
    if type(status) is str and status in {'unknown', 'ok', 'degraded'}:
        result['reported_status'] = status
    else:
        invalid.add('status')
    for key, minimum, maximum in (('consecutive_failures', 0, 1000000), ('api_timeout_sec', 1, 3600)):
        if key not in value and key == 'api_timeout_sec':
            continue
        item = value.get(key)
        if type(item) is int and minimum <= item <= maximum:
            result[key] = item
        else:
            invalid.add(key)
    for key in ('last_success_path', 'last_failure_path'):
        if key not in value:
            continue
        item = value[key]
        if type(item) is str and len(item) <= 64 and (item == '' or item in paths):
            result[key] = paths.get(item, '')
        else:
            invalid.add(key)
    for key in ('last_success_at', 'last_failure_at'):
        if key not in value:
            continue
        item = value[key]
        if item == '' and type(item) is str:
            result[key] = ''
            continue
        try:
            if (type(item) is not str or len(item) > 32 or not re.fullmatch(
                r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
                r'(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})', item)):
                raise ValueError('invalid_reported_time')
            result[key] = datetime.fromisoformat(item.replace('Z', '+00:00')).astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError, OverflowError):
            invalid.add(key)
    if 'last_failure_type' in value:
        item = value['last_failure_type']
        if type(item) is str and len(item) <= 32 and item in failure_types:
            result['last_failure_type'] = item
        else:
            invalid.add('last_failure_type')
    # The Worker sends raw exception text; never copy, stringify or hash it.
    if 'last_failure' in value:
        item = value['last_failure']
        if type(item) is not str or len(item) > 500:
            invalid.add('redacted_error_size_or_type')
    if result['reported_status'] == 'ok' and (
        result.get('consecutive_failures') != 0 or not result.get('last_success_at')
        or not result.get('last_success_path')
    ):
        invalid.add('status_consistency')
    if result['reported_status'] == 'degraded' and (
        not result.get('consecutive_failures') or not result.get('last_failure_at')
        or not result.get('last_failure_path') or not result.get('last_failure_type')
    ):
        invalid.add('status_consistency')
    if result['reported_status'] == 'unknown' and result.get('consecutive_failures', 0) != 0:
        invalid.add('status_consistency')
    if invalid:
        result['reported_status'] = 'unknown'
        result['invalid_fields'] = sorted(invalid)
    else:
        result['validation_status'] = 'VALID'
    return result
