started = datetime.now(timezone.utc).isoformat()
assert socket.gethostname() == 'cloud-hub-01'
natural = STATE / NATURAL
reportdir = EPOCH / 'reports' / NATURAL
for relative in ('09_configs/research_programs_v1.json',
                 '14_ledgers/research_development_supply_state.json', '14_ledgers/research_program_state.json'):
    read(ROOT / relative, True)
for name in ('completion.json', 'registration-intent.json', 'registration-result.json',
             'side-effect-recovery.json', 'native-attempts/acceptor/inline-capture.json',
             'native-attempts/acceptor/capture-binding.json',
             'fresh-phases/adapter-register/attempt-1/operation-result.json',
             'fresh-phases/adapter-register/attempt-1/exit.json'):
    read(natural / name, True)
refs = []
intent = value(natural / 'registration-intent.json')
for key in ('manifest', 'signature', 'independent_final'):
    refs.append(intent[key])
binding = value(natural / 'native-attempts/acceptor/capture-binding.json')
refs.append(binding['receipt'])
for ref in refs:
    pinned(ref, 'closure_pin:' + ref['path'], True)
receipt = value(refpath(binding['receipt']))
capture = refpath(binding['receipt']).parent
for key in ('manifest_sha256',):
    pinned(dict(path=str((capture / 'manifest.json').relative_to(ROOT)), sha256=receipt[key]), 'acceptor_capture_manifest', True)
for key in ('result_slice', 'summary'):
    row = receipt[key]
    assert Path(row['file']).name == row['file']
    pinned(dict(path=str((capture / row['file']).relative_to(ROOT)), sha256=row['sha256']), 'acceptor_' + key, True)
projection = value(ROOT / '14_ledgers/canonical_delivery_registry_state.json')
matches = [r for r in projection['deliveries'] if r.get('event_id') == intent['registry_event_id']]
check('natural_signature_registry_exact', len(matches) == 1 and
      matches[0]['acceptance_evidence_sha256'] == intent['signature']['sha256'] and
      matches[0]['manifest_sha256'] == intent['manifest']['sha256'] and
      matches[0]['canonical_accepted'] is True, rows=matches)
print(json.dumps(dict(started=started, finished=datetime.now(timezone.utc).isoformat(), hostname=socket.gethostname(),
    files=FILES, checks=CHECKS, read_only=True, remote_files_written=0, business_entrypoints_invoked=False,
    model_calls=0, signatures_created=0, secrets_read=False), sort_keys=True))
