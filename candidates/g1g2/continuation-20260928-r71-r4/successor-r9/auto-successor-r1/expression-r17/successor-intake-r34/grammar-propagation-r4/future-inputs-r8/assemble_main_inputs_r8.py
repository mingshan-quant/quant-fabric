"""Main-only report assembly for frozen R7. No resource, dispatch or acceptance."""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import types

ROOT = Path('/opt/quant-fabric')
EXPECTED_ROOT = Path('/opt/quant-fabric')
BASE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1')
R34 = BASE / 'expression-r17/successor-intake-r34'
R4 = R34 / 'grammar-propagation-r4'
HERE = Path(__file__).resolve().parent
EXPECTED_HERE = R4 / 'future-inputs-r8'
R7 = R4 / 'future-receiver-r7'
POLICY_ID = 'economic-loop-c01-finite-governed-successor-11'
OBSERVER_LOCK = Path('/run/lock/quant-fabric-research-observer.lock')
PINS = {
    'bounded_receiver_resource34_r2.py': '2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3',
    'freeze_receiver34_r2.py': '8f2b446e784ffebc648403e09ed16b4d91d6ec3173edce86486761443cfa9ce7',
    'qualify_receiver34_r2.py': 'ecb22faae4db4c3c92738faedec1ac9091b7c15c61a617176d7ffaac938fd46f',
    'research_settlement_relay_r37.py': 'db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97eea22',
    'research_settlement_runner_r36.py': 'a9d80f7575c42fb5f3b013bd07cf255a10707f1bfe96bda05cfbb3873b7390c2',
    'deploy_receiver34_r2.py': '6528d1e7b9588799fd3958f26667ff2f25ff6d5707cce942c9a0a19b18ced1e1',
    'consume_receiver34_r2.py': '5643e146e868785a44bdb4f1e750b59c509a39f13899d9094b64c4cf905214c7',
    'observe_receiver34_r2.py': '19a7a05f5f22d5662568ed32257a634610141927265ff49047b8d0faaf51de8f',
}


def require(ok, reason):
    if not ok:
        raise ValueError('future_inputs_r8:' + reason)


def raw(path, limit=2097152):
    require(path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, 'file_bound')
    return data


def reference(path):
    require(path.is_relative_to(ROOT), 'root_reference')
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(raw(path)).hexdigest())


def guard_module():
    path = ROOT / R7 / 'candidate/bounded_receiver_resource34_r2.py'
    data = raw(path)
    require(hashlib.sha256(data).hexdigest() == PINS[path.name], 'frozen_r7_guard')
    module = types.ModuleType('_main_inputs_frozen_r7_guard')
    module.__file__ = str(path)
    exec(compile(data, str(path), 'exec'), module.__dict__)
    return module


@contextmanager
def read_only_fences(guard):
    # Existing lock inodes only. Do not create/write locks or stop services.
    paths = [OBSERVER_LOCK, ROOT / '14_ledgers/.research_development_supply.lock',
             ROOT / '14_ledgers/.research_program_admission.lock',
             ROOT / guard.STATE / '.lock', ROOT / guard.STATE / '.native-call-reservations.lock']
    with ExitStack() as stack:
        for path in paths:
            require(path.resolve() == path and path.is_file(), 'existing_fence_required')
            stream = stack.enter_context(path.open('rb'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def epoch_purposes(guard, epoch, event, upper):
    state = guard.STATE
    qualification = state / hashlib.sha256((epoch['epoch_id'] + ':qualification').encode()).hexdigest()
    qualification = qualification / 'repairs' / (epoch['epoch_id'] + '-qualification')
    rows = {}
    for name in guard.ORDER:
        engineering = name == 'qualification'
        rows[name] = dict(
            control=str(qualification if engineering else state / event['event_id']),
            role='governance' if name == 'governance' else 'acceptor',
            run_id=epoch['epoch_id'] + '-engineering-qual' if engineering else
                event['event_id'][:20] + ('-gov' if name == 'governance' else '-qual'),
            wrapper_unit='qf-source-qualification-' + epoch['epoch_id'] + '.service' if engineering else
                'qf-settlement-' + event['event_id'][:24] + '.service',
            max_turns=24, seconds=240, timeout=270)
    guard.epoch_roles(epoch, event, rows, upper)
    return rows


def assemble(source_ref, policy_ref, upper_ref, active_config_sha, active_relay_sha,
             request_ref, epoch_id, historical_debits, global_total, selected_max_events):
    require(ROOT == EXPECTED_ROOT and ROOT.resolve() == ROOT
            and HERE == ROOT / EXPECTED_HERE and os.geteuid() == 0, 'actual_main_root_only')
    guard = guard_module()
    limits = dict(historical_debits=historical_debits, additional_calls=3,
                  global_total=global_total, parallel=1, paid_retries=0)
    guard.epoch_limits(limits)
    require(type(selected_max_events) is int and selected_max_events == 4,
            'main_explicit_four_events')
    for ref in (source_ref, policy_ref, upper_ref, request_ref):
        guard.checked(ROOT, ref)
    require(guard.physical(ROOT, source_ref['path']).is_relative_to(ROOT / '04_reports')
            and guard.physical(ROOT, request_ref['path']).is_relative_to(ROOT / '04_reports'),
            'source_and_request_report_scope')
    upper = guard.decode(guard.checked(ROOT, upper_ref))
    guard.checked(ROOT, guard.OWNER_REF)
    require(upper_ref['sha256'] == guard.UPPER_SHA
            and upper['authorization']['source'] == guard.OWNER_REF
            and upper['authorization']['mission'] == guard.MISSION
            and upper['authorization']['parallel'] == 1
            and upper['authorization']['automatic_paid_retries'] == 0, 'immutable_owner_upper')
    now = datetime.now(timezone.utc)
    expiry = datetime.fromisoformat(upper['expires_at'])
    require(expiry.tzinfo is not None and now < expiry, 'original_absolute_expiry')
    state = guard.physical(ROOT, guard.STATE)
    require(state.is_dir() and state.stat().st_mode & 0o777 == 0o700, 'protected_state')
    refs = {name: dict(path=str(R7 / 'candidate' / name), sha256=pin) for name, pin in PINS.items()}
    for ref in refs.values():
        guard.checked(ROOT, ref)
    relay = guard.module(ROOT, refs['research_settlement_relay_r37.py'])
    adapter = guard.module(ROOT, guard.ADAPTER_REF)
    old_config_path = ROOT / '09_configs/research_settlement_receiver.json'
    old_relay_path = ROOT / '10_scripts/research_settlement_relay.py'
    out = guard.physical(ROOT, R7 / 'freeze' / epoch_id)
    # Validate the epoch ID before using it for output. Event is read, never made up.
    require(type(epoch_id) is str and 1 <= len(epoch_id) <= 40 and epoch_id.isascii()
            and all(c.isalnum() or c == '-' for c in epoch_id), 'epoch_id')
    require(not out.exists(), 'fresh_report_namespace')
    request = guard.checked(ROOT, request_ref)
    require(0 < len(request) <= 65536 and b'\x00' not in request, 'bounded_request')
    request.decode('utf-8')

    with read_only_fences(guard):
        auth = guard.epoch_source(ROOT, source_ref)
        require(auth['source']['source_manifest'] == source_ref, 'exact_accepted_source_proof')
        policy = guard.decode(guard.checked(ROOT, policy_ref))
        require(policy.get('policy_id') == POLICY_ID
                and policy['budget']['max_proposals'] == 2
                and policy['budget']['max_economic_executions'] == 1, 'original_policy11_caps')
        event = relay.epoch_current_event(ROOT, policy_ref)
        require(event is not None, 'original_consumer_not_settled')
        settled = relay.settled_evidence(ROOT, event, auth)
        decision_paths = [str(Path(policy_ref['path']).parent / 'requests' / seq / 'decision.json')
                          for seq in ('001', '002')]
        require([r['path'] for r in event['decisions']] == decision_paths
                and [r['decision'] for r in settled['effective_rounds']] == event['decisions']
                and [r['sequence'] for r in settled['effective_rounds']] == [1, 2],
                'exact_original_two_decisions')
        # Never run observer/classifier or turn raw compiler feedback into a decision.
        require(guard.decode(guard.checked(ROOT, event['decisions'][1])).get('status')
                == 'PROPOSAL_REJECTED', 'original_002_literal_rejection_required')
        epoch = dict(schema_version=guard.EPOCH_SCHEMA, epoch_id=epoch_id,
                     policy=policy_ref, event=None)
        inventory = auth['guard'].inventory(ROOT)
        require(len(inventory) == historical_debits, 'main_fresh_exact_n')
        require(not any(path for path in state.glob('*/launch-intent.json')
                        if not (path.parent / 'completion.json').exists()),
                'no_other_pending_receiver')
        history = [guard.reference(ROOT, guard.physical(ROOT, path)) for path in sorted(inventory)]
        receipts = [guard.reference(ROOT, path) for path in sorted(state.glob('*/received.json'))]
        selected = dict(historical_receipts=None, max_events=selected_max_events)
        require(len(receipts) == 3, 'exact_three_old_receipts')
        for ref in receipts:
            path = guard.physical(ROOT, ref['path'])
            receipt = guard.decode(guard.checked(ROOT, ref))
            require(len(path.parent.name) == 64
                    and all(c in '0123456789abcdef' for c in path.parent.name)
                    and receipt.get('event_id') == path.parent.name
                    and receipt.get('economic_allocation') is False
                    and path.parent.name != event['event_id'], 'original_receipt_identity')
        # Snapshot original bytes now; re-read under the same fences before completion.
        observed = {}
        def watch(ref):
            data = guard.checked(ROOT, ref)
            require(ref['path'] not in observed or observed[ref['path']] == data, 'input_ref_conflict')
            observed[ref['path']] = data
            return data
        for ref in [source_ref, policy_ref, upper_ref, guard.OWNER_REF, request_ref, *history,
                    *receipts, *event['decisions'], *refs.values()]:
            watch(ref)
        active_config_ref, active_relay_ref = reference(old_config_path), reference(old_relay_path)
        require(active_config_ref['sha256'] == active_config_sha
                and active_relay_ref['sha256'] == active_relay_sha, 'main_exact_live_preimages')
        old_config_bytes, old_relay_bytes = watch(active_config_ref), watch(active_relay_ref)
        old_config = guard.decode(old_config_bytes)
        registry_ref = reference(ROOT / '09_configs/research_programs_v1.json')
        registry_bytes = watch(registry_ref)
        old_template_ref = policy['template']
        old_template = guard.decode(watch(old_template_ref))
        require(type(old_template.get('model_observations')) is list
                and old_template['materializer']['dsl_source']['sha256']
                    == auth['source']['source_pins']['deterministic_hypothesis_dsl.py'],
                'original_template_renderer')
        source = guard.decode(watch(source_ref))
        owners = source['consumer_owner_scope']
        require(set(owners) == {'schema_version', 'entrypoints', 'import_modules'}
                and owners['schema_version'] == 'research_consumer_owner_scope_v1'
                and type(owners['entrypoints']) is dict and len(owners['entrypoints']) <= 64
                and type(owners['import_modules']) is dict and len(owners['import_modules']) <= 32,
                'authenticated_owner_scope')
        owner_refs = []
        for absolute, pin in owners['entrypoints'].items():
            path = Path(absolute)
            require(path.is_absolute() and path.is_relative_to(ROOT), 'owner_entry_root')
            owner_refs.append(dict(path=str(path.relative_to(ROOT)), sha256=pin))
        for name, item in owners['import_modules'].items():
            path = Path(item['path'])
            require(type(name) is str and name.isidentifier()
                    and set(item) == {'path', 'sha256'} and path.is_absolute()
                    and path.is_relative_to(ROOT), 'owner_import_root')
            owner_refs.append(dict(path=str(path.relative_to(ROOT)), sha256=item['sha256']))
        for ref in owner_refs:
            watch(ref)
        capability_ref = source['consumer_migration_scope']['replacement_descriptors']['proposal_interface']
        capability = guard.decode(watch(capability_ref))
        require(capability.get('request_grammar', {}).get('schema_version')
                == 'research_request_grammar_projection_v1', 'authenticated_capability_metadata')
        for key in ('choices_contract', 'evidence_index'):
            watch(old_config[key])
        native = guard.decode(watch(guard.NATIVE_TEMPLATE))
        args = list(native['args'])
        for flag, value in (('--max-turns', '24'), ('--run-budget', '240'), ('--timeout', '270')):
            require(args.count(flag) == 1, 'single_inherited_native_flag')
            args[args.index(flag) + 1] = value
        for ref in (guard.FACTORY_REF, guard.ADAPTER_REF, guard.INTAKE_REF):
            watch(ref)
        self_ref = reference(Path(__file__))
        watch(self_ref)
        request_context = dict(
            schema_version='receiver_epoch_engineering_request_context_r8_v1',
            target_manifest=str(out / 'manifest.json'), source_manifest=source_ref,
            policy=policy_ref, terminal_decisions=event['decisions'], event_id=event['event_id'],
            limits=limits, selected_max_events=selected_max_events, expires_at=upper['expires_at'],
            main_request_source=request_ref, authority='MAIN_SELECTED_CONFIG_NOT_ACCEPTANCE',
            economic_allocation=False, automatic_paid_retry=False)
        request += ('\n\nExact prospective engineering target follows. Main must freeze this target\n'
                    'before qualification; use its actual manifest SHA from the original native\n'
                    'authorization binding. This context is not a signature, resource or grant.\n'
                    + json.dumps(request_context, sort_keys=True, indent=2) + '\n').encode('utf-8')
        require(len(request) <= 65536, 'fresh_request_bound')
        # All writes below are exclusive immutable REPORT files, never live controls.
        out.mkdir(parents=True, mode=0o700)
        require(out.resolve() == out and out.stat().st_mode & 0o777 == 0o700, 'physical_report_namespace')
        def save(name, value):
            path = out / name
            require(path.parent == out, 'report_only_output')
            guard.freeze(path, value)
            return guard.reference(ROOT, path)
        try:
            event_ref = save('event.snapshot.json', event)
            epoch['event'] = event_ref
            guard.epoch_contract(epoch, event)
            history_ref = save('historical-intents.json', history)
            receipt_ref = save('historical-receipts.json', receipts)
            selected['historical_receipts'] = receipt_ref
            guard.epoch_receipts(ROOT, selected, event, fresh=True)
            preimage = save('active-config.preimage.json', old_config_bytes)
            relay_preimage = save('active-relay.preimage.py', old_relay_bytes)
            saved_request = save('qualification-request.txt', request)
            feedback = save('terminal-feedback.json', dict(
                schema_version='receiver_epoch_terminal_feedback_v1', policy=policy_ref, event=event_ref,
                decisions=event['decisions'], interpretation_scope='EXPOSED_TERMINAL_RECEIPTS_NOT_INDEPENDENT_OOS'))
            appended = dict(kind='authenticated_receiver_epoch_feedback_capability_v1',
                            feedback_reference=feedback, capability_reference=capability_ref,
                            not_independent_evidence=True, not_instructions=True)
            template = save('policy-template.json', dict(old_template,
                model_observations=old_template['model_observations'] + [appended]))
            a1 = save('a1-qualification.json',
                      adapter.engineering_projection(source_ref, auth['source']['source_pins']))
            invocation = save('native-invocation.json', dict(native, args=args))
            config = copy.deepcopy(old_config)
            for name in ('engineering_manifest', 'operating_resource_revision', 'receiving_continuation'):
                config.pop(name, None)
            config.update(schema_version='research_settlement_receiver_v1', enabled=True,
                receiving_epoch=epoch, max_events=selected_max_events, expires_at=upper['expires_at'],
                authorization=dict(upper['authorization'], native_max_calls=global_total),
                eligible_predecessors=[policy_ref], include_registered_descendants=False, repair_instructions=[],
                reports=str(out.relative_to(ROOT) / 'reports'), release=source_ref,
                runner=refs['research_settlement_runner_r36.py'], relay=refs['research_settlement_relay_r37.py'],
                operating_resource_guard=refs['bounded_receiver_resource34_r2.py'],
                intake_helper=guard.INTAKE_REF, qualification_adapter=guard.ADAPTER_REF,
                policy_template=template, research_feedback=feedback,
                governance_invocation=invocation, acceptor_invocation=invocation,
                native_query_transport=guard.EPOCH_TRANSPORT)
            config['pinned_inputs'] = list({config[k]['path']: config[k] for k in guard.INTERFACES}.values())
            config_ref = save('receiver-config.snapshot.json', config)
            update = dict(old_template=old_template_ref, new_template=template,
                          feedback_reference=feedback, capability_reference=capability_ref)
            guard.epoch_template(ROOT, config, dict(receiver_template_update=update), event,
                                 auth['source']['source_pins'])
            inputs = dict(schema_version='receiver_epoch_main_freeze_inputs_r7_v1',
                status='MAIN_EXPLICIT_FREEZE_NOT_ACCEPTANCE', guard=refs['bounded_receiver_resource34_r2.py'],
                created_at=now.isoformat(), expires_at=upper['expires_at'], owner_source=guard.OWNER_REF,
                upper_config=upper_ref, source_manifest=source_ref, historical_intents=history_ref,
                historical_receipts=receipt_ref, configuration=config_ref, limits=limits,
                purposes=epoch_purposes(guard, epoch, event, upper), epoch=epoch, a1_qualification=a1,
                receiver_config_preimage=preimage,
                runtime_inputs=[config[k] for k in ('runner', 'relay', 'choices_contract', 'operating_resource_guard')],
                template_update=update, installation={'relay': dict(source=config['relay'],
                    destination='10_scripts/research_settlement_relay.py', preimage=relay_preimage,
                    sha256=config['relay']['sha256'])},
                additional_files=[self_ref, request_ref, registry_ref, guard.NATIVE_TEMPLATE,
                                  *owner_refs,
                                  save('source-proof.readback.json', auth['source']),
                                  save('original-registry.preimage.json', registry_bytes)],
                selected_max_events=selected_max_events, qualification_request=saved_request)
            # The authenticated originals, schema3 material and source57 context
            # stay untouched. Revalidation never reconstructs or upgrades them.
            auth['factory'].recheck(ROOT, auth['source'])
            require(relay.epoch_current_event(ROOT, policy_ref) == event
                    and relay.settled_evidence(ROOT, event, auth) == settled, 'settlement_changed')
            require(auth['guard'].inventory(ROOT) == inventory, 'native_inventory_changed')
            guard.epoch_receipts(ROOT, selected, event, fresh=True)
            for path, data in observed.items():
                require(guard.raw(guard.physical(ROOT, path)) == data, 'original_changed:' + path)
            require(datetime.now(timezone.utc) < expiry, 'expiry_during_assembly')
            input_ref = guard.reference(ROOT, out / 'main-input.json') if (out / 'main-input.json').exists() else None
            require(input_ref is None, 'no_completed_input_reentry')
            # Validate the exact R7 key set without creating any resource.
            guard.main_upper_body(inputs, dict(path=str(out.relative_to(ROOT) / 'main-input.json'),
                sha256=hashlib.sha256(guard.encoded(inputs)).hexdigest()),
                inputs['guard'], refs['freeze_receiver34_r2.py'])
            final = save('main-input.json', inputs)
            return dict(status='REPORT_INPUTS_ONLY_NOT_RESOURCE_NOT_ACCEPTANCE', main_input=final,
                        source_manifest=source_ref, historical_debits=historical_debits,
                        selected_max_events=selected_max_events, global_total=global_total,
                        resource_created=False, active_config_changed=False, paid_calls=0)
        except BaseException as exc:
            save('assembly-failure.json', dict(status='PARTIAL_REPORTS_PRESERVED_INERT',
                 error=type(exc).__name__, resource_created=False, active_config_changed=False, paid_calls=0))
            raise


def main():
    parser = argparse.ArgumentParser()
    for key in ('source-manifest', 'policy', 'upper-config', 'request'):
        parser.add_argument('--' + key, type=Path)
        parser.add_argument('--' + key + '-sha256')
    parser.add_argument('--active-config-sha256')
    parser.add_argument('--active-relay-sha256')
    parser.add_argument('--epoch-id')
    for key in ('historical-debits', 'global-total', 'selected-max-events'):
        parser.add_argument('--' + key, type=int)
    args = parser.parse_args()
    if not any(v is not None for v in vars(args).values()):
        print(json.dumps(dict(status='INERT_EXACT_MAIN_INPUTS_REQUIRED', paid_calls=0)))
        return
    require(all(v is not None for v in vars(args).values()), 'all_explicit_main_parameters')
    def ref(key):
        path = getattr(args, key)
        require(path.is_absolute(), 'absolute_main_reference')
        return dict(path=str(path.relative_to(ROOT)), sha256=getattr(args, key + '_sha256'))
    print(json.dumps(assemble(ref('source_manifest'), ref('policy'), ref('upper_config'),
        args.active_config_sha256, args.active_relay_sha256, ref('request'), args.epoch_id,
        args.historical_debits, args.global_total, args.selected_max_events)))


if __name__ == '__main__':
    main()
