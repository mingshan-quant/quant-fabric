"""Offline two-function proposal only; globals come from the reviewed deployer.

Replace only health/ready_health in e45fbef7 after Main review. This is a retry
deadline with remaining-budget socket timeouts, not a hard interrupt for a
misbehaving streaming response. No service, source, CAS or lock policy changes.
"""


def health(deadline=None):
    import ssl
    results = []
    ca = ROOT / '09_configs/cloud-hub-api/tls/worker-ca.pem'
    for url in ('http://127.0.0.1:18081/health', 'https://47.239.19.85:18080/health'):
        context = ssl.create_default_context(cafile=str(ca)) if url.startswith('https:') else None
        started = time.monotonic()
        remaining = 12 if deadline is None else min(12, deadline - started)
        require(remaining > 0, 'health_deadline_exhausted')
        with urllib.request.urlopen(url, context=context, timeout=remaining) as response:
            body = response.read(65537)
            require(response.status == 200 and len(body) <= 65536, 'health_response')
        require(deadline is None or time.monotonic() <= deadline, 'health_deadline_exhausted')
        parsed = json.loads(body)
        require(isinstance(parsed, dict) and parsed.get('status') in ('ok', 'healthy'), 'health_status')
        results.append(dict(url=url, status=parsed['status'], bytes=len(body), sha256=sha(body),
                            elapsed_seconds=round(time.monotonic()-started, 3)))
    return results


def ready_health():
    deadline = time.monotonic() + 30
    while True:
        try:
            return health(deadline=deadline)
        except Exception:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            time.sleep(min(1, remaining))
