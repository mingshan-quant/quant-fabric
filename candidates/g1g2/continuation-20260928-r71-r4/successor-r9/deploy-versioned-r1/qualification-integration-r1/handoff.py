"""One-off pinned R9 acceptance handoff. Never signs, registers, or allocates."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
BATCH = 'g1g2-ascent-20260926'
HUB_REL = Path('04_reports') / MISSION / BATCH / 'r71-integration'
OUTPUT_REL = HUB_REL / 'deploy-versioned-r1/qualification-integration-r1/runs'
HERE = Path(__file__).resolve().parent
PINS = {
    'template': '449099b03d2efd49958b1b2fb2a0229e06b898da7b17dc58afca76cb0bf82abf',
    'release': 'f0fbe70567c8aa2806a577a6d6c0a4cd3e09cd47f9a3a558bbeebd46f8f70dfa',
    'a1': '6a5f02066447dcb20d530af2a69cc527f654c819e9ce8f8e511271fdc6f25977',
    'intake': '42ff9ad158c4192062b8465645a03df1947d22ccb33932635324af0134d718a6',
    'intake_helper': 'c4bce2b00bb51e1b237882a42987a77b4b08bad4554b55e93081bcba3803d01a',
    'original_choices': '59050a9c7474309aa86bd27bd4933f7916c75481a9d4770dfbe178b55d26e65b',
    'capture': '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975',
    'signer': 'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d',
    'active_root': '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
}
BINDINGS = {'decision', 'receiving', 'predecessor_policy', 'material',
            'proposal_interface', 'source_pins', 'a1_qualification'}


def require(ok, reason):
    if not ok:
        raise ValueError('handoff:' + reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, expected=None):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file:' + str(path))
    require(path.stat().st_size <= 8388608, 'file_bound')
    with path.open('rb') as stream:
        raw = stream.read(8388609)
    require(len(raw) <= 8388608, 'file_bound')
    require(expected is None or digest(raw) == expected, 'hash:' + str(path))
    return raw


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def save(path, value):
    raw = value if isinstance(value, bytes) else encoded(value)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def reference(root, path):
    return dict(path=str(path.relative_to(root)), sha256=digest(read(path)))


def checked_ref(root, value):
    require(isinstance(value, dict) and set(value) == {'path', 'sha256'}, 'reference_fields')
    rel = Path(value['path'])
    require(not rel.is_absolute() and '..' not in rel.parts and rel.parts
            and not any(p.startswith('.') for p in rel.parts)
            and rel.suffix.lower() not in {'.key', '.pem', '.db', '.sqlite', '.sqlite3'}, 'reference_scope')
    require(re.fullmatch('[0-9a-f]{64}', value['sha256']), 'reference_hash')
    return read(root / rel, value['sha256'])


def custody_reader(helper):
    spec = importlib.util.spec_from_file_location('pinned_custody_only', helper)
    custody = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(custody)
    return custody


def validate(root, config):
    hub = root / HUB_REL
    native = Path(config['native_dir'])
    require(native.is_relative_to(hub) and native.resolve() == native, 'native_directory')
    files = {}

    def bind(path, pin=None):
        raw = read(path, pin)
        files[str(path)] = dict(path=str(path), sha256=digest(raw), bytes=len(raw))
        return raw

    def bind_ref(value):
        checked_ref(root, value)
        return bind(root / value['path'], value['sha256'])

    release_path = hub / 'allocation-integration-r1/intake-release.json'
    release = decode(bind(release_path, PINS['release']))
    pins = release['source_pins']
    require(release['schema_version'] == 'finite_intake_code_release_v1'
            and release['authority'] is False and len(pins) == 17, 'release')
    for name, pin in pins.items():
        require(re.fullmatch(r'[a-z0-9_]+\.py', name), 'source_name')
        bind(root / '10_scripts' / name, pin)
    bind(root / '10_scripts/hub_canonical_accept.py', PINS['signer'])
    bind(hub / 'native-capture-r4/native_run.py', PINS['capture'])
    bind(HERE / 'r6-invocation.json', PINS['template'])
    bind(HERE / 'request-template.txt')
    bind(Path(__file__).resolve())

    a1_path = Path(config['a1'])
    require(a1_path.is_relative_to(hub), 'a1_scope')
    a1 = decode(bind(a1_path, PINS['a1']))
    require(a1['status'] == 'QUALIFIED' and a1['economic_execution'] is False
            and a1['source_pins'] == pins and a1['production_acceptance'] is False, 'a1_scope_and_pins')
    require(len(a1['references']) == 13, 'a1_references')
    for value in a1['references'].values():
        bind_ref(value)
    summary = decode(bind_ref(a1['references']['deployment_summary']))
    require(summary['status'] == 'CODE_MIGRATED_NOT_ACCEPTED' and summary['code'] == 'new'
            and summary['services_restored'] is True
            and all(summary[k] is False for k in ('allocation', 'canonical_write',
                'database_backup_or_restore', 'dispatch', 'production_acceptance', 'signature')), 'run03')

    packed = decode(bind(native / 'packing-receipt.json', config['packing_sha256']))
    require(packed['status'] == 'NATIVE_BODY_PACKED_NOT_SIGNED_NOT_REGISTERED'
            and packed['source_identity_status'] == 'INSTALLED_BYTES_VERIFIED'
            and packed['source_pins'] == pins
            and all(packed[k] is False for k in ('signed', 'registered', 'acceptance')), 'packed_scope')
    require(packed['intake'] == a1['references']['installed_intake']
            and packed['intake']['sha256'] == PINS['intake'], 'same_intake')
    intake = decode(bind_ref(packed['intake']))
    choices_raw = bind_ref(packed['native_choices'])
    helper = hub / 'allocation-integration-r1/prepare_native_intake.py'
    bind(helper, PINS['intake_helper'])
    custody = custody_reader(helper)
    # This pinned stdlib-only reader does not call pack(), installed(), or a signer.
    capture_ref = packed['native_capture']['files']['receipt']
    checked_ref(root, capture_ref)
    require(custody.native_capture(root, root / capture_ref['path'], capture_ref['sha256'],
            PINS['intake'], choices_raw, MISSION) == packed['native_capture'], 'native_custody')
    for value in packed['native_capture']['files'].values():
        bind_ref(value)
    correction_path = Path(config['correction_custody'])
    require(correction_path.is_relative_to(hub / 'allocation-integration-r1/native-identity-repair-r1'),
            'correction_scope')
    correction = decode(bind(correction_path, config['correction_sha256']))
    require(correction['status'] == 'CORRECTED_NATIVE_CHOICES_VALIDATED_NOT_PACKED'
            and correction['not_authority'] is True and correction['pack_called'] is False
            and all(correction[k] is True for k in ('no_additional_reservation', 'no_ttl_reset', 'no_resource_increase'))
            and correction['changed_fields'] == ['policy_id', 'caps.max_model_seconds']
            and correction['original_intake'] == packed['intake']
            and correction['corrected_choices'] == packed['native_choices']
            and correction['corrected_native_capture'] == packed['native_capture'], 'correction_binding')
    old = correction['supersedes']
    require(old['choices']['sha256'] == PINS['original_choices']
            and old['native_capture']['files']['receipt'] == a1['references']['native_capture'], 'supersedes_original')
    old_raw = bind_ref(old['choices'])
    old_capture = old['native_capture']['files']['receipt']
    require(custody.native_capture(root, root / old_capture['path'], old_capture['sha256'],
            PINS['intake'], old_raw, MISSION) == old['native_capture']
            and old['native_capture']['session_id'] != packed['native_capture']['session_id'], 'supersedes_custody')
    for value in old['native_capture']['files'].values():
        bind_ref(value)
    prior, revised = decode(old_raw), decode(choices_raw)
    require(set(prior) == set(revised) and set(prior['caps']) == set(revised['caps']), 'correction_fields')
    require(all(encoded(prior[k]) == encoded(revised[k]) for k in prior if k not in {'policy_id', 'caps'})
            and all(encoded(prior['caps'][k]) == encoded(revised['caps'][k]) for k in prior['caps']
                    if k != 'max_model_seconds'), 'immutable_choice_changed')
    seconds = revised['caps']['max_model_seconds']
    require(type(seconds) is int and intake['skeletons']['policy']['research_profile']['policy']['timeout_seconds']
            <= seconds <= min(300, prior['caps']['max_model_seconds']), 'corrected_seconds')
    native_objects = {}
    for name in ('policy', 'resource', 'decision', 'receiving'):
        require(root / packed[name]['path'] == native / (name + '.json'), 'native_file:' + name)
        native_objects[name] = decode(bind_ref(packed[name]))
    policy, decision = native_objects['policy'], native_objects['decision']
    require(policy['policy_id'] == revised['policy_id'] and policy['policy_id'] != prior['policy_id']
            and all(policy['budget'][k] == revised['caps'][k] for k in policy['budget'])
            and decision['decision_id'] == revised['decision_id']
            and native_objects['resource']['resource_id'] == revised['resource_id']
            and all(policy[k] == revised[k] for k in ('not_before', 'expires_at'))
            and decision['at_utc'] == revised['at_utc'], 'packed_corrected_choices')
    require(decision['policy'] == policy and decision['resource_evidence'] == packed['resource']
            and decision['predecessor_policy'] == intake['predecessor_policy']
            and decision['material'] == intake['skeletons']['decision']['material'], 'native_binding')
    require(native_objects['receiving'] == dict(schema_version='hermes_versioned_finite_receiving_v1',
            mission=MISSION, batch=BATCH, decision=packed['decision'], status='RECEIVED_NOT_ACCEPTANCE'), 'receiving')
    require(re.fullmatch('economic-loop-c01-finite-[A-Za-z0-9][A-Za-z0-9_.-]{0,40}', policy['policy_id']), 'finite_policy_id')
    require(datetime.now(timezone.utc) < datetime.fromisoformat(policy['expires_at']), 'native_expired')
    for name in ('proposal_interface', 'material_contract', 'consumer_version'):
        require(policy[name] == intake['skeletons']['policy'][name], 'descriptor_binding:' + name)
        bind_ref(policy[name])
    bind_ref(decision['predecessor_policy'])
    for value in [native_objects['resource']['owner_source'], *native_objects['resource']['source_references']]:
        bind_ref(value)
    pointer = decode(bind(root / '00_root_seed/current_root_package.json'))
    active = Path(pointer['path'])
    require(active.parent == root / '00_root_seed' and pointer['sha256'] == PINS['active_root']
            == intake['active_root_sha256'], 'active_root')
    bind(active, PINS['active_root'])
    bindings = dict(decision=packed['decision'], receiving=packed['receiving'],
        predecessor_policy=decision['predecessor_policy'], material=decision['material'],
        proposal_interface=policy['proposal_interface'], source_pins=pins,
        a1_qualification=reference(root, a1_path))
    require(set(bindings) == BINDINGS, 'exact_seven_bindings')
    return bindings, sorted(files.values(), key=lambda item: item['path'])


def argv(out, run_id, delegation_sha):
    template = decode(read(HERE / 'r6-invocation.json', PINS['template']))
    old_out = str(ROOT / HUB_REL / 'deployment-contract-r6/acceptor-disposition-continuation')
    old_unit, new_unit = 'qf-contract-disposition-r6-20260928', 'qf-r9-accept-' + run_id
    args = [v.replace(old_out, str(out)).replace(old_unit, new_unit) for v in template['args']]
    for key, value in {'--run-id': run_id, '--attempt-id': 'material-finite-scoped-acceptance',
                       '--authorization-ref': 'delegation-sha256:' + delegation_sha}.items():
        args[args.index(key) + 1] = value
    return args


def prepare(root, config):
    require(re.fullmatch('[a-z0-9][a-z0-9-]{0,55}', config['run_id']), 'run_id')
    out = root / OUTPUT_REL / config['run_id']
    require(out.resolve() == out and not out.exists(), 'fresh_output_required')
    bindings, files = validate(root, config)
    manifest = dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id=MISSION + '/' + BATCH + '/r9-material-finite/' + config['run_id'],
        mission=MISSION, builder='OpenAI Codex', frozen_at=datetime.now(timezone.utc).isoformat(),
        registry_role='CURRENT_FROZEN_DELIVERY', active_root_sha256=PINS['active_root'],
        scope='R9 material/finite delta and exact corrected native bindings; no whole-Mission acceptance',
        qualification_bindings=bindings, independent_acceptance=False, economic_result_delta=0,
        limitations=['Source deployed by run03, not accepted; native packing is not a grant or signature.',
            'Existing Hermes and accepted publication semantics are not re-accepted or waived.',
            'Future allocation autonomy remains unresolved; no positive economic result claimed.',
            'A1 is local retained-evidence review, not current liveness or complete model-input proof.'], files=files)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.mkdir()
    acceptor = out / 'acceptor'
    acceptor.mkdir()
    save(out / 'manifest.json', manifest)
    manifest_ref = reference(root, out / 'manifest.json')
    save(acceptor / 'delegation.json', dict(schema='main_scoped_engineering_delegation_v1',
        authority='Main same-Mission changed-scope independent acceptance handoff', manifest=manifest_ref,
        scope=manifest['scope'], invocation_template_sha256=PINS['template'],
        native_permission_changed=False, no_retry_after_native_permission_refusal=True,
        production_edits_allowed=False, registration_allowed=False, allocation_allowed=False))
    request = read(HERE / 'request-template.txt').decode().format(
        manifest=out / 'manifest.json', manifest_sha=manifest_ref['sha256'],
        out=acceptor, native=config['native_dir'], a1=config['a1'])
    save(acceptor / 'request.txt', request.encode())
    args = argv(acceptor, config['run_id'], digest(read(acceptor / 'delegation.json')))
    save(acceptor / 'invocation.json', dict(args=args, no_approval_change=True,
        manifest_sha256=manifest_ref['sha256'], request_sha256=digest(request.encode()),
        template_sha256=PINS['template'], meaning='SUBMISSION_NOT_ACCEPTANCE'))
    prepared = dict(status='SOURCE_DEPLOYED_HANDOFF_PREPARED_NOT_ACCEPTED', inputs=config,
        manifest=manifest_ref, helper_sha256=digest(read(Path(__file__).resolve())),
        artifacts={name: reference(root, acceptor / name) for name in
                   ('delegation.json', 'request.txt', 'invocation.json')})
    save(out / 'prepared.json', prepared)
    return dict(status=prepared['status'], manifest=manifest_ref,
        prepared=reference(root, out / 'prepared.json'), request=request, argv=args, shell_argv=shlex.join(args))


def launch(root, manifest_path, manifest_sha, prepared_sha):
    require(manifest_path.name == 'manifest.json' and manifest_path.parent.parent == root / OUTPUT_REL,
            'existing_manifest_scope')
    manifest = decode(read(manifest_path, manifest_sha))
    out = manifest_path.parent
    prepared = decode(read(out / 'prepared.json', prepared_sha))
    require(prepared['manifest'] == reference(root, manifest_path)
            and prepared['helper_sha256'] == digest(read(Path(__file__).resolve())), 'prepared_identity')
    bindings, files = validate(root, prepared['inputs'])
    require(manifest['qualification_bindings'] == bindings and manifest['files'] == files, 'inputs_changed')
    for name, value in prepared['artifacts'].items():
        require(root / value['path'] == out / 'acceptor' / name, 'prepared_artifact_scope')
        checked_ref(root, value)
    args = argv(out / 'acceptor', prepared['inputs']['run_id'],
                prepared['artifacts']['delegation.json']['sha256'])
    require(decode(read(out / 'acceptor/invocation.json'))['args'] == args, 'invocation_changed')
    require(not (out / 'acceptor/capture').exists()
            and not (out / 'launch-receipt.json').exists(), 'existing_launch_outputs')
    save(out / 'launch-intent.json', dict(manifest_sha256=manifest_sha, prepared_sha256=prepared_sha,
         status='SUBMISSION_MAY_HAVE_STARTED_NO_AUTOMATIC_RETRY'))
    receipt = dict(status='SUBMISSION_FAILED_OR_UNKNOWN_NOT_ACCEPTED', acceptance=False,
                   native_output_directory=str(out / 'acceptor'), preserve_all_native_outputs=True)
    try:
        process = subprocess.run(args, capture_output=True, timeout=20)
        receipt.update(returncode=process.returncode, stdout=process.stdout.decode(errors='replace'),
                       stderr=process.stderr.decode(errors='replace'))
        if process.returncode == 0:
            receipt['status'] = 'NATIVE_SUBMITTED_NOT_ACCEPTED'
    except (OSError, subprocess.TimeoutExpired) as error:
        receipt['error'] = str(error)
        if isinstance(error, subprocess.TimeoutExpired):
            receipt.update(stdout=(error.stdout or b'').decode(errors='replace'),
                           stderr=(error.stderr or b'').decode(errors='replace'))
    finally:
        # Retain submission evidence on receipt-write failure; never delete native capture.
        print(json.dumps(receipt, sort_keys=True), flush=True)
        save(out / 'launch-receipt.json', receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launch', type=Path, metavar='EXISTING_MANIFEST')
    parser.add_argument('--manifest-sha256')
    parser.add_argument('--prepared-sha256')
    parser.add_argument('--native-dir', type=Path)
    parser.add_argument('--packing-sha256')
    parser.add_argument('--a1', type=Path)
    parser.add_argument('--correction-custody', type=Path)
    parser.add_argument('--correction-sha256')
    parser.add_argument('--run-id')
    args = parser.parse_args()
    require(socket.gethostname() == 'cloud-hub-01', 'hub_host_only')
    if args.launch:
        require(args.manifest_sha256 and args.prepared_sha256
                and not any((args.native_dir, args.packing_sha256, args.a1, args.run_id,
                             args.correction_custody, args.correction_sha256)), 'launch_identity_required')
        result = launch(ROOT, args.launch, args.manifest_sha256, args.prepared_sha256)
        return 0 if result['status'] == 'NATIVE_SUBMITTED_NOT_ACCEPTED' else 1
    require(all((args.native_dir, args.packing_sha256, args.a1, args.run_id,
                 args.correction_custody, args.correction_sha256))
            and not args.manifest_sha256 and not args.prepared_sha256, 'prepare_inputs_required')
    result = prepare(ROOT, dict(native_dir=str(args.native_dir), packing_sha256=args.packing_sha256,
                               correction_custody=str(args.correction_custody), correction_sha256=args.correction_sha256,
                               a1=str(args.a1), run_id=args.run_id))
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps(dict(status='STOPPED_NOT_ACCEPTED', error=str(error))), file=sys.stderr)
        sys.exit(1)
