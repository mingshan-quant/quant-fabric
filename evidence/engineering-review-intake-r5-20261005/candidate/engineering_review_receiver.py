"""One bounded engineering intake tick, called by the existing notifier.

No scheduler, signature writer, economic grant or automatic retry.  An accepted
entry configuration is not a grant: the original applicable resource, upper
cost permission and complete guarded sandbox are required before claim/start.
Construction never requires the target review's future acceptance. Native
capture and canonical acceptance remain distinct stages.
"""
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

STATE = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/engineering-review-intake-r2'
CAPTURE_PATH = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/native-capture-r4/native_run.py'
CAPTURE_SHA = '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
RESOURCE_GUARD_SHA = '2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3'
CORE = {
    'active_root_contract': ('10_scripts/active_root_contract.py', 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68'),
    'canonical_delivery_registry': ('10_scripts/canonical_delivery_registry.py', 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff'),
}
MAX_META = 262144
REQUEST_FIELDS = {'task_id', 'source_id', 'target_manifest', 'permission_manifest', 'permission_acceptance', 'prompt'}
PERMISSION_FIELDS = {'issuer', 'purpose', 'actor', 'not_before', 'expires_at', 'maximum_native_calls',
                     'automatic_retry', 'economic_execution', 'target_manifest', 'prompt', 'sources', 'native_argv', 'limits',
                     'trigger_job_id', 'native_resource', 'cost_balance'}


def require(ok, why):
    if not ok:
        raise ValueError('engineering_review:' + why)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def strict(raw):
    def pairs(items):
        out = {}
        for k, v in items:
            require(k not in out, 'duplicate_json_key')
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: require(False, 'nonfinite_json'))


def physical(root, relative):
    root = Path(root).resolve()
    p = Path(relative)
    require(not p.is_absolute() and p.parts and '..' not in p.parts and len(str(p)) <= 4096, 'relative_path')
    out = root
    for part in p.parts:
        out = out / part
        require(not out.is_symlink(), 'symlink')
    require(out.resolve().is_relative_to(root), 'root_escape')
    return out


def raw(path, maximum=MAX_META):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_size <= maximum, 'regular_bounded_file')
        with os.fdopen(fd, 'rb', closefd=False) as handle:
            data = handle.read(maximum + 1)
        require(len(data) <= maximum, 'read_limit')
        return data
    finally:
        os.close(fd)


def checked(root, ref):
    require(type(ref) is dict and set(ref) == {'path', 'sha256', 'size_bytes'}
            and type(ref['size_bytes']) is int and 0 <= ref['size_bytes'] <= MAX_META
            and type(ref['sha256']) is str and len(ref['sha256']) == 64, 'reference_shape')
    b = raw(physical(root, ref['path']))
    require(len(b) == ref['size_bytes'] and digest(b) == ref['sha256'], 'reference_pin')
    return b


def stamp(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(t.tzinfo is not None, 'timezone_required')
    return t.astimezone(timezone.utc)


def atomic(path, value):
    require(len(encoded(value)) <= MAX_META, 'ledger_write_bound')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.write-')
    try:
        with os.fdopen(fd, 'wb') as h:
            h.write(encoded(value)); h.flush(); os.fsync(h.fileno())
        os.replace(temporary, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextlib.contextmanager
def locked(root):
    state = physical(root, STATE)
    state.mkdir(parents=True, exist_ok=True)
    fd = os.open(physical(root, STATE + '/claim.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), 'regular_lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield state
    finally:
        os.close(fd)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def registry(root):
    # Verify both trusted authority sources before importing either one.
    for _, (p, sha) in CORE.items():
        require(digest(raw(physical(root, p))) == sha, 'authority_source_pin')
    old = sys.modules.get('active_root_contract')
    previous_root = os.environ.get('QF_ROOT')
    try:
        os.environ['QF_ROOT'] = str(Path(root).resolve())
        sys.modules['active_root_contract'] = module('active_root_contract', physical(root, CORE['active_root_contract'][0]))
        return module('_engineering_registry', physical(root, CORE['canonical_delivery_registry'][0]))
    finally:
        if old is None:
            sys.modules.pop('active_root_contract', None)
        else:
            sys.modules['active_root_contract'] = old
        if previous_root is None:
            os.environ.pop('QF_ROOT', None)
        else:
            os.environ['QF_ROOT'] = previous_root


def acceptance(root, reg, signature_ref, manifest_ref, state, recovering=False):
    require(Path(signature_ref['path']).parts[0] == '15_hub_acceptance'
            and Path(manifest_ref['path']).parts[0] == '04_reports', 'authority_location')
    sig = strict(checked(root, signature_ref))
    require(not reg.acceptance_contract_errors(sig), 'signature_contract')
    if not recovering:
        require(sig['active_root_sha256'] == reg.root_sha256(), 'current_root')
    require(Path(sig['manifest_path']) == physical(root, manifest_ref['path'])
            and sig['manifest_sha256'] == manifest_ref['sha256'], 'signed_manifest_binding')
    rows = state.get('canonical_accepted', [])
    require(any(r.get('canonical_accepted') is True and r.get('source') == 'signed_hub_acceptance_v3'
                and r.get('manifest_sha256') == manifest_ref['sha256']
                and Path(r.get('manifest_path', '')) == physical(root, manifest_ref['path'])
                and r.get('active_root_sha256') == sig['active_root_sha256']
                and r.get('acceptance_evidence_sha256') == signature_ref['sha256']
                and Path(r.get('acceptance_evidence_path', '')) == physical(root, signature_ref['path'])
                for r in rows), 'registry_acceptance')
    return sig


def authorize(root, request, reg, now, recovering=False):
    require(type(request) is dict and set(request) == REQUEST_FIELDS, 'request_shape')
    for k in ('task_id', 'source_id'):
        require(type(request[k]) is str and 1 <= len(request[k]) <= 120
                and all(c.isascii() and (c.isalnum() or c in '-_.:') for c in request[k]), 'request_identity')
    target = checked(root, request['target_manifest'])
    require(Path(request['target_manifest']['path']).parts[0] == '04_reports', 'target_location')
    prompt = checked(root, request['prompt'])
    require(len(prompt) <= 27000, 'prompt_transport_bytes')
    prompt.decode('utf-8')
    manifest = strict(checked(root, request['permission_manifest']))
    p = manifest.get('engineering_review_dispatch', {})
    require(set(p) == PERMISSION_FIELDS and p['issuer'] == 'BUILDER_DISPATCH_CONFIGURATION_NOT_HERMES_GOVERNANCE_GRANT'
            and p['purpose'] == 'ENGINEERING_REVIEW_ONLY' and p['actor'] == 'cloud-hub-01 / Hermes'
            and p['maximum_native_calls'] == 1 and type(p['maximum_native_calls']) is int
            and p['automatic_retry'] is False and p['economic_execution'] is False
            and p['trigger_job_id'] == 'd786d873fc34', 'engineering_permission')
    require(p['target_manifest'] == request['target_manifest'] and p['prompt'] == request['prompt'], 'permission_target')
    require(stamp(p['not_before']) < stamp(p['expires_at']), 'permission_window')
    if not recovering:
        require(stamp(p['not_before']) <= now < stamp(p['expires_at']), 'expired_or_not_yet_valid')
    # No native-source import, claim or debit precedes applicable acceptance.
    sig = strict(checked(root, request['permission_acceptance']))
    require(not reg.acceptance_contract_errors(sig), 'signature_contract')
    state = reg.refresh()
    acceptance(root, reg, request['permission_acceptance'], request['permission_manifest'], state, recovering)
    sources = p['sources']
    require(set(sources) == {'receiver', 'notifier', 'capture', 'native_cli'}, 'source_inventory')
    for ref in sources.values():
        checked(root, ref)
    require(physical(root, sources['receiver']['path']) == Path(__file__).resolve(), 'receiver_identity')
    require(sources['capture']['path'] == CAPTURE_PATH and sources['capture']['sha256'] == CAPTURE_SHA, 'original_capture_only')
    require(sources['notifier']['path'] == '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py', 'existing_trigger')
    argv = p['native_argv']
    require(type(argv) is list and 2 <= len(argv) <= 128 and all(type(x) is str for x in argv)
            and argv[0] == str(physical(root, sources['native_cli']['path'])) and argv[1] == 'chat'
            and len(encoded(argv)) <= 27000
            and sum(len(x.encode('utf-16-le')) // 2 + 1 for x in argv) <= 30000, 'frozen_native_argv')
    return p, prompt, state


def original_resource_bindings(root, request, dispatch, now, guard, context, recovering=False):
    """Consume the original resource API, not a new grant ID or signature label.

The legacy source's actual validator remains authoritative.  Its old/spent,
expired and incompatible scopes fail unchanged. A mere accepted delivery is
never an applicable resource. Cost specification is bound in its original config; a post-freeze balance
snapshot is hash-bound by separately accepted supplemental admission, not C.
"""
    n = dispatch['native_resource']
    require(type(n) is dict and set(n) == {'guard', 'revision_ref', 'resource_manifest', 'directory', 'intent', 'purpose_name', 'value'}, 'applicable_resource_missing')
    # Supplemental accepted admission A is frozen AFTER original M/C/R/B.
    # It is not the original resource manifest M and does not occur in R/C/M.
    resource_manifest = n['resource_manifest']
    require(type(resource_manifest) is dict and set(resource_manifest) == {'path','sha256'}, 'original_resource_manifest_ref')
    admission_ref = {k: request['permission_manifest'][k] for k in ('path','sha256')}
    require(context['revision']['manifest'] == resource_manifest
            and resource_manifest != admission_ref, 'original_resource_manifest_distinct_from_admission')
    purpose = context['purposes'].get(n['purpose_name'])
    require(n['purpose_name'] == 'qualification' and purpose is not None
            and purpose.get('role') == 'acceptor', 'original_qualification_only')
    # Original guard's qualification authorization covers its own original M.
    # A supplemental technical entry cannot retarget or broaden that authority.
    require({k: request['target_manifest'][k] for k in ('path','sha256')} == resource_manifest,
            'original_qualification_target')
    config = context['configuration']
    bound = config.get('native_review_cost_bound')
    require(type(bound) is dict and set(bound) == {'provider', 'model', 'currency', 'maximum_cost', 'quote'}, 'acyclic_cost_specification_required')
    for k in ('provider', 'model', 'currency'):
        require(type(bound[k]) is str and bool(bound[k]), 'provider_model_currency')
    # A Builder's cost field cannot expand the original governance upper cap.
    # The original guard already authenticates this upper_config exact reference.
    upper = strict(guard.checked(root, context['revision']['upper_config']))
    cap = upper.get('authorization', {}).get('native_review_cost_bound')
    require(type(cap) is dict and set(cap) == {'provider','model','currency','maximum_cost'}
            and all(cap.get(k) == bound[k] for k in ('provider','model','currency'))
            and type(cap['maximum_cost']) in (int,float) and math.isfinite(cap['maximum_cost'])
            and cap['maximum_cost'] >= 0, 'original_upper_cost_permission_missing')
    maximum = bound['maximum_cost']
    require(type(maximum) in (int, float) and math.isfinite(maximum) and 0 <= maximum <= cap['maximum_cost'], 'cost_cap')
    quote = strict(checked(root, bound['quote']))
    # Post-freeze B may bind H(R). Its ref is accepted in late A, never in C.
    balance = strict(checked(root, dispatch['cost_balance']))
    require(quote.get('cost_basis') == 'BOUNDED_PROVIDER_PRICE_NOT_ESTIMATE'
            and (maximum > 0 or quote.get('verified_free_service') is True), 'actual_provider_cost_evidence')
    require(all(quote.get(k) == balance.get(k) == bound[k] for k in ('provider', 'model', 'currency')), 'provider_quote_balance_identity')
    require(quote.get('bounded_worst_case_cost') == maximum
            and type(balance.get('available_for_resource')) in (int, float)
            and math.isfinite(balance['available_for_resource']) and balance['available_for_resource'] >= maximum
            and balance.get('resource_revision') == n['revision_ref'], 'remaining_balance_or_cost_cap')
    if not recovering:
        require(stamp(quote['observed_at']) <= now < stamp(quote['valid_until'])
                and stamp(balance['observed_at']) <= now < stamp(balance['valid_until']), 'cost_quote_or_balance_expired')
    argv = dispatch['native_argv']
    for flag, key in [('--provider', 'provider'), ('--model', 'model')]:
        require(argv.count(flag) == 1 and argv.index(flag) + 1 < len(argv)
                and argv[argv.index(flag) + 1] == bound[key], 'explicit_current_provider_model')
    require(config.get('native_review_argv') == argv, 'resource_native_argv')
    # The guard's invocation/reserve validates its original global inventory,
    # source, purpose, exact intent and no-parallel constraints before debit.
    physical(root, n['directory']); physical(root, n['intent'])
    return guard, n, context




def native_resource(root, request, dispatch, now, recovering=False):
    """Real original validation remains mandatory; stage parser is not authority."""
    n = dispatch['native_resource']
    require(type(n) is dict and set(n) == {'guard','revision_ref','resource_manifest','directory','intent','purpose_name','value'},
            'applicable_resource_missing')
    checked(root, n['guard'])
    require(n['guard']['sha256'] == RESOURCE_GUARD_SHA, 'original_resource_guard_only')
    guard = module('_original_resource_guard', physical(root, n['guard']['path']))
    # Real Root/scope/expiry/inventory/source and original manifest projection
    # are checked here, unchanged. No synthetic/context input is used by tick.
    context = guard.validate(root, n['revision_ref'], observe=recovering)
    return original_resource_bindings(root, request, dispatch, now, guard, context, recovering)

def qualified_invocation(root, guard, native, context, dispatch, capture):
    """Read the original guard's complete, frozen sandbox argv and capture ID.

    No caller chooses a replacement launcher, capture directory, or native ID.
    The additional candidate restrictions narrow the original accepted scope.
    """
    binding = guard.invocation(root, physical(root, native['directory']), physical(root, native['intent']),
                               native['value'], native['revision_ref'], context, native['purpose_name'])
    require(binding.get('revision') == native['revision_ref'] and binding.get('purpose') == native['purpose_name'],
            'original_invocation_binding')
    document = strict(guard.checked(root, binding['invocation']))
    command = document['args']
    require(type(command) is list and all(type(x) is str for x in command)
            and len(command) <= 256 and len(encoded(command)) <= 27000
            and sum(len(x.encode('utf-16-le')) // 2 + 1 for x in command) <= 30000,
            'complete_transport_limit')
    require(command[0] in ('systemd-run', '/usr/bin/systemd-run'), 'original_systemd_entry')
    capture_path = str(physical(root, CAPTURE_PATH))
    require(command.count(capture_path) == 1, 'actual_capture_entry')
    position = command.index(capture_path)
    try:
        args = capture.arguments(command[position + 1:])
    except (SystemExit, capture.Refused) as exc:
        raise ValueError('engineering_review:original_capture_arguments') from exc
    require(args.mode == 'run' and args.command == dispatch['native_argv']
            and args.stdin is False and args.stdin_file is None, 'original_native_command')
    require({k: getattr(args, k) for k in capture.LIMIT_BOUNDS} == dispatch['limits'], 'original_capture_limits')
    prompt = {k: dispatch['prompt'][k] for k in ('path', 'sha256')}
    require(binding['request'] == prompt, 'original_prompt_binding')
    folder = physical(root, prompt['path']).parent
    require(folder.is_relative_to(physical(root, '04_reports')) and folder != physical(root, '04_reports')
            and Path(args.state_dir) == folder/'capture', 'original_capture_scope')
    physical(root, str(Path(args.state_dir).relative_to(root)))
    query = '--query-file' if '--query-file' in args.command else '--query'
    require(args.command.count(query) == 1 and args.command.index(query)+1 < len(args.command)
            and ('--query' if query == '--query-file' else '--query-file') not in args.command,
            'one_original_query')
    literal = args.command[args.command.index(query)+1]
    require(literal == (str(physical(root, prompt['path'])) if query == '--query-file'
                       else checked(root, dispatch['prompt']).decode('utf-8')), 'original_query_bytes')
    properties = {}
    for item in command[:position]:
        if not item.startswith('--property='):
            continue
        name, value = item[len('--property='):].split('=', 1)
        require(name not in properties, 'duplicate_sandbox_property')
        properties[name] = value
    require(properties.get('ProtectSystem') == 'strict' and properties.get('ProtectHome') == 'yes'
            and properties.get('PrivateTmp') == 'yes', 'strict_original_sandbox')
    # Only this original request/output subtree is writable. Broad Hermes home,
    # Root, ledger or acceptance-directory grants are not adopted by this entry.
    require(properties.get('ReadWritePaths', '').split() == [str(folder)]
            and not any(k in properties for k in ('BindPaths', 'BindReadOnlyPaths', 'TemporaryFileSystem', 'RootDirectory', 'RootImage')),
            'bounded_output_only_sandbox')
    for k in ('CPUQuota', 'MemoryMax', 'RuntimeMaxSec', 'TimeoutStopSec'):
        require(properties.get(k), 'original_sandbox_bound:' + k)
    require(properties.get('ReadOnlyPaths') == str(physical(root, guard.STATE)), 'original_resource_readonly')
    require(command.count('/usr/bin/env') == 1
            and command[command.index('/usr/bin/env')+1:command.index('/usr/bin/env')+5]
            == ['-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS'], 'original_no_bypass')
    # Original guard validates all flags, environment, template, resource and unit.
    return command, args, binding



@contextlib.contextmanager
def original_submission_window(root, guard, native, binding):
    # The original submission_window is a validator, not a context manager.
    guard.submission_window(root, physical(root, native['directory']), physical(root, native['intent']),
                            native['value'], native['revision_ref'])
    lock_path = guard.physical(root, guard.STATE / '.native-call-reservations.lock')
    with guard.locked(lock_path):
        context = guard.validate(root, native['revision_ref'])
        current = guard.invocation(root, physical(root, native['directory']), physical(root, native['intent']),
                                   native['value'], native['revision_ref'], context, native['purpose_name'])
        require(current == binding, 'locked_original_invocation')
        intent = physical(root, native['intent'])
        require(guard.raw(intent.parent/'reservation-binding.json') == guard.encoded(binding), 'locked_original_reservation')
        recorded = guard.decode(guard.raw(intent))
        require(recorded.get('resource_revision') == native['revision_ref']
                and all(recorded.get(k) == native['value'][k] for k in ('unit','authorization_ref','status')),
                'locked_original_intent')
        guard.quiet(context, native['purpose_name'])
        yield

def submit_original(command):
    """Single invocation of the already guarded original sandbox, no shell/retry."""
    environment = dict(os.environ, PATH='/usr/bin:/bin')
    environment.pop('HERMES_YOLO', None)
    environment.pop('HERMES_ACCEPT_HOOKS', None)
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, env=environment, start_new_session=True)
    return process.pid  # Submission process only, not native execution/acceptance.

def result_acceptance(root, reg, request, record):
    if record['phase'] not in ('CAPTURED_AWAITING_ACCEPTANCE', 'ACCEPTED'):
        return record
    for row in reg.refresh().get('canonical_accepted', []):
        if (row.get('manifest_sha256') != request['target_manifest']['sha256']
                or Path(row.get('manifest_path', '')) != physical(root, request['target_manifest']['path'])
                or row.get('canonical_accepted') is not True
                or row.get('source') != 'signed_hub_acceptance_v3'):
            continue
        ap = Path(row.get('acceptance_evidence_path', ''))
        require(ap.is_relative_to(physical(root, '15_hub_acceptance')), 'result_acceptance_root')
        b = raw(physical(root, str(ap.relative_to(Path(root).resolve()))))
        require(digest(b) == row.get('acceptance_evidence_sha256'), 'result_acceptance_pin')
        sig = strict(b)
        # A prior signed acceptance or a zero-exit capture cannot impersonate this claim's result.
        if sig.get('review_id') != record['native_review_id']:
            continue
        require(not reg.acceptance_contract_errors(sig)
                and sig.get('manifest_sha256') == request['target_manifest']['sha256']
                and Path(sig.get('manifest_path', '')) == physical(root, request['target_manifest']['path'])
                and sig.get('active_root_sha256') == reg.root_sha256()
                and stamp(sig['reviewed_at']) >= stamp(record['claimed_at']), 'result_acceptance_contract')
        record.update(phase='ACCEPTED', acceptance_evidence_path=str(ap), acceptance_evidence_sha256=digest(b))
        return record
    return record


def handle(root, request, *, now=None, authority=None):
    """Default uses the real Registry; authority injection is for isolated tests only."""
    root = Path(root).resolve()
    now = stamp(now) if now else datetime.now(timezone.utc)
    with locked(root) as state:
        path = physical(root, STATE + '/claims.json')
        ledger = strict(raw(path)) if path.exists() else {'resources': {}, 'claims': {}}
        require(set(ledger) == {'resources', 'claims'} and len(ledger['claims']) <= 128, 'ledger_shape')
        require(type(request) is dict and set(request) == REQUEST_FIELDS, 'request_shape')
        # Global work identity does not include a caller-chosen task/run/queue name.
        key = digest(encoded({'target_manifest_sha256': request['target_manifest']['sha256']}))
        old = ledger['claims'].get(key)
        require(old is None or old['request'] == request, 'global_duplicate_identity_conflict')
        reg = authority if authority is not None else registry(root)
        p, data, registry_state = authorize(root, request, reg, now, recovering=old is not None)
        guard, native, context = native_resource(root, request, p, now, recovering=old is not None)
        # Exact original limit validator runs after authority/pins but before debit.
        capture = module('_engineering_capture', physical(root, CAPTURE_PATH))
        require(type(p['limits']) is dict and set(p['limits']) == set(capture.LIMIT_BOUNDS)
                and all(type(v) in (int, float) for v in p['limits'].values()), 'native_limit_shape')
        try:
            capture.validate_limits(p['limits'])
        except capture.Refused as exc:
            raise ValueError('engineering_review:native_limits_outside_original_bounds') from exc
        command, args, invocation_binding = qualified_invocation(root, guard, native, context, p, capture)
        resource_id = digest(encoded({'original_resource_path': native['revision_ref']['path']}))
        resource = ledger['resources'].get(resource_id)
        permission_sha = request['permission_manifest']['sha256']
        require(resource is None or resource['permission_sha256'] == permission_sha, 'resource_cannot_be_reset_or_repinned')
        require(resource is None or resource['used'] == resource['maximum'] == 1, 'resource_counter_integrity')
        if old is None:
            require(len(ledger['claims']) < 128, 'global_ledger_full')
            require(not any(r['phase'] in ('RESERVING_ORIGINAL_RESOURCE', 'CLAIMED', 'DISPATCH_REQUESTED', 'UNKNOWN') for r in ledger['claims'].values()), 'unknown_global_fence')
            require(resource is None, 'resource_exhausted')
            require(not any(r.get('manifest_sha256') == request['target_manifest']['sha256']
                            and r.get('canonical_accepted') is True for r in registry_state.get('canonical_accepted', [])), 'target_already_accepted')
            old = {'claim_id': key, 'request': request, 'phase': 'CLAIMED', 'claimed_at': now.isoformat(),
                   'resource_id': resource_id, 'native_resource_revision': native['revision_ref'],
                   'permission_sha256': permission_sha, 'native_start_observed': False,
                   'native_review_id': args.run_id, 'original_invocation': invocation_binding}
            ledger['resources'][resource_id] = {'permission_sha256': permission_sha, 'used': 1, 'maximum': 1,
                                              'authority': 'LOCAL_ADMISSION_HOLD_NOT_UPPER_DEBIT'}
            ledger['claims'][key] = old
            old['phase'] = 'RESERVING_ORIGINAL_RESOURCE'
            atomic(path, ledger)  # Recoverable intent, not successful claim/upper debit.
            reserved = guard.reserve(root, physical(root, native['directory']), physical(root, native['intent']),
                                     native['value'], native['revision_ref'])
            require(reserved is True, 'upstream_already_reserved_collect_only')
            old['phase'] = 'CLAIMED'
            atomic(path, ledger)  # Actual original global reservation precedes claim/start.
            fresh = True
        else:
            fresh = False
            if old['phase'] in ('ACCEPTED', 'CAPTURE_FAILED'):
                return old
        require(old['original_invocation'] == invocation_binding and old['native_review_id'] == args.run_id,
                'claim_invocation_drift')
        if fresh:
            # Recheck signed entry qualification, real resource/cost and original
            # full invocation, then hold the original submission lock while starting.
            authorize(root, request, reg, datetime.now(timezone.utc), recovering=False)
            _, _, current = native_resource(root, request, p, datetime.now(timezone.utc), recovering=False)
            current_command, _, current_binding = qualified_invocation(root, guard, native, current, p, capture)
            require(current_command == command and current_binding == invocation_binding, 'prestart_invocation_drift')
            with original_submission_window(root, guard, native, invocation_binding):
                old['phase'] = 'DISPATCH_REQUESTED'
                atomic(path, ledger)  # Any interruption here permanently switches to collection only.
                try:
                    old['submission_pid'] = submit_original(command)
                    old['submission_observed'] = True
                except OSError as exc:
                    old['submission_observed'] = False
                    old['submission_error'] = type(exc).__name__
                    old.update(phase='UNKNOWN', reason='SUBMISSION_UNCERTAIN_COLLECT_ONLY')
                    atomic(path, ledger)
                    return old
                atomic(path, ledger)
        # Native identity/state-dir are parsed from the actual original argv.
        # This process never calls capture.execute/reserve or relaunches a model.
        args.mode = 'collect'
        binding, run_key = capture.identity(args)
        attempt = Path(args.state_dir) / run_key / capture.sha(args.attempt_id.encode())
        physical(root, str((attempt/'manifest.json').relative_to(root)))
        if not (attempt/'manifest.json').exists():
            old.update(phase='UNKNOWN', reason='RESOURCE_RESERVATION_OR_CLAIM_WITHOUT_NATIVE_MANIFEST_COLLECT_ONLY')
            atomic(path, ledger)
            return old
        try:
            with capture.locked_run(args) as (binding, run_key, run):
                manifest = strict(raw(attempt/'manifest.json'))
                expected_binding = dict(binding, run_key=run_key, attempt_id=args.attempt_id,
                                        authorization_ref=args.authorization_ref)
                if (manifest.get('mode') != 'run' or manifest.get('binding') != expected_binding
                        or manifest.get('limits') != p['limits'] or manifest.get('expected_session_id') is not None
                        or manifest.get('input') != {'bytes':0, 'sha256':digest(b''),
                            'argv_sha256':capture.sha(capture.encoded(args.command))}):
                    old.update(phase='UNKNOWN', reason='NATIVE_MANIFEST_SCOPE_OR_INPUT_MISMATCH_COLLECT_ONLY')
                    atomic(path, ledger)
                    return old
                receipt = capture.collect(attempt, binding, run_key, args)
                require(receipt['manifest_sha256'] == capture.sha(capture.encoded(manifest)), 'collected_manifest_identity')
        except (capture.Refused, BlockingIOError) as exc:
            old.update(phase='UNKNOWN', reason='NATIVE_COLLECTION_NOT_TERMINAL_COLLECT_ONLY',
                       collection_error=type(exc).__name__)
            atomic(path, ledger)
            return old
        proc = strict(raw(attempt / 'process.json')) if (attempt / 'process.json').exists() else {}
        old['native_start_observed'] = type(proc.get('pid')) is int and proc['pid'] > 0
        old['capture_receipt'] = {'path': str((attempt / 'receipt.json').relative_to(root)),
                                  'sha256': digest(raw(attempt / 'receipt.json'))}
        e = receipt['execution']
        if e['native_exit_code'] is None:
            old['phase'] = 'UNKNOWN'
        elif (e['origin'] == 'observed_process' and e['native_exit_code'] == 0
              and e.get('reason') == 'exited'
              and e['raw_complete'] is True and receipt['result_available'] is True
              and old['native_start_observed']):
            old['phase'] = 'CAPTURED_AWAITING_ACCEPTANCE'
        else:
            old['phase'] = 'CAPTURE_FAILED'
        result_acceptance(root, reg, request, old)
        atomic(path, ledger)
        return old


def tick(root='/opt/quant-fabric'):
    """One existing-trigger tick, at most 32 bounded pending files; no watcher loop."""
    root = Path(root).resolve()
    queue = physical(root, STATE + '/requests')
    if not queue.exists():
        return []
    paths = sorted(queue.glob('*.json'))
    require(len(paths) <= 32, 'bounded_request_inventory')
    out = []
    for p in paths:
        try:
            out.append(handle(root, strict(raw(physical(root, str(p.relative_to(root)))))))
        except (ValueError, OSError, KeyError, TypeError) as e:
            refusal = {'request_file': p.name, 'phase': 'REFUSED_OR_COLLECT_ONLY',
                       'error': type(e).__name__, 'reason': str(e)[:300],
                       'at': datetime.now(timezone.utc).isoformat(), 'new_dispatch': False}
            # Bounded sidecar diagnostic, never a canonical/acceptance record.
            directory = physical(root, STATE + '/refusals')
            directory.mkdir(parents=True, exist_ok=True)
            refpath = physical(root, STATE + '/refusals/' + digest(p.name.encode()) + '.json')
            require(refpath.exists() or len(list(directory.glob('*.json'))) < 128, 'refusal_inventory_full')
            atomic(refpath, refusal)
            out.append(refusal)
    return out
