"""Versioned read-only runtime route; original authority/validation retained.

Use _runtime only with an independently accepted loader binding. Copied legacy
prepare/register entry points have no binding and fail closed; they are not
supported dispatch interfaces of this integration candidate.
"""
import hashlib
import importlib
import os
from pathlib import Path
import types

HUB = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration')
IDENTITY_PATH = HUB / 'auto-successor-r1/finite-migration-r13/receiver-compat/receiver_identity21.py'
IDENTITY_SHA = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
AUTHORITY_PINS = {
    'active_root_contract.py': 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
    'canonical_delivery_registry.py': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
}
SCOPE = 'New finite governance decision/resource/receiving only; independently accepted receiver and exact current source closure, not historical policy migration or resource authority.'


def require(ok, reason):
    if not ok:
        raise ValueError('qualification_adapter:' + reason)


def _module(path, pin):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_module')
    with path.open('rb') as stream:
        raw = stream.read(1048577)
    require(len(raw) <= 1048576 and hashlib.sha256(raw).hexdigest() == pin, 'module_pin')
    module = types.ModuleType(path.stem)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def _loader_binding(h, authority, root, reference, engineering_path, original_scope):
    # This new signature is checked by the ORIGINAL authority before importing
    # the new intake/factory. A proposed binding can be built before acceptance.
    require(type(reference) is dict and set(reference) == {'path', 'sha256'},
            'loader_binding_reference')
    path = root / reference['path']
    require(not Path(reference['path']).is_absolute()
            and '..' not in Path(reference['path']).parts
            and path.is_relative_to(root / '04_reports'), 'loader_binding_scope')
    raw = h.checked_ref(root, reference)
    signature, event = _accepted(h, authority, root, path)
    signed = h.decode(h.checked_ref(root, signature))
    require(hashlib.sha256(raw).hexdigest() == signed['manifest_sha256'],
            'loader_binding_signed_bytes')
    binding = h.decode(raw)
    require(binding.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
            and binding.get('scope') == 'SOURCE24_LOADER_READ_ONLY_PREWRITE_V1'
            and binding.get('production_execution') is False
            and binding.get('transport_release') is False
            and binding.get('resource_reuse') is False, 'loader_binding_effects')
    require(binding['original_engineering_manifest'] == h.reference(root, engineering_path)
            and binding['original_source_binding'] == original_scope, 'original_binding_unchanged')
    entries = binding['loader_integration_files']
    require(type(entries) is dict and set(entries) == {
        'intake_helper', 'source_factory', 'qualification_adapter', 'custody_helper', 'caller'},
        'loader_integration_files')
    prefix = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-integration-r1')
    for key, name in (
            ('intake_helper', 'prepare_native_intake34.py'),
            ('source_factory', 'installed_sources34.py'),
            ('qualification_adapter', 'qualification_adapter34.py'),
            ('custody_helper', 'loader_custody_helper.py'),
            ('caller', 'prewrite_r14.py')):
        require(entries[key]['path'] == str(prefix / name), 'versioned_entry:' + key)
        h.checked_ref(root, entries[key])
        rows = [row for row in binding['files'] if row.get('path') == entries[key]['path']]
        require(len(rows) == 1 and rows[0]['sha256'] == entries[key]['sha256'],
                'signed_integration_file:' + key)
    require(entries['source_factory']['sha256'] ==
            'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def',
            'exact_r2_factory')
    require(entries['qualification_adapter'] == h.reference(root, Path(__file__)),
            'versioned_adapter_self')
    return entries, (signature, event), raw


def _runtime(root, engineering_path, *, loader_binding_ref):
    require(root.is_absolute() and root.resolve() == root and root.is_dir(), 'physical_root')
    identity = _module(root / IDENTITY_PATH, IDENTITY_SHA)
    h, _ = identity.original(root)
    authority = identity.authority_registry(root, {'original_source_pins': AUTHORITY_PINS})
    require(engineering_path.is_relative_to(root / '04_reports'), 'engineering_report_scope')
    engineering_raw = h.read(engineering_path)
    eng_sig, eng_event = _accepted(h, authority, root, engineering_path)
    signed = h.decode(h.checked_ref(root, eng_sig))
    require(hashlib.sha256(engineering_raw).hexdigest() == signed['manifest_sha256'],
            'authenticated_receiver_snapshot')
    engineering = h.decode(engineering_raw)
    require(engineering.get('registry_role') == 'CURRENT_FROZEN_DELIVERY', 'accepted_receiver_role')
    scope = engineering['finite_receiver_source_binding_v2']
    require(set(scope) == {'source_manifest', 'intake_helper', 'source_factory',
                          'qualification_adapter', 'a1_qualification', 'policy_template'}, 'receiver_scope')
    prefix = HUB / 'auto-successor-r1/expression-r17/successor-intake-r34'
    for key, name in (('intake_helper', 'prepare_native_intake34.py'),
                      ('source_factory', 'installed_sources34.py'),
                      ('qualification_adapter', 'qualification_adapter34.py')):
        require(scope[key]['path'] == str(prefix / name), 'named_receiver_entry:' + key)
    require(scope['qualification_adapter'] == dict(path=str(prefix / 'qualification_adapter34.py'),
            sha256='cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a'),
            'original_adapter_identity')
    for ref in scope.values():
        h.checked_ref(root, ref)
        rows = [row for row in engineering['files'] if row.get('path') == ref['path']]
        require(len(rows) == 1 and rows[0]['sha256'] == ref['sha256'], 'signed_receiver_file')
    entries, loader_acceptance, loader_binding_raw = _loader_binding(h, authority, root, loader_binding_ref,
                                                  engineering_path, scope)
    p = _module(root / entries['intake_helper']['path'], entries['intake_helper']['sha256'])
    require(p.INSTALLED_SOURCES34_SHA256 == entries['source_factory']['sha256'], 'factory_helper_binding')
    source = scope['source_manifest']
    f, proof = p.installed_source_binding(root, root / source['path'], source['sha256'])
    require(proof['source_manifest'] == source, 'explicit_current_source_manifest')
    pins = proof['source_pins']
    r = importlib.import_module('canonical_delivery_registry')
    require(_accepted(h, authority, root, engineering_path) == (eng_sig, eng_event),
            'receiver_acceptance_changed')
    require(_accepted(h, authority, root, root / loader_binding_ref['path']) == loader_acceptance,
            'loader_binding_acceptance_changed')
    require(h.checked_ref(root, loader_binding_ref) == loader_binding_raw,
            'loader_binding_bytes_changed')
    return h, p, f, r, pins, dict(scope=scope, proof=proof,
                                 engineering_signature=eng_sig, engineering_event=eng_event,
                                 loader_binding_ref=dict(loader_binding_ref),
                                 loader_integration_files=entries, loader_acceptance=loader_acceptance)


def _freeze(h, root, path, value):
    require(path.is_relative_to(root / '04_reports') and path.resolve() == path, 'physical_output')
    raw = value if isinstance(value, bytes) else h.encoded(value)
    if path.exists():
        require(h.read(path) == raw, 'immutable_output_changed')
    else:
        h.save(path, raw)
    require(h.read(path) == raw, 'output_readback')
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return h.reference(root, path)


def _accepted(h, r, root, manifest_path, signature_path=None, event_id=None):
    state = h.decode(h.read(root / '14_ledgers/canonical_delivery_registry_state.json'))
    rows = [row for row in state['deliveries'] if row.get('manifest_path') == str(manifest_path)]
    require(len(rows) == 1, 'current_registry_identity')
    row = rows[0]
    signature_path = signature_path or Path(row['acceptance_evidence_path'])
    require(signature_path.parent == root / '15_hub_acceptance', 'signature_authority_path')
    sig = h.decode(h.read(signature_path))
    require(not r.acceptance_contract_errors(sig), 'original_signature_invalid')
    identity = r.manifest_identity(manifest_path, root_binding=r.root_sha256())
    require(sig['reviewed_by'] == 'cloud-hub-01 / Hermes'
            and all(sig.get(k) == v == row.get(k) for k, v in identity.items()), 'signature_identity')
    require(row.get('event_id') == (event_id or row.get('event_id')) and row.get('event_id'), 'event_id')
    require(row.get('event_type') == row.get('status') == 'CANONICAL_ACCEPTED'
            and row.get('source') == 'signed_hub_acceptance_v3'
            and row.get('canonical_accepted') is True
            and row.get('canonical_revalidation_required') is False, 'canonical_event_required')
    sig_ref = h.reference(root, signature_path)
    require(row.get('acceptance_evidence_path') == str(signature_path)
            and row.get('acceptance_evidence_sha256') == sig_ref['sha256']
            and row.get('canonical_decision') == sig['decision']
            and all(row.get(k) == sig[k] for k in ('reviewed_by', 'reviewed_at',
                'p0_snapshot_sha256', 'p1_snapshot_sha256', 'p2_snapshot_sha256')), 'event_signature')
    # A mutable projection and an old signed event cannot hide a newer event.
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.is_file(), 'physical_ledger')
    matched, latest = [], None
    with ledger.open('rb') as stream:
        while True:
            raw = stream.readline(16777217)
            require(len(raw) <= 16777216 and stream.tell() <= 268435456, 'ledger_bound')
            if not raw:
                break
            if not raw.strip():
                continue
            item = h.decode(raw)
            if item.get('manifest_path') == str(manifest_path):
                latest = item
            if item.get('event_id') == row['event_id']:
                matched.append(raw)
    require(len(matched) == 1 and h.decode(matched[0]) == row == latest, 'exact_latest_event')
    candidates = sorted(signature_path.parent.glob(identity['delivery_identity'] + '.*.json'))
    require(signature_path in candidates and len(candidates) <= 64, 'signature_inventory')
    for path in candidates:
        if path != signature_path:
            other = h.decode(h.read(path))
            require(h.datetime.fromisoformat(other['reviewed_at']) < h.datetime.fromisoformat(sig['reviewed_at']),
                    'newer_or_ambiguous_signature')
    return sig_ref, matched[0]


def _validate(root, packed_path, engineering_path, runtime):
    h, p, f, r, pins, context = runtime
    files = {}

    def bind(path, pin=None):
        require(path.is_relative_to(root) and '..' not in path.parts, 'source_scope')
        raw = h.read(path, pin)
        files[str(path)] = dict(path=str(path), sha256=h.digest(raw), bytes=len(raw))
        return raw

    def referenced(ref):
        h.checked_ref(root, ref)
        return bind(root / ref['path'], ref['sha256'])

    for path in (packed_path, engineering_path):
        require(path.is_relative_to(root / '04_reports'), 'report_scope')
    engineering_raw = bind(engineering_path)
    eng_sig, eng_event = _accepted(h, r, root, engineering_path)
    signed = h.decode(referenced(eng_sig))
    require(hashlib.sha256(engineering_raw).hexdigest() == signed['manifest_sha256'],
            'authenticated_receiver_snapshot')
    engineering = h.decode(engineering_raw)
    referenced(eng_sig)
    receiver_scope = context['scope']
    require(engineering['finite_receiver_source_binding_v2'] == receiver_scope
            and (eng_sig, eng_event) == (context['engineering_signature'], context['engineering_event']),
            'receiver_scope_changed')
    for source in receiver_scope.values():
        referenced(source)
    p.recheck_source_binding(root, context['proof'])
    a1 = h.decode(referenced(receiver_scope['a1_qualification']))
    require(a1 == engineering_projection(receiver_scope['source_manifest'], pins),
            'signed_current_source_projection')
    for name, pin in pins.items():
        bind(root / '10_scripts' / name, pin)
    bind(root / '10_scripts/hub_canonical_accept.py',
         'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d')
    bind(Path(__file__))
    packed = h.decode(bind(packed_path))
    require(packed['status'] == 'NATIVE_BODY_PACKED_NOT_SIGNED_NOT_REGISTERED'
            and packed['source_identity_status'] == 'INSTALLED_BYTES_VERIFIED'
            and packed['source_pins'] == pins
            and packed['source_acceptance_binding'] == context['proof']
            and all(packed[k] is False for k in ('signed', 'registered', 'acceptance')), 'pack_scope')
    intake = h.decode(referenced(packed['intake']))
    require(intake['schema_version'] == 'finite_native_intake_v2' and intake['not_authority'] is True
            and intake['root'] == intake['code_root'] == str(root)
            and intake['source_identity_status'] == 'INSTALLED_BYTES_VERIFIED'
            and intake['helper_sha256'] == receiver_scope['intake_helper']['sha256']
            and intake['source_pins'] == pins and intake['active_root_sha256'] == r.root_sha256()
            and intake['source_acceptance_binding'] == context['proof']
            and intake['release'] == receiver_scope['source_manifest']
            and intake['reviewed_policy_template'] == receiver_scope['policy_template']
            == intake['skeletons']['policy']['template'], 'intake_identity')
    require(packed_path == (root / packed['intake']['path']).parent / 'native/packing-receipt.json'
            and (root / packed['native_choices']['path']).parent == packed_path.parent.parent, 'pack_paths')
    choices = referenced(packed['native_choices'])
    capture = packed['native_capture']['files']['receipt']
    referenced(capture)
    require(p.native_capture(root, root / capture['path'], capture['sha256'],
            packed['intake']['sha256'], choices, f.MISSION) == packed['native_capture'], 'native_custody')
    for ref in packed['native_capture']['files'].values():
        referenced(ref)
    # Reconstruction is historical; only F.register decides live admission vs receipt replay.
    shape = types.SimpleNamespace(directory=f.directory, validate_policy=lambda policy, _:
                                  f.validate_policy(policy, h.datetime.fromisoformat(policy['not_before'])))
    values = p.fill(shape, intake, h.decode(choices))
    values['decision']['resource_evidence'] = packed['resource']
    values['receiving'] = dict(schema_version='hermes_versioned_finite_receiving_v1',
        mission=f.MISSION, batch=f.BATCH, decision=packed['decision'], status='RECEIVED_NOT_ACCEPTANCE')
    for name, expected in values.items():
        require(root / packed[name]['path'] == packed_path.parent / (name + '.json')
                and h.decode(referenced(packed[name])) == expected, 'packed_body:' + name)
    native = f.read_decision(root, dict(decision=packed['decision'], receiving=packed['receiving'], qualification=None))
    resource = f.resource(root, native)
    for ref in [native['predecessor_policy'], resource['owner_source'], *resource['source_references'],
                *(native['policy'][k] for k in ('proposal_interface', 'material_contract', 'consumer_version'))]:
        referenced(ref)
    scope = dict(decision=packed['decision'], receiving=packed['receiving'],
        predecessor_policy=native['predecessor_policy'], material=native['material'],
        proposal_interface=native['policy']['proposal_interface'], source_pins=pins,
        a1_qualification=receiver_scope['a1_qualification'])
    reuse = dict(manifest=h.reference(root, engineering_path), signature=eng_sig,
                 event_id=h.decode(eng_event)['event_id'], event_sha256=h.digest(eng_event))
    reuse['current_source_binding'] = context['proof']
    p.recheck_source_binding(root, context['proof'])
    return scope, sorted(files.values(), key=lambda item: item['path']), reuse, intake


def engineering_projection(source_manifest, pins):
    return dict(schema_version='receiver_source_compatibility_v2', status='QUALIFIED',
                economic_execution=False, source_pins=pins, source_manifest=source_manifest,
                qualification_basis='INDEPENDENTLY_ACCEPTED_SOURCE_AND_RECEIVER_NOT_RESOURCE_AUTHORITY',
                independent_acceptance=False, new_allocation=False, refund=False, refill=False)


def prepare(root, out, packed_path, engineering_manifest_path):
    root, out, packed_path, engineering_manifest_path = map(Path, (root, out, packed_path, engineering_manifest_path))
    runtime = _runtime(root, engineering_manifest_path)
    h, p, f, r, _, context = runtime
    require(out.is_relative_to(root / '04_reports') and out.resolve() == out, 'physical_output')
    scope, files, reuse, intake = _validate(root, packed_path, engineering_manifest_path, runtime)
    native = h.decode(h.checked_ref(root, scope['decision']))
    if not (out / 'manifest.json').exists():
        f.validate_policy(native['policy'], h.datetime.now(h.timezone.utc))
        p.current(root, f, intake)
    manifest = dict(schema_version='qf_scoped_builder_delivery_v1', mission=f.MISSION, builder='OpenAI Codex',
        manifest_id=f.MISSION + '/' + f.BATCH + '/finite-governance/' + native['decision_id'],
        registry_role='CURRENT_FROZEN_DELIVERY', active_root_sha256=r.root_sha256(), scope=SCOPE,
        qualification_bindings=scope, engineering_reuse=reuse, files=files,
        inputs=dict(packed=h.reference(root, packed_path), engineering_manifest=reuse['manifest']),
        independent_acceptance=False, economic_result_delta=0,
        required_review='Fresh independent Hermes review of this decision, resource basis, receiving and custody; '
                        'original signer and Registry only. Prior engineering acceptance grants no new resources.')
    out.mkdir(parents=True, exist_ok=True)
    ref = _freeze(h, root, out / 'manifest.json', manifest)
    request = f'''You are the existing independent Hermes acceptor, not the allocator or Builder.
Review ONLY new finite decision/resource/receiving and their custody in {out / 'manifest.json'} (SHA256 {ref['sha256']}). Verify its exact seven qualification_bindings, current pins, resource/Owner basis, dates, caps, predecessor, and native choices-to-pack equality. Reuse engineering_reuse's exact accepted receiver and current installed source binding; source acceptance is not new resource authority. Do not re-run unchanged engineering review or mislabel these bytes as release21. No new allocation, cap edits, dispatch, policy registration, production edits, key inspection, or approval bypass. Use current original permissions and bounded invocation; failure is preserved, never an automatic paid retry.
Write your fresh independent P0/P1/P2 and disposition under {out.parent / 'acceptor'}, not into the frozen manifest. Do not copy old review snapshots as this review. Apply the unchanged original criteria and value gates. If independently justified, use PYTHONPATH={root / '10_scripts'} {root / '06_services/cloud-hub-api/venv/bin/python'} -B {root / '10_scripts/hub_canonical_accept.py'} --manifest {out / 'manifest.json'} --p0 YOUR_P0 --p1 YOUR_P1 --p2 YOUR_P2 --decision YOUR_VERDICT --validate-only, then the identical command without --validate-only and with actual notes. Do not replace the signer, sign directly, weaken a gate, or work around refusal. A nonzero action may have effects: retain them and stop, do not repeat it.
After genuine signing, run PYTHONPATH={root / '10_scripts'} {root / '06_services/cloud-hub-api/venv/bin/python'} -B {root / '10_scripts/canonical_delivery_registry.py'} --refresh; verify this exact signature and manifest have an actual CANONICAL_ACCEPTED event and matching current delivery state. Never call F.register. On success, final text must be EXACT JSON with only these keys: {{"signature_path":"ABSOLUTE_ORIGINAL_SIGNATURE_PATH","registry_event_id":"EXACT_EVENT_ID"}}. On failure give an honest non-success disposition, never fabricate these fields. This is finite scope acceptance, not economic/Mission acceptance or unlimited future authority. The runner alone hands genuine acceptance to the original registration consumer.
'''
    _freeze(h, root, out / 'request.txt', request.encode())
    return dict(manifest=ref, bindings=scope, status='PREPARED_NOT_SIGNED_NOT_REGISTERED')


def register(root, manifest_path, signature_path, event_id):
    root, manifest_path, signature_path = map(Path, (root, manifest_path, signature_path))
    require(manifest_path.name == 'manifest.json' and manifest_path.is_relative_to(root / '04_reports')
            and isinstance(event_id, str) and bool(event_id), 'registration_identity')
    identity = _module(root / IDENTITY_PATH, IDENTITY_SHA)
    reference_reader, _ = identity.original(root)
    frozen = reference_reader.decode(reference_reader.read(manifest_path))
    engineering_ref = frozen['inputs']['engineering_manifest']
    reference_reader.checked_ref(root, engineering_ref)
    engineering_manifest_path = root / engineering_ref['path']
    h, p, f, r, pins, context = runtime = _runtime(root, engineering_manifest_path)
    site = _module(root / HUB.parent / 'site_window_checked.py',
                   '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd')
    fence = _module(root / HUB / 'governance-final-r4/governance_window.py',
                    '9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563')
    require(site.ROOT == root, 'lock_root_identity')
    with fence.existing_locks(site.LOCKS) as check:
        manifest = h.decode(h.read(manifest_path))
        inputs = manifest['inputs']
        for ref in inputs.values():
            h.checked_ref(root, ref)
        scope, files, reuse, _ = _validate(root, root / inputs['packed']['path'],
                                          root / inputs['engineering_manifest']['path'], runtime)
        require(manifest['scope'] == SCOPE and manifest['qualification_bindings'] == scope
                and manifest['files'] == files and manifest['engineering_reuse'] == reuse
                and manifest['active_root_sha256'] == r.root_sha256(), 'frozen_input_drift')
        native = f.read_decision(root, dict(decision=scope['decision'], receiving=scope['receiving'], qualification=None))
        if (root / f.directory(native['policy']) / 'publication.json').is_file():
            f.verify_policy(root, native['policy'], {}, for_admission=False)
        else:
            require(not site.active_tasks(), 'active_tasks')
        sig_ref, event_raw = _accepted(h, r, root, manifest_path, signature_path, event_id)
        out = manifest_path.parent / 'registration'
        require(out.resolve() == out, 'physical_registration_output')
        out.mkdir(exist_ok=True)
        event_ref = _freeze(h, root, out / 'accepted-registry-event.json', event_raw)
        adapter = _freeze(h, root, out / 'accepted-receipt.json', dict(
            schema_version='proposal_interface_scoped_acceptance_v1', signature=sig_ref, registry_readback=event_ref))
        qref = _freeze(h, root, out / 'registration-qualification.json', dict(
            schema_version='versioned_finite_registration_qualification_v1', policy_id=native['policy']['policy_id'],
            **scope, adapter_qualification=adapter))
        bindings = dict(decision=scope['decision'], receiving=scope['receiving'], qualification=qref)
        check()
        require(_accepted(h, r, root, manifest_path, signature_path, event_id) == (sig_ref, event_raw), 'acceptance_changed')
        _freeze(h, root, out / 'registration-attempt.json', dict(bindings=bindings,
            manifest=h.reference(root, manifest_path), signature=sig_ref, event_id=event_id,
            locks=list(map(str, site.LOCKS)), status='ATTEMPT_NOT_SUCCESS_NO_AUTOMATIC_RETRY'))
        result = f.register(root, bindings)
        check()
        require(_accepted(h, r, root, manifest_path, signature_path, event_id) == (sig_ref, event_raw), 'acceptance_changed')
        _freeze(h, root, out / 'registered-receipt.json', {k: v for k, v in result.items() if k not in ('replay', 'registry_mutated')})
        return result
