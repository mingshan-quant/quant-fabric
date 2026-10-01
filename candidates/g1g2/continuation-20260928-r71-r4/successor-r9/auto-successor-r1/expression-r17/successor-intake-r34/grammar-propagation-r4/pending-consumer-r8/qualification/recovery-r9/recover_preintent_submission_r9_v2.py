"""Main-only repair of Q55's missing protected parent, never a paid retry."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import types

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
EXPECTED = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
    'g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/'
    'successor-intake-r34/grammar-propagation-r4/pending-consumer-r8/qualification/recovery-r9')
Q_PIN = '55b10819bf3ab3a8b232603d916f1cffd023358051f092eb4b6ad3897c05d2d5'
RESOURCE_PIN = '5ec2b1162979e6f78c154b9769ecbacabdbe529d23a17a23798578131f32470b'
FAILURE_PIN = '62ae39c7269c8106dd14e87363f2e7d0d81dbc5013b7f85c28c2ef38ade1a316'


def require(ok, reason):
    if not ok:
        raise ValueError('preintent_r9:' + reason)


def load_q():
    require(sys.platform == 'linux' and HERE == EXPECTED and HERE.resolve() == HERE,
        'Main_exact_Hub_namespace')
    source = HERE.parent/'scoped_review_r8.py'
    require(source.resolve() == source and source.is_file() and source.stat().st_size <= 2097152,
        'physical_Q')
    body = source.read_bytes()
    require(hashlib.sha256(body).hexdigest() == Q_PIN, 'immutable_Q55')
    value = types.ModuleType('_original_preintent_Q55')
    value.__file__ = str(source)
    exec(compile(body, str(source), 'exec', dont_inherit=True), value.__dict__)
    return value


def physical_directory(path, mode=None):
    require(path.resolve() == path and path.is_dir(), 'physical_directory')
    if mode is not None:
        require(path.stat().st_mode & 0o777 == mode, 'protected_directory_mode')


def absent(path):
    return not os.path.lexists(path)


def check_state(Q, phase, mode, manifest_sha, state):
    guard, relay, runner, resource, target, request_ref = state
    require(phase in Q.PHASES and mode in ('resume-preintent','initial-fresh'), 'phase_mode')
    require(type(manifest_sha) is str and len(manifest_sha) == 64
        and all(c in '0123456789abcdef' for c in manifest_sha)
        and target['sha256'] == manifest_sha, 'Main_exact_manifest_pin')
    require(guard.reference(Q.ROOT, Q.RESOURCE)['sha256'] == RESOURCE_PIN, 'immutable_resource')
    require(Q.RESOURCE.parent == Q.CONTROL
        and Q.RESOURCE.stat().st_mode & 0o777 == 0o600, 'protected_resource_custody')
    physical_directory(Q.CONTROL, 0o700)
    run_id, target_path = Q.PHASES[phase]
    intent = Q.intent(phase)
    parent = Q.CONTROL/run_id/'native-attempts/acceptor'
    require(intent == parent/'launch-intent.json' and parent.resolve() == parent,
        'exact_protected_purpose')
    require(absent(intent), 'intent_exists_never_resubmit')
    # Only missing or empty exact-purpose directories may precede this repair.
    for directory, allowed in ((Q.CONTROL/run_id, {'native-attempts'}),
                               (Q.CONTROL/run_id/'native-attempts', {'acceptor'}),
                               (parent, set())):
        if not absent(directory):
            physical_directory(directory, 0o700)
            require({p.name for p in directory.iterdir()} <= allowed, 'foreign_control_custody')
    folder = Q.HERE/'native'/phase
    require(folder.resolve() == folder, 'physical_native_namespace')
    template = guard.NATIVE_TEMPLATE
    template_raw = guard.checked(Q.ROOT, template)
    args_template = guard.decode(template_raw)['args'].copy()
    for flag, wanted in (('--max-turns','24'),('--run-budget','300'),('--timeout','330')):
        require(args_template.count(flag) == 1, 'original_bounded_template_flag')
        args_template[args_template.index(flag)+1] = wanted
    request_raw = guard.checked(Q.ROOT, request_ref)
    request = request_raw.decode('utf-8')
    authorization = 'manifest-sha256:'+target['sha256']
    args, unit = runner.inline_arguments(Q.ROOT, folder, args_template, request, authorization, run_id, 24)
    invocation = dict(args=args, template=template, request_sha256=relay.sha(request_raw),
        automatic_from_settlement=False)
    if mode == 'resume-preintent':
        physical_directory(folder)
        require({p.name for p in folder.iterdir()} == {'request.txt','invocation.json'},
            'exact_two_files_no_submission_or_capture')
        require(guard.raw(folder/'request.txt') == request_raw
            and guard.raw(folder/'invocation.json') == guard.encoded(invocation),
            'original_partial_bytes_match_reconstructed_invocation')
    else:
        require(absent(folder), 'fresh_native_namespace_required')
    failure = Q.HERE/'preintent-launch-failure.raw.txt'
    failure_ref = None
    require(mode != 'resume-preintent' or not absent(failure), 'original_failure_required_for_resume')
    if not absent(failure):
        failure_ref = guard.reference(Q.ROOT, failure)
        require(failure_ref['sha256'] == FAILURE_PIN, 'preserved_failure_custody')
        guard.checked(Q.ROOT, failure_ref)
    return dict(resource=resource, target=target, request_ref=request_ref, request=request_raw,
        template=template_raw, invocation=invocation, args=args, unit=unit,
        folder=folder, parent=parent, intent=intent, failure=failure_ref)


def make_parent(Q, prepared):
    parent = prepared['parent']
    for directory in (parent.parents[1], parent.parent, parent):
        require(directory.is_relative_to(Q.CONTROL) and directory.resolve() == directory,
            'protected_mkdir_namespace')
        if absent(directory):
            directory.mkdir(mode=0o700)
            fd = os.open(directory.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        physical_directory(directory, 0o700)


def recover(Q, phase, mode, manifest_sha):
    state = Q.validate(phase)
    prepared = check_state(Q, phase, mode, manifest_sha, state)
    guard, relay, runner = state[:3]
    with relay.locked(Q.STATE/'.native-call-reservations.lock'):
        locked = check_state(Q, phase, mode, manifest_sha, Q.validate(phase))
        require(locked == prepared, 'locked_snapshot_changed')
        guard.quiet({'purposes': {'acceptor': {'wrapper_unit':
            'qf-pending-consumer-review-r8.service'}}}, 'acceptor')
        last = check_state(Q, phase, mode, manifest_sha, Q.validate(phase))
        require(last == prepared, 'quiescent_snapshot_changed')
        make_parent(Q, prepared)
        if mode == 'resume-preintent':
            # The two original native files are read only. These protected files are NEW.
            guard.freeze(prepared['parent']/'invocation.json', prepared['invocation'])
            require(absent(prepared['intent']), 'intent_exists_never_resubmit')
            guard.freeze(prepared['intent'], dict(at=relay.now(), unit=prepared['unit'],
                authorization_ref='manifest-sha256:'+prepared['target']['sha256'],
                status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                resource_revision=guard.reference(Q.ROOT, Q.RESOURCE)))
            # Once intent exists, any exception/timeout is unknown-effects custody, not resumable.
            try:
                submitted = Q.subprocess.run(prepared['args'], capture_output=True, text=True, timeout=20)
            except BaseException as error:
                def text(value):
                    return value.decode('utf-8', errors='replace') if isinstance(value, bytes) else (value or '')
                guard.freeze(prepared['folder']/'submission.json', dict(exit_code=None,
                    stdout=text(getattr(error,'stdout',None))[-4000:],
                    stderr=text(getattr(error,'stderr',None))[-4000:],
                    submission_exception=type(error).__name__,
                    timeout=isinstance(error, subprocess.TimeoutExpired), automatic_retry=False))
                raise
            guard.freeze(prepared['folder']/'submission.json', dict(exit_code=submitted.returncode,
                stdout=submitted.stdout[-4000:], stderr=submitted.stderr[-4000:]))
            require(submitted.returncode == 0, 'original_submission_failure_preserved')
    # Fresh mode only creates an empty parent, then returns to the ORIGINAL locked driver.
    # Partial mode must NEVER invoke Q.run(False), which would repeat folder creation.
    Q.run(phase, observe=(mode == 'resume-preintent'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=('qualification','runtime'), required=True)
    parser.add_argument('--mode', choices=('resume-preintent','initial-fresh'), required=True)
    parser.add_argument('--manifest-sha256', required=True)
    args = parser.parse_args()
    recover(load_q(), args.phase, args.mode, args.manifest_sha256)
