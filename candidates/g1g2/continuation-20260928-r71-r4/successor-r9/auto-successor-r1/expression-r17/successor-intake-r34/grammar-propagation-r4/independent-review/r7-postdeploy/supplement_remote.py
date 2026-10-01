def supplement():
    started = datetime.now(timezone.utc).isoformat()
    assert socket.gethostname() == 'cloud-hub-01'
    for path, digest in BASELINE.items():
        raw = read(Path(path))
        check('cross_snapshot_unchanged:' + path,
              raw is not None and hashlib.sha256(raw).hexdigest() == digest,
              expected=digest, actual=FILES[path].get('sha256'))
    pointer = value(ROOT / '00_root_seed/current_root_package.json')
    active = Path(pointer['path'])
    assert active.parent == ROOT / '00_root_seed'
    raw = read(active)
    check('physical_current_Root_matches_pointer_and_H61', raw is not None and
          hashlib.sha256(raw).hexdigest() == pointer['sha256'] ==
          '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
          pointer=pointer, actual=FILES[str(active)].get('sha256'))
    natural = STATE / NATURAL
    observation = {}
    for name in ('received.json', 'provenance.json', 'completion.json', 'registration-intent.json',
                 'registration-result.json', 'error.json', 'outcome.json', 'wrapper.stderr', 'wrapper.stdout',
                 'native-attempts/governance/capture-binding.json',
                 'native-attempts/governance/inline-capture.json',
                 'native-attempts/acceptor/launch-intent.json', 'native-attempts/acceptor/capture-binding.json'):
        raw = read(natural / name, True)
        if raw is not None and name.endswith('.json'):
            observation[name] = json.loads(raw)
    reportdir = EPOCH / 'reports' / NATURAL
    for name in ('decision.json', 'manifest.json', 'registry-event.json', 'actor-receipt.json',
                 'completion.json', 'outcome.json', 'intake/intake.json'):
        read(reportdir / name, True)
    binding = observation.get('native-attempts/governance/capture-binding.json', {})
    capture_refs = {}
    def walk(v):
        if isinstance(v, dict):
            if isinstance(v.get('path'), str) and isinstance(v.get('sha256'), str):
                if '/governance/capture/' in v['path']:
                    capture_refs[v['path']] = v['sha256']
            for item in v.values():
                walk(item)
        elif isinstance(v, list):
            for item in v:
                walk(item)
    walk(binding)
    walk(observation.get('native-attempts/governance/inline-capture.json', {}))
    walk(observation.get('native-attempts/acceptor/capture-binding.json', {}))
    assert len(capture_refs) <= 16
    for path, digest in capture_refs.items():
        target = Path(path) if Path(path).is_absolute() else ROOT / path
        assert target.is_relative_to(reportdir / 'governance/capture') or target.is_relative_to(reportdir / 'acceptor/capture')
        pinned(dict(path=str(target.relative_to(ROOT)), sha256=digest), 'actual_capture:' + path, True)
        if target.name == 'receipt.json':
            receipt = value(target)
            observation['actual_governance_receipt' if '/governance/' in path else 'actual_acceptor_receipt'] = receipt
    for service in SERVICES + ('qf-settlement-a284815558cd9332687d4768.service',):
        command(['systemctl', 'show', service, '--property=ActiveState,SubState,MainPID,ExecMainStatus,ActiveEnterTimestamp', '--no-pager'])
    health_rows = [health('http://127.0.0.1:18081/health'),
                  health('https://127.0.0.1:18443/health', ssl._create_unverified_context())]
    health_rows[0]['certificate_trust_verified'] = None
    health_rows[0]['transport'] = 'HTTP_LOOPBACK'
    health_rows[1]['certificate_trust_verified'] = False
    health_rows[1]['transport'] = 'TLS_LOOPBACK_UNVERIFIED_CERTIFICATE'
    print(json.dumps(dict(started=started, finished=datetime.now(timezone.utc).isoformat(),
        hostname=socket.gethostname(), files=FILES, checks=CHECKS, commands=COMMANDS,
        health=health_rows, observation=observation, read_only=True, remote_files_written=0,
        candidate_code_executed=False, business_entrypoints_invoked=False, model_calls=0,
        signatures_created=0, secrets_read=False), sort_keys=True))


try:
    supplement()
except BaseException as exc:
    print(json.dumps(dict(error=type(exc).__name__ + ':' + str(exc), files=FILES,
                         checks=CHECKS, commands=COMMANDS, partial=True), sort_keys=True))
    raise
