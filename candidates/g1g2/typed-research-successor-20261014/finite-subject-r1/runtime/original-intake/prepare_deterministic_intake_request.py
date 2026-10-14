"""Read-only request preparation for the ORIGINAL zero-model Hermes intake.

Run as a finite standalone process. It neither enrolls, signs, grants, dispatches,
nor refunds. A fresh absent scope is a CAS preimage, never inferred authority.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from types import FunctionType, SimpleNamespace

PINS = {
    'research_deterministic_grant.py': '0745a2ccb696b79c656f3e3f18dbd9a9044f9b8776a7b295e3b08141ae5bcbc6',
    'research_development_supply_contract.py': 'e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259',
    'hermes_deterministic_intake.py': 'a54bf2690a2b708712ccd84016b3c768c8576b1e93bc3b6fd93cc780c6a8d96e',
    'intake_preparation_predicates.json': 'e9d5c536b772161cc914ae6a2a654941e14aa26138dee52e35bfad085f370982',
}
REFS = ('manifest', 'p0', 'p1', 'p2', 'criteria', 'judge_runtime_attestation')
SCHEMA = 'hermes_zero_model_delegation_request_v2'
MAX_INPUT = 1048576
ORIGINAL_CODES = frozenset()
CONTROL_SOURCE_SHA = 'b0eeff2a461020f3eb56550d3f3c5c8c6983ebea3a9e840eb82c623875b02b4e'
REQUIRED = ['owner_exact_identity','native_hermes_intake_identity','independent_source_review',
            'finite_resources_revocation_and_unknown','original_signer_registry_write_time',
            'no_paid_or_trading_authority']
FORBIDDEN = ['active_root_change','old_criteria_or_history_mutation','paid_provider_call',
             'live_trading_or_funds','sealed_OOS_access','economic_gate_change',
             'self_declared_canonical_acceptance']


class Refused(ValueError):
    pass


class ReadWindow:
    """Standalone process audit boundary; bounded reads, stable complete inputs.

    This is a preparation isolation check, not native issuer qualification.
    The hook stays installed; after close it is inert. No background threads or
    application imports are permitted by this finite entry.
    """
    def __init__(self, root):
        self.root = root; self.active = False; self.checking = False
        self.files = {}; self.bytes = 0

    def hook(self, event, args):
        if not self.active or self.checking:
            return
        if event.startswith(('socket.', 'subprocess.', 'sqlite3.')) or event in {
                'os.system', 'os.posix_spawn', 'os.fork', 'os.exec', 'os.remove',
                'os.rename', 'os.mkdir', 'os.rmdir', 'os.link', 'os.symlink',
                'os.truncate', 'os.chmod', 'os.chown'}:
            raise Refused('PREPARATION_EFFECT_FORBIDDEN')
        if event != 'open':
            return
        path, mode, flags = args
        need(not (isinstance(mode, str) and any(c in mode for c in 'wax+'))
             and not (isinstance(flags, int) and flags &
                      (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)),
             'PREPARATION_EFFECT_FORBIDDEN')
        if isinstance(path, int):
            return  # fdopen of an already audited read-only open
        self.checking = True
        try:
            target = physical(Path(path), self.root)
            st = target.lstat()
            need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= MAX_INPUT,
                 'FILE_BOUND_OR_ALIAS')
            identity = shape(st)
            if target in self.files:
                need(self.files[target] == identity, 'FILE_CHANGED')
            else:
                self.bytes += st.st_size
                need(len(self.files) < 512 and self.bytes <= 64 * 1024 * 1024,
                     'PREPARATION_READ_BOUND')
                self.files[target] = identity
        finally:
            self.checking = False

    def finish(self):
        for path, identity in self.files.items():
            need(physical(path, self.root) == path and shape(path.lstat()) == identity,
                 'FILE_CHANGED')

    def __enter__(self):
        sys.addaudithook(self.hook); self.active = True; return self

    def __exit__(self, kind, error, tb):
        try:
            if error is None:
                self.finish()
        finally:
            self.active = False


def need(ok, code):
    if not ok:
        raise Refused(code)


def shape(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns,
            st.st_mode, st.st_nlink)


def physical(path, root):
    path = Path(path)
    need(path.is_absolute() and path.is_relative_to(root), 'PATH_SCOPE')
    need(path.resolve(strict=True) == path, 'PATH_ALIAS')
    for part in (path, *path.parents):
        need(not stat.S_ISLNK(part.lstat().st_mode), 'PATH_ALIAS')
        if part == root:
            break
    return path


def read(path, root, limit=MAX_INPUT):
    path = physical(path, root)
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
         and 0 < before.st_size <= limit, 'FILE_BOUND_OR_ALIAS')
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        need(shape(os.fstat(stream.fileno())) == shape(before), 'FILE_CHANGED')
        raw = stream.read(limit + 1)
        need(len(raw) == before.st_size and shape(os.fstat(stream.fileno())) == shape(before),
             'FILE_CHANGED')
    need(shape(path.lstat()) == shape(before), 'FILE_CHANGED')
    return raw


def original_modules():
    global ORIGINAL_CODES
    directory = Path(__file__).resolve().parent
    for name, pin in PINS.items():
        need(hashlib.sha256(read(directory / name, directory, 524288)).hexdigest() == pin,
             'ORIGINAL_SOURCE_CHANGED')
    ORIGINAL_CODES = frozenset(json.loads(read(directory / 'intake_preparation_predicates.json', directory))
                               ['original_source_codes'])
    # Standalone sibling imports, never the installed API/Worker application.
    sys.path.insert(0, str(directory))
    import research_deterministic_grant as grant
    import hermes_deterministic_intake as intake
    import research_development_supply_contract as contract
    for module in (grant, intake, contract):
        need(Path(module.__file__).resolve() == directory / (module.__name__ + '.py'),
             'LOADED_SOURCE_CHANGED')
    return grant, intake


def scope_preimage(root, grant):
    path = root / grant.SCOPE_FILE
    # Missing is determined from this exact physical parent. Any access/shape
    # failure propagates; UNKNOWN is never turned into an absent CAS preimage.
    physical(path.parent, root)
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return hashlib.sha256(read(path, root)).hexdigest()


def prepared_controls(root, spec, grant):
    """Pure criteria/subject semantics from fixed original controls():96-142.

    Loaded signer/Registry/Root/activation and protected policy publication are
    execution-time checks in original controls/native_intake, never simulated
    here. These checks reject the original inputs() permissive fixture.
    """
    manifest = grant.obj(root, spec['manifest'])
    scope = manifest.get('deterministic_issuer_delegation')
    need(manifest.get('schema_version') == 'hermes_deterministic_delegation_acceptance_manifest_v1'
         and manifest.get('review_scope') == 'DETERMINISTIC_RESEARCH_DELEGATION_ONLY'
         and manifest.get('frozen_review_criteria_required') is True
         and manifest.get('engineering_value_gate_required') is not True, 'MANIFEST_CONTROL_SCOPE')
    need(type(manifest.get('constructed_by')) is str and 0 < len(manifest['constructed_by']) <= 256
         and type(scope) is dict, 'MANIFEST_CONSTRUCTOR')
    criteria = grant.obj(root, spec['criteria'])
    need(type(criteria) is dict and set(criteria) == {
        'schema_version','criteria_id','frozen_at','active_root_sha256','delivery_scope',
        'owner_source','scope_sha256','required_proofs','forbidden_outcomes'}, 'CRITERIA_FIELDS')
    scope_sha = grant.sha(grant.encoded(scope))
    need(criteria['schema_version'] == 'hermes_deterministic_delegation_criteria_v1'
         and criteria['criteria_id'] == 'deterministic-delegation-20261011-v1'
         and criteria['delivery_scope'] == manifest['review_scope']
         and criteria['owner_source'] == scope['owner_source']
         and type(criteria['active_root_sha256']) is str and grant.SHA.fullmatch(criteria['active_root_sha256'])
         and criteria['scope_sha256'] == scope_sha
         and criteria['required_proofs'] == REQUIRED and criteria['forbidden_outcomes'] == FORBIDDEN,
         'CRITERIA_SEMANTICS')
    frozen = grant.timestamp(criteria['frozen_at'])
    started = grant.timestamp(manifest.get('construction_started_at'))
    now = datetime.now(timezone.utc)
    need(frozen < started <= now and grant.timestamp(scope['not_before']) <= now
         < grant.timestamp(scope['expires_at']), 'CRITERIA_FREEZE_ORDER')
    attestation = grant.obj(root, spec['judge_runtime_attestation'])
    need(type(attestation) is dict and attestation.get('active_root_sha256') == criteria['active_root_sha256']
         and type(attestation.get('judge_runtime_mutated_after_criteria_freeze')) is bool
         and attestation.get('review_scope') == manifest['review_scope']
         and attestation.get('criteria_sha256') == spec['criteria']['sha256']
         and attestation.get('scope_sha256') == scope_sha, 'ATTESTATION_SUBJECT')
    return {'control_source_sha256': CONTROL_SOURCE_SHA, 'scope_sha256': scope_sha,
            'active_root_sha256': criteria['active_root_sha256'],
            'actual_root_authenticated': False, 'native_controls_validated': False}


def prepare(root, spec, grant, intake):
    """Use existing frozen subject/reviews; do not fabricate a review or scope.

    Original inputs() performs scope/catalog/profile/Owner/review-activity checks
    with live=False. Actual native authority and signed Registry consumption stay
    in enroll(). The caller must stage the exact request bytes in 04_reports.
    """
    need(type(spec) is dict and set(spec) == {*REFS, 'scope_before_sha256'}, 'SPEC_FIELDS')
    for name in REFS:
        value = spec[name]
        need(type(value) is dict and set(value) == {'path', 'sha256'}
             and type(value['path']) is str and value['path'].split('/')[0] == '04_reports'
             and type(value['sha256']) is str and grant.SHA.fullmatch(value['sha256']), 'REFERENCE_FIELDS')
        need(hashlib.sha256(read(grant.physical(root, value['path']), root)).hexdigest()
             == value['sha256'], 'REFERENCE_CHANGED')
    before = scope_preimage(root, grant)
    need(spec['scope_before_sha256'] is None or type(spec['scope_before_sha256']) is str
         and grant.SHA.fullmatch(spec['scope_before_sha256']), 'SCOPE_PREIMAGE_TYPE')
    need(before == spec['scope_before_sha256'], 'SCOPE_PREIMAGE_CHANGED')
    request = {'schema_version': SCHEMA, **spec}
    controls = prepared_controls(root, spec, grant)
    # inputs() ordinarily loads its request through obj(); bind only that one
    # request in a call-local facade. All nested original reads/validators remain
    # the original functions. No global module monkeypatch or signer invocation.
    identity = {'path': '04_reports/request-not-yet-published.json',
                'sha256': grant.sha(grant.encoded(request))}
    def obj(root_arg, ref, limit=1048576):
        if root_arg == root and ref == identity:
            return request
        return grant.obj(root_arg, ref, limit)
    facade = SimpleNamespace(**vars(grant)); facade.obj = obj
    namespace = dict(vars(intake)); namespace['g'] = facade
    # review_activity reads genuine supplied activity/evidence, not new PASS.
    namespace['review_activity'] = FunctionType(intake.review_activity.__code__, namespace,
                                               'review_activity')
    validate = FunctionType(intake.inputs.__code__, namespace, 'inputs')
    checked, scope = validate(root, identity)
    need(checked == request, 'REQUEST_CHANGED')
    for name in REFS:
        need(grant.sha(read(grant.physical(root, spec[name]['path']), root))
             == spec[name]['sha256'], 'REFERENCE_CHANGED')
    need(scope_preimage(root, grant) == before, 'SCOPE_PREIMAGE_CHANGED')
    now = datetime.now(timezone.utc)
    need(grant.timestamp(scope['not_before']) <= now < grant.timestamp(scope['expires_at']),
         'WINDOW_CHANGED')
    raw = grant.encoded(request)
    return {'schema': 'deterministic_intake_preparation_v1',
            'status': 'ORIGINAL_INPUTS_VALIDATED_NOT_ENROLLED',
            'request': request, 'request_utf8': raw.decode(), 'request_bytes': len(raw),
            'request_sha256': grant.sha(raw), 'observed_scope_before_sha256': before,
            'observed_utc': now.isoformat(), 'original_source_pins': PINS,
            'prepared_controls': controls,
            'next_entry': 'hermes_deterministic_intake.py --root ROOT --request-path REL --request-sha256 SHA',
            'native_authority_validated': False, 'new_grant': False, 'task_dispatch': False,
            'automatic_retry': False, 'historical_cost_changed': False,
            'execution_eligible': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--spec-path', required=True)
    parser.add_argument('--spec-sha256', required=True)
    args = parser.parse_args(argv)
    stage = 'SOURCE_BINDING'
    try:
        grant, intake = original_modules()
        root = args.root
        need(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir(), 'ROOT_IDENTITY')
        stage = 'SPEC_READ'
        raw = read(grant.physical(root, args.spec_path), root)
        need(grant.sha(raw) == args.spec_sha256, 'SPEC_CHANGED')
        spec = grant.decode(raw)
        stage = 'ORIGINAL_INPUTS'
        with ReadWindow(root) as window:
            result = prepare(root, spec, grant, intake)
        result['stable_read_files'] = len(window.files)
        result['stable_read_bytes'] = window.bytes
    except Exception as error:
        # Fixed codes only. Do not export arbitrary original error text/paths.
        code = str(error) if type(error) is Refused else 'UNMAPPED_ORIGINAL_INPUT_FAILURE'
        if type(error) is ValueError and str(error).startswith('deterministic_grant:'):
            original = str(error)[len('deterministic_grant:'):]
            if original in ORIGINAL_CODES:
                code = original
        result = {'schema': 'deterministic_intake_preparation_v1', 'status': 'HELD_NO_WRITE_NO_RETRY',
                  'stage': stage, 'predicate': code, 'execution_eligible': False,
                  'new_grant': False, 'task_dispatch': False, 'automatic_retry': False,
                  'historical_cost_changed': False, 'raw_error_exported': False}
        print(json.dumps(result, sort_keys=True)); return 2
    print(json.dumps(result, sort_keys=True)); return 0


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    raise SystemExit(main())
