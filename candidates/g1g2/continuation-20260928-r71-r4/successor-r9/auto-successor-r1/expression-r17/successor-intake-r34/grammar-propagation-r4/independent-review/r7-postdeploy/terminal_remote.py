started = datetime.now(timezone.utc).isoformat()
assert socket.gethostname() == 'cloud-hub-01'
natural = STATE / NATURAL
paths = sorted(natural.glob('observation-*.json'))
assert len(paths) <= 16
for path in paths:
    read(path, True)
for name in ('wrapper.stdout', 'wrapper.stderr', 'completion.json', 'registration-result.json',
             'fresh-phases/adapter-register/attempt-1/result.json',
             'fresh-phases/adapter-register/attempt-1/authority-exit.json',
             'fresh-phases/adapter-register/attempt-1/authority.stderr',
             'fresh-phases/adapter-register/attempt-1/authority.stdout'):
    read(natural / name, True)
print(json.dumps(dict(started=started, finished=datetime.now(timezone.utc).isoformat(), hostname=socket.gethostname(),
    files=FILES, checks=CHECKS, read_only=True, remote_files_written=0, business_entrypoints_invoked=False,
    model_calls=0, signatures_created=0, secrets_read=False), sort_keys=True))
