"""Read-only operating projection. No registry writes, refresh calls or model calls."""
from __future__ import annotations

import hashlib
import ast
import json
import os
import sqlite3
import stat
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BJT = ZoneInfo("Asia/Shanghai")
SCHEMA = "operating_snapshot_v3"
UNKNOWN = "UNKNOWN"
PAIRED_SAMPLE = 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'


def read_paired_receipts(root, observed):
    """Reuse the Hub's authenticated, recomputing consumer, never producer summaries.

    This does not call observer_candidate, authorize a task, or read arbitrary
    performance payloads. Expired/disabled registered programs remain reportable.
    """
    root = Path(root).resolve()
    path = root / '09_configs/research_programs_v1.json'
    source = {'path': str(path), 'status': UNKNOWN, 'source_observed_at': iso(observed),
        'scope': 'HASH_BOUND_REGISTERED_MISSION_PAIRED_DEVELOPMENT_RECEIPTS',
        'coverage': 'CURRENT_REGISTRY_NOT_ALL_HISTORICAL_PROGRAMS', 'programs': []}
    started = time.monotonic()
    events = {}
    try:
        with path.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('PAIRED_REGISTRY_SIZE')
        registry = json.loads(raw)
        refs = registry.get('programs')
        if registry.get('schema_version') != 'governed_research_program_registry_v1' or not isinstance(refs, list) or len(refs) > 64:
            raise ValueError('PAIRED_REGISTRY_SCHEMA_OR_LIMIT')
        source.update(sha256=hashlib.sha256(raw).hexdigest(), registry_entries=len(refs))
        seen = {}
        for ref in refs:
            p = (root / ref['path']).resolve(strict=True)
            p.relative_to(root / '11_packages/research_programs')
            with p.open('rb') as stream:
                raw = stream.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != ref['sha256']:
                raise ValueError('PAIRED_PROGRAM_HASH_OR_LIMIT')
            program = json.loads(raw)
            if program.get('execution_task_type') != 'research_paired_calibration':
                continue
            if program.get('parent_mission', program.get('owner_contract')) != MISSION:
                continue
            if program.get('sample_class') != PAIRED_SAMPLE or any(program.get(k) is not True for k in
                    ('research_only', 'no_real_funds', 'no_automatic_promotion')):
                raise ValueError('PAIRED_NOT_DEVELOPMENT')
            pid = program['program_id']
            if pid in seen:
                if seen[pid] != ref['sha256']:
                    raise ValueError('PAIRED_CONFLICTING_PROGRAM_REVISION')
                continue
            seen[pid] = ref['sha256']
            if len(seen) > 4 or time.monotonic() - started > 40:
                raise ValueError('PAIRED_READER_BUDGET')
            from research_program_controller import program_runtime
            selection, receipts = program_runtime(program, root, deadline_monotonic=started + 40)
            source['programs'].append({'program_id': pid, 'path': str(p), 'sha256': ref['sha256'],
                                      'status': selection['status']})
            for trial_id, receipt in receipts.items():
                outcome = receipt['development_interpretation']
                # These fields are returned only after Hub attestation/claim checks
                # and core.verify_report. Reading mutable research_program_state is insufficient.
                identity = {k: receipt[k] for k in ('task_id', 'claim_id', 'research_program_id', 'trial_id')}
                if identity['research_program_id'] != pid or identity['trial_id'] != trial_id or not all(identity.values()):
                    raise ValueError('PAIRED_RECEIPT_IDENTITY')
                received, committed = iso(receipt['received_at']), iso(receipt['committed_at'])
                if stamp(committed) < stamp(received) or stamp(received) > stamp(observed):
                    raise ValueError('PAIRED_RECEIPT_CLOCK')
                seq = receipt['kernel_commit_seq']
                if type(seq) is not int or seq <= 0:
                    raise ValueError('PAIRED_RECEIPT_SEQUENCE')
                event = {'event_id': 'paired:' + digest(identity), 'identity': identity,
                    'kind': 'paired_development_receipt', 'event_time': received, 'received_at': received,
                    'committed_at': committed, 'commit_seq': seq, 'payload_sha256': receipt['sha256'],
                    'event_time_semantics': 'AUTHENTICATED_RESULT_RECEIPT_NOT_EXECUTION_END',
                    'economic_level': 'DEVELOPMENT_ONLY', 'status': outcome['status'],
                    'independent_mechanism_increment': False, 'formal_acceptance': False,
                    'receipt_identity': {k: receipt.get(k, UNKNOWN) for k in ('receipt_task_id', 'receipt_claim_id')},
                    'evidence_ref': {k: receipt.get(k) for k in ('path', 'sha256', 'evidence_id')},
                    'program_sha256': ref['sha256']}
                if outcome['status'] == 'COMPLETED':
                    if outcome.get('recomputed') is not True or outcome.get('classification') != PAIRED_SAMPLE:
                        raise ValueError('PAIRED_NOT_RECOMPUTED')
                    envelope = outcome['report']
                    result = envelope['result']
                    if envelope['result_sha256'] != outcome['result_sha256'] or result.get('classification') != PAIRED_SAMPLE or any(
                            result.get(k) is not False for k in ('formal_acceptance', 'independent_mechanism_increment', 'native_freqtrade_export', 'live_execution')):
                        raise ValueError('PAIRED_RESULT_BOUNDARY')
                    event['paired_cashflow'] = {'result_sha256': outcome['result_sha256'],
                        'recomputed': True, 'arms': result['quality']['arms'],
                        'event_count': result['quality']['events'],
                        'legs_per_arm': result['quality']['legs_per_arm'],
                        'unit': 'USDT', 'trade_fill_status': 'THEORETICAL_NOT_BROKER_FILLS',
                        'cases': {k: {field: result['cases'][k][field] for field in
                            ('arm_totals', 'second_minus_first_net', 'reconciled_exactly')} for k in ('base', 'stress')}}
                elif outcome.get('economic_evidence') is not False:
                    raise ValueError('PAIRED_FAILURE_NOT_ECONOMIC_REJECT')
                previous = events.get(event['event_id'])
                if previous and previous.get('paired_cashflow') != event.get('paired_cashflow'):
                    raise ValueError('PAIRED_CONFLICTING_RECEIPTS')
                if previous is None or seq < previous['commit_seq']:
                    events[event['event_id']] = event
        source.update(status='READ', selected_programs=len(seen), outcome_count=len(events))
        return sorted(events.values(), key=lambda e: e['commit_seq']), source
    except Exception as exc:
        # Missing/old consumer, bad custody, or computation failure is observable
        # UNKNOWN, never zero valid results and never a reason to suppress the daily.
        source.update(status=UNKNOWN, reason='PAIRED_CONSUMER_UNAVAILABLE_OR_VERIFICATION_FAILED',
                      error_class=type(exc).__name__)
        return [], source
    finally:
        source['runtime_ms'] = round((time.monotonic() - started) * 1000, 3)


def stamp(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        parsed = datetime.fromtimestamp(value, timezone.utc)
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return parsed.astimezone(timezone.utc)


def iso(value):
    return stamp(value).isoformat()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def digest(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def window_for(now):
    local = stamp(now).astimezone(BJT)
    end = local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local < end:
        end -= timedelta(days=1)
    return {"timezone": "Asia/Shanghai", "start": iso(end-timedelta(days=1)),
            "end": iso(end), "interval": "[start,end)"}


def report_id(end):
    dt = stamp(end).astimezone(BJT)
    if (dt.hour, dt.minute, dt.second, dt.microsecond) != (6, 0, 0, 0):
        raise ValueError("WINDOW_END_MUST_BE_0600_BJT")
    return "qf-daily-" + dt.strftime("%Y%m%d") + "-bj0600"


def _get(data, path, default=None):
    for key in path.split("."):
        if not isinstance(data, dict) or key not in data:
            return default
        data = data[key]
    return data


def _read_projection(root, relative, observed):
    path = root / relative
    source = {"path": str(path), "source_observed_at": iso(observed), "status": UNKNOWN}
    try:
        with path.open("rb") as stream:
            # Check the opened inode, not a possibly replaced path. Retain the
            # bounded read below for files that grow after this check.
            if os.fstat(stream.fileno()).st_size > 4*1024*1024:
                raise ValueError("SIZE_LIMIT")
            raw = stream.read(4*1024*1024+1)
        if len(raw) > 4*1024*1024:
            raise ValueError("SIZE_LIMIT")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("NOT_OBJECT")
        source.update(status="READ", sha256=hashlib.sha256(raw).hexdigest(),
                      source_generated_at=data.get("generated_at", data.get("timestamp", UNKNOWN)))
        return data, source
    except (OSError, ValueError):
        source["reason"] = "MISSING_INVALID_OR_OVERSIZE"
        return {}, source


SUPPLY_STATUSES = {'IDEA_REQUEST_READY', 'IN_FLIGHT', 'WAIT_RESULT_CUSTODY',
    'PROGRAM_PUBLISHED', 'PROPOSAL_REJECTED', 'HONEST_ABSTAIN', 'WAIT_CURRENT_PROGRAM',
    'WAIT_BOUNDED_ALLOCATION_REVIEW', 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE',
    'WAIT_SAME_CONTRACT_REPAIR'}


# Identity of the reviewed loader, not a RUN version allowlist. Profile, scope,
# entry bytes and the reachable AST hook are independently checked below.
_STANDING_BOOTSTRAP_SHA256 = 'ddcc171f35c53513182e6dd0693204af29cafefbb32ec0b5ff6d2bd73c0fad17'


def _standing_pin(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _standing_path(value, parent):
    if not isinstance(value, str):
        raise ValueError('STANDING_PATH_TYPE')
    path = Path(value)
    if (not path.is_absolute() or str(path) != value or '..' in path.parts
            or not path.is_relative_to(parent)):
        raise ValueError('STANDING_PATH_SCOPE')
    return path


def _standing_read(path, limit, pin=None):
    """Read one physical regular file, bounded before and during the read."""
    if path.resolve(strict=True) != path:
        raise ValueError('STANDING_PATH_PHYSICAL')
    before = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
        raise ValueError('STANDING_FILE_LIMIT_OR_TYPE')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(fd)
        if identity(before) != identity(opened):
            raise ValueError('STANDING_FILE_CHANGED')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        if identity(opened) != identity(os.fstat(fd)):
            raise ValueError('STANDING_FILE_CHANGED')
    finally:
        os.close(fd)
    if identity(before) != identity(path.lstat()) or len(raw) != before.st_size:
        raise ValueError('STANDING_FILE_CHANGED')
    if len(raw) > limit or (pin is not None and
            (not _standing_pin(pin) or hashlib.sha256(raw).hexdigest() != pin)):
        raise ValueError('STANDING_FILE_HASH_OR_LIMIT')
    return raw


def _standing_json(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('STANDING_DUPLICATE_JSON_KEY')
            value[key] = item
        return value
    value = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError('STANDING_JSON_OBJECT')
    return value


def _standing_statements(body):
    """Possible statement paths only; never enter dormant nested definitions."""
    for node in body:
        yield node
        if isinstance(node, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            break
        if isinstance(node, ast.If):
            if isinstance(node.test, ast.Constant):
                selected = list(_standing_statements(node.body if node.test.value else node.orelse))
                yield from selected
                if selected and isinstance(selected[-1], (ast.Return, ast.Raise)):
                    break
            else:
                yield from _standing_statements(node.body)
                yield from _standing_statements(node.orelse)
        elif isinstance(node, ast.Try):
            yield from _standing_statements(node.body)
            for handler in node.handlers:
                yield from _standing_statements(handler.body)
            yield from _standing_statements(node.orelse)
            yield from _standing_statements(node.finalbody)
        elif isinstance(node, ast.With):
            yield from _standing_statements(node.body)


def _standing_eager_call(value, name):
    if not isinstance(value, ast.Call):
        return False
    return ((isinstance(value.func, ast.Name) and value.func.id == name
             and (name != 'main' or (not value.args and not value.keywords)))
            or any(_standing_eager_call(arg, name) for arg in value.args)
            or any(_standing_eager_call(arg.value, name) for arg in value.keywords))


def _standing_hook(raw, kind):
    tree = ast.parse(raw)
    mains = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
             and n.name == 'main']
    if len(mains) != 1 or not isinstance(mains[0], ast.FunctionDef) or mains[0].decorator_list:
        raise ValueError('SUPPLY_MAIN_NOT_UNIQUE')
    main = mains[0]
    # Generic main uses a compiler wrapper outside this checker's supported form.
    if getattr(main, 'type_params', ()):
        raise ValueError('SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED')
    if (len(main.args.posonlyargs) + len(main.args.args) > len(main.args.defaults)
            or any(default is None for default in main.args.kw_defaults)):
        raise ValueError('SUPPLY_MAIN_REQUIRES_ARGUMENTS')
    # Compile only: CO_GENERATOR (0x20) includes unreachable yields, but not
    # yields in nested generators. Neither this code object nor main is run.
    compiled = compile(ast.Module(body=[main], type_ignores=[]),
                       '<standing-main>', 'exec', dont_inherit=True)
    if any(isinstance(code, type(compiled)) and code.co_name == 'main'
           and code.co_flags & 0x20 for code in compiled.co_consts):
        raise ValueError('SUPPLY_MAIN_IS_GENERATOR')
    guard = ast.dump(ast.parse("if __name__ == '__main__':\n    pass").body[0].test)
    guards = [n for n in tree.body if isinstance(n, ast.If) and ast.dump(n.test) == guard]
    if len(guards) != 1 or not any(
            isinstance(n, (ast.Expr, ast.Assign, ast.Raise))
            and _standing_eager_call(n.exc if isinstance(n, ast.Raise) else n.value, 'main')
            for n in _standing_statements(guards[0].body)):
        raise ValueError('SUPPLY_MAIN_NOT_CALLED')
    if any((isinstance(n, ast.Name) and n.id == 'main' and isinstance(n.ctx, (ast.Store, ast.Del)))
           or (isinstance(n, ast.alias) and (n.asname or n.name) == 'main')
           for n in ast.walk(tree)):
        raise ValueError('SUPPLY_MAIN_REBOUND')
    statements = list(_standing_statements(main.body))
    if kind != 'direct':
        path_imports = [a for n in tree.body if isinstance(n, ast.ImportFrom)
                        and n.module == 'pathlib' and not n.level
                        for a in n.names if a.name == 'Path' and a.asname in (None, 'Path')]
        if len(path_imports) != 1 or any(
                (isinstance(n, ast.Name) and n.id == 'Path' and isinstance(n.ctx, (ast.Store, ast.Del)))
                or (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == 'Path')
                or (isinstance(n, ast.arg) and n.arg == 'Path')
                or (isinstance(n, ast.alias) and (n.asname or n.name) == 'Path'
                    and n is not path_imports[0])
                for n in ast.walk(tree)):
            raise ValueError('SUPPLY_ROOT_BINDING')
    module, symbol = ('research_development_supply', 'observer_candidate') if kind == 'direct' else (
        'research_deterministic_grant', 'observe')
    for node in statements:
        if not isinstance(node, ast.ImportFrom) or node.module != module or node.level:
            continue
        names = {a.name: a.asname or a.name for a in node.names}
        if symbol not in names:
            continue
        aliases = {names[symbol]}
        if kind != 'direct':
            if 'is_current' not in names:
                continue
            aliases.add(names['is_current'])
        # A textual import followed by a shadowed call is not a supply hook.
        if any((isinstance(n, ast.Name) and n.id in aliases and isinstance(n.ctx, (ast.Store, ast.Del)))
               or (isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.arg)) and
                   getattr(n, 'name', getattr(n, 'arg', None)) in aliases)
               or (isinstance(n, ast.alias) and (n.asname or n.name) in aliases
                   and n not in node.names) for n in ast.walk(main)):
            continue
        if kind == 'direct':
            for parent in ast.walk(main):
                body = getattr(parent, 'body', None)
                if not isinstance(body, list) or node not in body:
                    continue
                for following in _standing_statements(body[body.index(node) + 1:]):
                    if (isinstance(following, (ast.Assign, ast.Expr, ast.Return))
                            and isinstance(following.value, ast.Call)
                            and isinstance(following.value.func, ast.Name)
                            and following.value.func.id == names[symbol]):
                        return module + '.' + symbol
        else:
            expected = ast.dump(ast.parse(names[symbol] + "(Path('/opt/quant-fabric'))").body[0].value)
            test = ast.dump(ast.parse(names['is_current'] + "(Path('/opt/quant-fabric'))").body[0].value)
            # Bind the import to the immediately following guarded call in its
            # own lexical statement list, not an unrelated branch or function.
            for parent in ast.walk(main):
                body = getattr(parent, 'body', None)
                if not isinstance(body, list) or node not in body:
                    continue
                pos = body.index(node) + 1
                if pos < len(body) and isinstance(body[pos], ast.If) and ast.dump(body[pos].test) == test:
                    if any(isinstance(n, ast.Expr) and ast.dump(n.value) == expected
                           for n in _standing_statements(body[pos].body)):
                        return module + '.' + symbol
    raise ValueError('SUPPLY_HOOK_NOT_DEPLOYED')


def _standing_bootstrap(root, tokens):
    flags = ('--root', '--profile', '--profile-sha256', '--owner-scope',
             '--owner-scope-sha256', '--entry', '--entry-sha256')
    if len(tokens) != 15 or tuple(tokens[1::2]) != flags:
        raise ValueError('BOOTSTRAP_ARGUMENTS')
    args = dict(zip(flags, tokens[2::2]))
    if args['--root'] != str(root) or not all(_standing_pin(args[k]) for k in
            ('--profile-sha256', '--owner-scope-sha256', '--entry-sha256')):
        raise ValueError('BOOTSTRAP_ROOT_OR_PIN')
    package = root / '11_packages/research_supply'
    bootstrap = _standing_path(tokens[0], package)
    parts = bootstrap.relative_to(package).parts
    if (len(parts) != 3 or not parts[0].startswith('run-source-')
            or not _standing_pin(parts[0][11:])
            or parts[1:] != ('runtime', 'research_run_bootstrap.py')):
        raise ValueError('BOOTSTRAP_PATH')
    profile_path = _standing_path(args['--profile'], bootstrap.parent.parent)
    if profile_path != bootstrap.parent.parent / 'profile.json':
        raise ValueError('PROFILE_PATH')
    entry_pin = args['--entry-sha256']
    report_root = root / '04_reports' / MISSION / 'g1g2-ascent-20260926'
    directory = report_root / ('RUN-observer-cli-' + entry_pin)
    entry = _standing_path(args['--entry'], directory)
    owners_path = _standing_path(args['--owner-scope'], directory)
    if entry != directory / 'observer_candidate_bridge.py' or owners_path != directory / 'consumer_owner_scope.json':
        raise ValueError('OWNER_ENTRY_PATH')
    loader = _standing_read(bootstrap, 16384, _STANDING_BOOTSTRAP_SHA256)
    profile_raw = _standing_read(profile_path, 131072, args['--profile-sha256'])
    profile = _standing_json(profile_raw)
    if (profile.get('schema_version') != 'deterministic_RUN_role_source_profile_v1'
            or profile.get('mission') != MISSION
            or profile.get('source_directory') != str(bootstrap.parent.relative_to(root))):
        raise ValueError('PROFILE_SCOPE')
    control = profile['profiles']['control']
    if (control['research_run_bootstrap.py'] != hashlib.sha256(loader).hexdigest()
            or profile['profiles']['result']['observer_candidate_bridge.py'] != entry_pin
            or not all(_standing_pin(control[k]) for k in (
                'research_run_profile.py', 'research_deterministic_grant.py', 'research_development_supply.py'))):
        raise ValueError('PROFILE_CONSUMER_BINDING')
    owners_raw = _standing_read(owners_path, 131072, args['--owner-scope-sha256'])
    owners = _standing_json(owners_raw)
    if (set(owners) != {'schema_version', 'entrypoints', 'import_modules'}
            or owners['schema_version'] != 'research_consumer_owner_scope_v1'
            or not isinstance(owners['entrypoints'], dict) or not 0 < len(owners['entrypoints']) <= 64
            or not isinstance(owners['import_modules'], dict) or len(owners['import_modules']) > 64
            or owners['entrypoints'].get(str(entry)) != entry_pin):
        raise ValueError('OWNER_SCOPE_BINDING')
    # Validate scope metadata, not the unrelated owners' files or whole RUN tree.
    for path, pin in owners['entrypoints'].items():
        _standing_path(path, root)
        if not _standing_pin(pin):
            raise ValueError('OWNER_SCOPE_PIN')
    for name, ref in owners['import_modules'].items():
        if not name.isidentifier() or not isinstance(ref, dict) or set(ref) != {'path', 'sha256'}:
            raise ValueError('OWNER_IMPORT_SCOPE')
        _standing_path(ref['path'], root)
        if not _standing_pin(ref['sha256']):
            raise ValueError('OWNER_IMPORT_PIN')
    hook = _standing_read(entry, 524288, entry_pin)
    hook_name = _standing_hook(hook, 'bootstrap')
    return hook, {'entry_mode': 'HASH_BOUND_BOOTSTRAP', 'entry_path': str(entry),
        'bootstrap_sha256': hashlib.sha256(loader).hexdigest(),
        'profile_sha256': hashlib.sha256(profile_raw).hexdigest(),
        'owner_scope_sha256': hashlib.sha256(owners_raw).hexdigest(), 'supply_hook': hook_name}


def _standing_supply_recheck(root):
    """Static schedule/identity evidence only; no task, freshness or grant proof."""
    proof = {'status': UNKNOWN, 'owner': 'observer_candidate_bridge',
             'execution_receipt': False, 'reason': 'STANDING_RECHECK_NOT_PROVEN',
             'schedule': None, 'cron_sha256': None, 'hook_sha256': None}
    try:
        root = Path(root)
        if root != Path('/opt/quant-fabric') or root.resolve(strict=True) != root:
            return proof
        raw = _standing_read(Path('/etc/cron.d/quant-fabric-research-observer'), 8192)
        lines = [line for line in raw.decode().splitlines()
                 if line.strip() and not line.lstrip().startswith('#')]
        if len(lines) != 1:
            raise ValueError('CRON_BINDING_CHANGED')
        # Deliberately accept only the observed shell grammar. No interpolation,
        # environment assignments, alternate commands, extra flags or stdin.
        row = lines[0].split()
        prefix = ['4-59/10', '*', '*', '*', '*', 'root', 'flock', '-n',
                  '/run/lock/quant-fabric-research-observer.lock', 'nice', '-n', '15',
                  str(root/'06_services/cloud-hub-api/venv/bin/python')]
        suffix = ['>>', str(root/'05_logs/cron/research_observer.log'), '2>&1']
        if row[:len(prefix)] != prefix or row[-3:] != suffix:
            raise ValueError('CRON_COMMAND_CHANGED')
        tokens = row[len(prefix):-3]
        no_bytecode = tokens[:1] == ['-B']
        if no_bytecode:
            tokens = tokens[1:]
        if tokens == [str(root/'10_scripts/observer_candidate_bridge.py')]:
            hook = _standing_read(root/'10_scripts/observer_candidate_bridge.py', 524288)
            binding = {'entry_mode': 'DIRECT', 'entry_path': tokens[0],
                       'supply_hook': _standing_hook(hook, 'direct')}
        else:
            if not no_bytecode:
                raise ValueError('BOOTSTRAP_PYTHON_FLAGS')
            hook, binding = _standing_bootstrap(root, tokens)
        service = subprocess.run(['systemctl', 'is-active', 'crond'], capture_output=True,
                                 text=True, timeout=1)
        if service.returncode or service.stdout.strip() != 'active':
            raise ValueError('CRON_DAEMON_NOT_ACTIVE')
        proof.update(status='CONFIGURED_DAEMON_ACTIVE', reason='EXISTING_CRON_WITH_SUPPLY_HOOK',
                     schedule='4-59/10 * * * *', cron_sha256=hashlib.sha256(raw).hexdigest(),
                     hook_sha256=hashlib.sha256(hook).hexdigest(), **binding)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
            SyntaxError, subprocess.SubprocessError) as exc:
        proof['reason'] = str(exc)[:160]
    return proof


def read_research_supply(root, observed):
    """Small shared daily/knowledge projection; never calls the supply producer."""
    root = Path(root).resolve()
    path = root/'14_ledgers/research_development_supply_state.json'
    source = {'path': str(path), 'status': UNKNOWN, 'source_observed_at': iso(observed),
              'source_generated_at': None, 'sha256': None, 'reason': 'SUPPLY_SOURCE_UNAVAILABLE'}
    view = {'schema': 'report_research_supply_v1', 'status': UNKNOWN, 'declared_status': None,
            'generated_at': None, 'policy_id': None, 'policy_sha256': None,
            'task_id': None, 'task_owner': None, 'next_consumer': None,
            'decision_reference': None, 'reopen_if': [], 'reason': source['reason'],
            'freshness': UNKNOWN, 'economic_acceptance': False, 'pause': None, 'blocker': None,
            'consumer_execution_proven': False, 'standing_recheck': {'status': UNKNOWN,
                'owner': 'observer_candidate_bridge', 'execution_receipt': False,
                'reason': 'SUPPLY_SOURCE_UNAVAILABLE', 'schedule': None,
                'cron_sha256': None, 'hook_sha256': None}}
    try:
        with path.open('rb') as stream:
            if os.fstat(stream.fileno()).st_size > 65536:
                raise ValueError('SUPPLY_SOURCE_SIZE')
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError('SUPPLY_SOURCE_SIZE')
        data = json.loads(raw)
        if (not isinstance(data, dict) or data.get('schema_version', data.get('schema')) != 'research_development_supply_v1'
                or data.get('economic_acceptance') is not False or data.get('status') not in SUPPLY_STATUSES
                or data.get('task_owner') != 'observer_candidate_bridge'):
            raise ValueError('SUPPLY_SOURCE_CONTRACT')
        registry_path = root/'09_configs/research_programs_v1.json'
        with registry_path.open('rb') as stream:
            registry_raw = stream.read(1024*1024+1)
        if len(registry_raw) > 1024*1024:
            raise ValueError('SUPPLY_REGISTRY_SIZE')
        ref = json.loads(registry_raw)['development_supply']
        policy_path = (root/ref['path']).resolve(strict=True)
        policy_path.relative_to(root/'11_packages/research_supply')
        with policy_path.open('rb') as stream:
            policy_raw = stream.read(65537)
        if len(policy_raw) > 65536 or hashlib.sha256(policy_raw).hexdigest() != ref['sha256']:
            raise ValueError('SUPPLY_POLICY_HASH')
        policy = json.loads(policy_raw)
        if (policy.get('policy_id') != data.get('policy_id') or _program_digest(policy) != data.get('policy_sha256')
                or policy.get('schema_version') != 'research_development_supply_v1'
                or any(policy.get(key) is not True for key in ('research_only', 'no_real_funds', 'no_automatic_promotion'))):
            raise ValueError('SUPPLY_POLICY_BINDING')
        generated = stamp(data['generated_at'])
        age = (stamp(observed)-generated).total_seconds()
        if age < 0:
            raise ValueError('SUPPLY_SOURCE_FUTURE')
        for key in ('policy_id', 'policy_sha256', 'task_id', 'task_owner', 'next_consumer', 'decision_reference'):
            value = data.get(key)
            if value is not None and (not isinstance(value, str) or len(value) > 500):
                raise ValueError('SUPPLY_FIELD_LIMIT')
            view[key] = value
        conditions = data.get('reopen_if', [])
        if not isinstance(conditions, list) or len(conditions) > 8 or any(not isinstance(v, str) or len(v)>500 for v in conditions):
            raise ValueError('SUPPLY_REOPEN_SHAPE')
        reason = data.get('reason')
        if reason is not None and (not isinstance(reason, str) or len(reason)>500):
            raise ValueError('SUPPLY_REASON_SHAPE')
        current = age <= 1800 and ref.get('enabled') is True and policy.get('enabled') is True
        view.update(status=data['status'] if current else UNKNOWN, declared_status=data['status'],
                    generated_at=iso(generated), freshness='FRESH' if current else 'STALE_OR_DISABLED',
                    reopen_if=conditions, reason=reason or ('SOURCE_POLICY_BOUND' if current else 'SUPPLY_STALE_OR_DISABLED'),
                    standing_recheck=_standing_supply_recheck(root))
        view['pause'] = None
        if ref.get('enabled') is not True:
            try:
                pause_path = policy_path.parent / 'pause_record.json'
                pause_raw = pause_path.read_bytes() if pause_path.is_file() else b''
                if 0 < len(pause_raw) <= 8192:
                    pause = json.loads(pause_raw)
                    if (isinstance(pause, dict) and pause.get('schema_version') == 'supply_pause_record_v1'
                            and pause.get('policy_id') == data.get('policy_id')
                            and isinstance(pause.get('reason'), str) and len(pause['reason']) <= 500):
                        view['pause'] = {
                            'reason': pause['reason'], 'paused_at': str(pause.get('paused_at'))[:40],
                            'resume_condition': [str(x)[:300] for x in (pause.get('resume_condition') or []) if isinstance(x, str)][:6],
                            'advances': [{'task': str(a.get('task'))[:120], 'mode': str(a.get('mode'))[:40]}
                                         for a in (pause.get('advances') or []) if isinstance(a, dict)][:16],
                            'counts_dedupe': str((pause.get('counts_dedupe') if isinstance(pause.get('counts_dedupe'), dict) else {}).get('rounds_tasks_claims'))[:80]}
                        view['status'] = 'PAUSED_BY_GOVERNANCE'
                        view['reason'] = 'SUPPLY_PAUSED_BY_GOVERNANCE'
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                view['pause'] = None
        view['blocker'] = None
        if isinstance(view.get('status'), str) and view['status'].startswith('WAIT_'):
            try:
                blocker_path = policy_path.parent / 'blocker_record.json'
                blocker_raw = blocker_path.read_bytes() if blocker_path.is_file() else b''
                if 0 < len(blocker_raw) <= 8192:
                    blocker = json.loads(blocker_raw)
                    if (isinstance(blocker, dict) and blocker.get('schema_version') == 'supply_blocker_record_v1'
                            and blocker.get('policy_id') == data.get('policy_id')
                            and isinstance(blocker.get('cause'), str) and len(blocker['cause']) <= 700):
                        view['blocker'] = {
                            'cause': blocker['cause'], 'issued_at': str(blocker.get('issued_at'))[:40],
                            'issued_by': str(blocker.get('issued_by'))[:160],
                            'unlock_conditions': [str(x)[:300] for x in (blocker.get('unlock_conditions') or []) if isinstance(x, str)][:6],
                            'receiver': str(blocker.get('receiver'))[:200],
                            'evidence_refs': [str(x)[:200] for x in (blocker.get('evidence_refs') or []) if isinstance(x, str)][:8],
                            'settlement_ref': str(blocker.get('settlement_ref'))[:200]}
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                view['blocker'] = None
        source.update(status='READ', sha256=hashlib.sha256(raw).hexdigest(),
                      source_generated_at=iso(generated), reason=view['reason'],
                      registry_sha256=hashlib.sha256(registry_raw).hexdigest(), policy_file_sha256=ref['sha256'])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        source['reason'] = view['reason'] = str(exc)[:160]
    return view, source


def read_delivery_health(root, observed):
    """Optional Newton-owned API. No queue imports, retries, sends, ACKs or pyc writes."""
    path = Path(root)/'10_scripts/owner_attention_gate.py'
    source = {'path': str(path), 'source_observed_at': iso(observed), 'status': UNKNOWN}
    unknown = {'status': UNKNOWN, 'counts': None, 'counts_lower_bound': None, 'counts_complete': False,
               'records': [], 'automatic_resend_allowed': False, 'confirmed_sent_receipt': False,
               'reason': 'OPTIONAL_DELIVERY_READER_UNAVAILABLE'}
    try:
        raw = path.read_bytes()
        source['sha256'] = hashlib.sha256(raw).hexdigest()
        # Load the reviewed local API without importlib's __pycache__ side effect.
        module = {'__name__': '_qf_reporting_owner_attention', '__file__': str(path)}
        exec(compile(raw, str(path), 'exec'), module)
        value = module['read_owner_delivery_failures'](Path(root), row_limit=20, timeout_seconds=1.0)
        if not isinstance(value, dict) or value.get('status') not in ['OK', 'PARTIAL', UNKNOWN]:
            raise ValueError('INVALID_OPTIONAL_READER_RESULT')
        safe = {k: value.get(k) for k in ['schema_version', 'observed_at', 'status', 'counts',
                'counts_lower_bound', 'counts_complete', 'records_truncated', 'unattributed_terminal_count',
                'reader_fingerprint', 'automatic_resend_allowed', 'confirmed_sent_receipt', 'reason']}
        for key in ['counts', 'counts_lower_bound']:
            counts = safe[key]
            if counts is not None:
                safe[key] = {k: counts[k] for k in ['failed', 'unknown', 'unresolved_total']}
                if any(type(n) is not int or n < 0 for n in safe[key].values()):
                    raise ValueError('INVALID_DELIVERY_COUNTS')
        safe['records'] = []
        for record in value.get('records', [])[:20]:
            row = {k: record.get(k) for k in ['execution_id', 'job_id', 'native_status', 'native_store',
                   'queued_at', 'finished_at', 'payload_sha256', 'payload_hash_status',
                   'output_ref_status', 'delivery_claim', 'automatic_resend_allowed']}
            row['cron_output_refs'] = [{k: ref.get(k) for k in ['path', 'sha256', 'binding', 'hash_status']}
                                      for ref in record.get('cron_output_refs', [])[:3]]
            safe['records'].append(row)
        safe['source'] = {k: value.get('source', {}).get(k) for k in
                          ['deliveries_db', 'executions_db', 'sqlite_mode', 'query_only', 'coverage']}
        source.update(status=safe['status'], source_generated_at=safe.get('observed_at') or UNKNOWN,
                      reader_fingerprint=safe.get('reader_fingerprint') or UNKNOWN)
        return safe, source
    except Exception:
        return unknown, source


# JSON1 projects only allowlisted fields. Payload stdout, env, configs and tokens never leave SQLite.
FIELDS = {
    "task_id": "$.task_id", "timestamp": "$.timestamp", "status": "$.status",
    "result_id": "$.result_id", "completed_at": "$.completed_at", "claimed_at": "$.claimed_at",
    "running_at": "$.running_at", "claim_id": "$.claim_id", "node_id": "$.node_id",
    "stale_at": "$.stale_at", "result_status": "$.result_status",
    "engine_execution_proven": "$.engine_execution_proven", "closure_reason": "$.closure_reason",
    "charged_attempts": "$.charged_attempts", "automatic_retry_authorized": "$.automatic_retry_authorized",
    "target_node": "$.target_node", "task_type": "$.task_type",
    "research_only": "$.params.research_only", "research_program_id": "$.params.research_program_id",
    "created_at": "$.details.created_at", "engine_started": "$.details.engine_started",
    "economic_outcome": "$.details.economic_outcome", "status_ok": "$.details.status_ok",
    "runtime": "$.producer_attestation.runtime_identity",
    "attested": "$.producer_attestation.runtime_identity_match",
    "result_claim_id": "$.producer_attestation.lineage.claim_id",
    "evidence_id": "$.details.evidence_id",
    "run_end": "$.details.structured_backtest_result.native_execution_conformance.report.native_settings.backtest_run_end_ts",
    "run_id": "$.details.structured_backtest_result.native_execution_conformance.report.observed.run_id",
    "runtime_version": "$.details.structured_backtest_result.native_execution_conformance.report.observed.runtime_version",
    "sample_period": "$.details.structured_backtest_result.timerange",
    "cashflow_status": "$.details.structured_backtest_result.trade_cashflow_evidence.status",
    "cashflow_class": "$.details.structured_backtest_result.trade_cashflow_evidence.evidence_class",
    "cashflow_sha256": "$.details.structured_backtest_result.trade_cashflow_evidence.canonical_sha256",
    "cashflow_count": "$.details.structured_backtest_result.trade_cashflow_evidence.count.observed",
    "net": "$.details.structured_backtest_result.trade_cashflow_evidence.totals.net_after_slippage",
    "stress_net": "$.details.structured_backtest_result.trade_cashflow_evidence.totals.stress_net",
    "funding": "$.details.structured_backtest_result.trade_cashflow_evidence.totals.funding_pnl",
}


MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
# Legacy task has no parent_mission. Bind the reviewed task AND input, never a name prefix.
LEGACY_DISCOVERY_INPUTS = {
    'hermes-cross-asset-blind-hypothesis-20260912-003':
        'd2aa4edf66a7a5bc15ebd7e836ea96822444de026599ebce44974d84287de477',
}
NON_ECONOMIC_FIELDS = {k: FIELDS[k] for k in (
    'task_id', 'task_type', 'timestamp', 'status', 'result_id', 'completed_at',
    'claimed_at', 'running_at', 'claim_id', 'target_node', 'result_status')}
NON_ECONOMIC_FIELDS.update(parent_mission='$.params.parent_mission',
    authorization_scope='$.params.authorization_scope',
    input_sha256='$.params.input_artifact.source_artifact_sha256')
TASK_FIELDS = dict(NON_ECONOMIC_FIELDS)
TASK_FIELDS.update({k: FIELDS[k] for k in ('stale_at', 'engine_execution_proven',
    'closure_reason', 'charged_attempts', 'automatic_retry_authorized',
    'research_only', 'research_program_id')})
TASK_FIELDS.update(candidate_stage='$.params.candidate_stage',
    evidence_authority_class='$.params.evidence_authority_class',
    research_program_sha256='$.params.research_program_sha256',
    trial_id='$.params.research_program_trial_id',
    research_semantic_sha256='$.params.research_semantic_sha256')


def _program_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def read_development_bindings(root):
    """Reuse frozen registry identities, including retired/expired history.

    This reader grants no execution or economic acceptance. A missing/broken
    registry is a coverage gap, never permission to read arbitrary results.
    """
    path = root / '09_configs/research_programs_v1.json'
    source = {'path': str(path), 'status': UNKNOWN, 'programs': []}
    bindings = {}
    try:
        with path.open('rb') as stream:
            raw = stream.read(1024*1024+1)
        if len(raw) > 1024*1024:
            raise ValueError('REGISTRY_SIZE')
        registry = json.loads(raw)
        refs = registry.get('programs')
        if registry.get('schema_version') != 'governed_research_program_registry_v1' or not isinstance(refs, list) or len(refs) > 64:
            raise ValueError('REGISTRY_SCHEMA_OR_LIMIT')
        source['sha256'] = hashlib.sha256(raw).hexdigest()
        pending, seen = list(refs), set()
        while pending:
            ref = pending.pop(0)
            p = (root / ref['path']).resolve(strict=True)
            p.relative_to((root / '11_packages/research_programs').resolve())
            reference = (str(p), ref['sha256'])
            if reference in seen:
                continue
            seen.add(reference)
            if len(seen) > 64:
                raise ValueError('PROGRAM_LINEAGE_LIMIT')
            with p.open('rb') as stream:
                raw = stream.read(1024*1024+1)
            if len(raw) > 1024*1024 or hashlib.sha256(raw).hexdigest() != ref['sha256']:
                raise ValueError('PROGRAM_FILE_HASH')
            program = json.loads(raw)
            if program.get('parent_mission', program.get('owner_contract')) != MISSION:
                continue
            if program.get('execution_task_type', 'freqtrade_min_backtest') != 'freqtrade_min_backtest':
                continue
            if program.get('sample_class') != PAIRED_SAMPLE or any(program.get(k) is not True for k in
                    ('research_only', 'no_real_funds', 'no_automatic_promotion')):
                raise ValueError('PROGRAM_DEVELOPMENT_BOUNDARY')
            # Older executed programs remain explicitly hash-linked from their
            # registered successor. Follow that lineage, never glob or task names.
            predecessor = program.get('supersedes_engineering_program')
            if predecessor is not None:
                if not isinstance(predecessor, dict):
                    raise ValueError('PROGRAM_PREDECESSOR_REFERENCE')
                pending.append(predecessor)
            key = (program['program_id'], _program_digest(program))
            trials = {t['trial_id']: _program_digest(t['research_identity']) for t in program['trials']}
            if len(trials) != len(program['trials']) or not trials:
                raise ValueError('PROGRAM_TRIAL_IDENTITY')
            bindings[key] = trials
            source['programs'].append({'path': str(p), 'sha256': ref['sha256'],
                'program_id': key[0], 'semantic_sha256': key[1]})
        source['status'] = 'READ'
        return bindings, source
    except (OSError, ValueError, KeyError, TypeError) as exc:
        source.update(reason='DEVELOPMENT_REGISTRY_BINDING_UNAVAILABLE', error_class=type(exc).__name__)
        return {}, source


def development_binding(row, bindings):
    if (row.get('task_type') != 'freqtrade_min_backtest' or
            row.get('candidate_stage') != 'discovery' or
            row.get('evidence_authority_class') != PAIRED_SAMPLE or row.get('research_only') != 1):
        return None
    trials = bindings.get((row.get('research_program_id'), row.get('research_program_sha256')), {})
    if row.get('trial_id') in trials and trials[row['trial_id']] == row.get('research_semantic_sha256'):
        return 'FROZEN_PROGRAM_TRIAL_HASH_BOUND'
    return None


def non_economic_kind(row):
    bound = row.get('parent_mission') == MISSION
    if row.get('task_type') == 'deepseek_harness_blind_hypothesis':
        bound = bound or (row.get('task_id') in LEGACY_DISCOVERY_INPUTS and
                          row.get('input_sha256') == LEGACY_DISCOVERY_INPUTS[row['task_id']])
        return 'discovery_task' if bound else None
    if (bound and row.get('task_type') == 'deepseek_harness_attestation' and
            row.get('authorization_scope') == 'read_only_diagnostic_no_model_no_trade'):
        return 'readonly_attestation'
    return None


def _projection_sql(fields):
    # Multi-path JSON1 parses each large payload once, without selecting its body.
    return "json_extract(o.payload_json," + ','.join("'"+p+"'" for p in fields.values()) + ')'


def _projection_row(fields, raw):
    values = json.loads(raw)
    if not isinstance(values, list) or len(values) != len(fields):
        raise ValueError('PROJECTION_SHAPE')
    # Preserve single-path JSON1 scalar boolean and object/text conventions.
    return {key: int(value) if isinstance(value, bool) else
            json.dumps(value, ensure_ascii=False, separators=(',', ':')) if isinstance(value, (dict, list)) else value
            for key, value in zip(fields, values)}


def _task_and_result_headers(conn, root, row_limit):
    """Scan once; CASE keeps all result payloads outside the JSON parser."""
    tasks = str(root / '14_ledgers/tasks.jsonl')
    results = str(root / '14_ledgers/results.jsonl')
    fields = _projection_sql(TASK_FIELDS)
    query = ("SELECT o.ledger_path,o.commit_seq,o.ordinal,o.payload_sha256,c.created_at,"
             "CASE WHEN o.ledger_path=? THEN " + fields + " ELSE NULL END"
             " FROM outbox o NOT INDEXED LEFT JOIN commits c USING(commit_seq)"
             " WHERE (o.ledger_path=? AND c.commit_seq IS NOT NULL) OR o.ledger_path=?"
             " ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT ?")
    metadata, result_keys = [], []
    for ledger, seq, ordinal, sha, committed, projected in conn.execute(
            query, (tasks, tasks, results, 2 * (row_limit + 1))):
        if ledger == tasks:
            metadata.append((seq, ordinal, sha, committed, projected))
            if len(metadata) > row_limit:
                raise ValueError('ROW_LIMIT')
        else:
            result_keys.append((seq, ordinal))
            if len(result_keys) > row_limit:
                raise ValueError('ROW_LIMIT')
    return metadata, result_keys


def _read_canonical_once(root, observed, *, row_limit=20000, timeout_seconds=15):
    path = root / "14_ledgers/v8_canonical_core.sqlite3"
    source = {"path": str(path), "source_observed_at": iso(observed), "status": UNKNOWN,
              "coverage": "canonical_core_only_no_legacy_bootstrap_assumption",
              "projection_mode": "SINGLE_JSON1_PARSE_ALLOWLISTED_PATHS",
              "read_budget": {"timeout_seconds": timeout_seconds, "row_limit": row_limit}}
    conn = None
    stage = 'OPEN_READ_ONLY_DATABASE'
    started = time.monotonic()
    deadline = started+timeout_seconds
    stage_marks = [('OPEN_READ_ONLY_DATABASE', started)]
    def mark_stage(name):
        stage_marks.append((name, time.monotonic()))
        return name
    try:
        conn = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=1)
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.execute("BEGIN")
        stage = mark_stage('READ_SNAPSHOT_WATERMARK')
        first = conn.execute("SELECT created_at FROM commits ORDER BY commit_seq LIMIT 1").fetchone()
        last = conn.execute("SELECT commit_seq,commit_sha256,created_at FROM commits ORDER BY commit_seq DESC LIMIT 1").fetchone()
        epoch = conn.execute("SELECT value FROM kernel_meta WHERE key='writer_epoch'").fetchone()
        source.update(first_commit_at=first[0] if first else UNKNOWN,
                      watermark={"commit_seq": last[0], "commit_sha256": last[1], "created_at": last[2]} if last else None,
                      writer_epoch=epoch[0] if epoch else UNKNOWN)
        stage = mark_stage('READ_DEVELOPMENT_BINDINGS')
        bindings, binding_source = read_development_bindings(root)
        source['development_bindings'] = binding_source
        # One metadata-only task pass. Results (including protected outcomes) are
        # not parsed to discover their task identity. The canonical result command
        # binds its task terminal and result rows in the same commit transaction.
        stage = mark_stage('READ_TASK_METADATA')
        metadata, result_keys = _task_and_result_headers(conn, root, row_limit)
        latest, history = {}, []
        for values in metadata:
            seq, ordinal, sha, committed, projected = values
            if stamp(committed) > stamp(observed):
                continue
            row = _projection_row(TASK_FIELDS, projected)
            row.update(commit_seq=seq, ordinal=ordinal, ledger='tasks.jsonl',
                       payload_sha256=sha, committed_at=committed)
            latest.setdefault(row.get('task_id'), row)
            history.append(row)
        authorized = {tid: development_binding(row, bindings) for tid, row in latest.items()}
        authorized = {tid: binding for tid, binding in authorized.items() if binding}
        bound_non_economic = {tid for tid, row in latest.items() if non_economic_kind(row)}
        source.update(performance_scope='CURRENT_MISSION_EXPOSED_DEVELOPMENT_ONLY',
                      authorized_task_ids=sorted(authorized), other_scopes='UNKNOWN_NOT_READ')
        if not authorized:
            source['reason'] = 'NO_AUTHORIZED_DEVELOPMENT_SCOPE'
        rows = []
        result_commits = {}
        for row in history:
            tid = row.get('task_id')
            if tid in authorized:
                identity_fields = ('research_program_id', 'research_program_sha256', 'trial_id',
                                   'research_semantic_sha256', 'candidate_stage', 'evidence_authority_class')
                if development_binding(row, bindings) != authorized[tid] or any(
                        row.get(k) != latest[tid].get(k) for k in identity_fields):
                    raise ValueError('DEVELOPMENT_SCOPE_MUTATION')
                row['development_binding'] = authorized[tid]
                result_commits.setdefault(row['commit_seq'], set()).add(tid)
                rows.append(row)
            elif tid in bound_non_economic:
                rows.append(row)
        stage = mark_stage('CHECK_RESULT_TRANSACTION_COVERAGE')
        task_commits = {r['commit_seq'] for r in history}
        unlinked = [seq for seq, _ in result_keys if seq not in task_commits and seq <= source['watermark']['commit_seq']]
        source['unlinked_result_commit_count'] = len(unlinked)
        # Indexed commit lookups avoid parsing unrelated multi-MB result bodies.
        select = _projection_sql(FIELDS)
        query = ("SELECT o.commit_seq,o.ordinal,o.payload_sha256,c.created_at,"+select+
                 " FROM outbox o JOIN commits c USING(commit_seq)"
                 " WHERE o.commit_seq=? AND o.ordinal=? AND o.ledger_path=?")
        stage = mark_stage('READ_DEVELOPMENT_ROWS')
        for seq in sorted(result_commits):
            headers = conn.execute("SELECT ordinal,json_extract(payload_json,'$.task_id',"
                "'$.producer_attestation.lineage.claim_id') FROM outbox WHERE commit_seq=? AND ledger_path=?",
                (seq, str(root/'14_ledgers/results.jsonl'))).fetchall()
            for ordinal, header in headers:
                if len(rows) >= row_limit:
                    raise ValueError('ROW_LIMIT')
                tid, claim = json.loads(header)
                if tid not in result_commits[seq]:
                    raise ValueError('RESULT_TASK_COMMIT_BINDING_MISMATCH')
                task_rows = [t for t in rows if t['ledger']=='tasks.jsonl' and
                             t['commit_seq']==seq and t['task_id']==tid]
                claims = {t.get('claim_id') for t in task_rows if t.get('claim_id')}
                if len(claims) != 1 or (claim and claim not in claims):
                    raise ValueError('RESULT_TASK_CLAIM_BINDING_MISMATCH')
                values = conn.execute(query, (seq, ordinal, str(root/'14_ledgers/results.jsonl'))).fetchone()
                seq, ordinal, sha, committed, projected = values
                row = _projection_row(FIELDS, projected)
                row.update(commit_seq=seq, ordinal=ordinal, ledger='results.jsonl',
                           payload_sha256=sha, committed_at=committed,
                           canonical_claim_id=next(iter(claims)),
                           development_binding=authorized[row['task_id']])
                if isinstance(row.get('runtime'), str):
                    row['runtime'] = json.loads(row['runtime'])
                rows.append(row)
        source.update(status='READ', projection_mode='TASK_METADATA_ONCE_COMMIT_INDEXED_RESULTS',
                      header_scan='SINGLE_SEQUENTIAL_TASK_AND_RESULT_HEADERS',
                      non_economic_scope='EXPLICIT_MISSION_OR_REVIEWED_LEGACY_INPUT',
                      selected_rows=len(rows), selection_sha256=digest(rows),
                      task_metadata_rows=len(history),
                      scope_complete=binding_source['status']=='READ' and not unlinked,
                      non_economic_unbound_task_count=sum(r.get('task_type') in
                        ('deepseek_harness_blind_hypothesis','deepseek_harness_attestation') and
                        not bool(non_economic_kind(r)) for r in latest.values()))
        return sorted(rows, key=lambda row: (row['commit_seq'], row['ordinal'])), source
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        source['status'] = UNKNOWN
        source['error_class'] = type(exc).__name__
        source['sqlite_errorname'] = getattr(exc, 'sqlite_errorname', None)
        source['bounded_timeout_seconds'] = timeout_seconds
        source['failure_stage'] = stage
        source['failure_reason'] = ('CANONICAL_READ_TIME_BUDGET_EXCEEDED'
            if source['sqlite_errorname'] == 'SQLITE_INTERRUPT' and time.monotonic() >= deadline
            else 'CANONICAL_ROW_LIMIT_EXCEEDED' if isinstance(exc, ValueError) and str(exc) in ('ROW_LIMIT', 'NON_ECONOMIC_ROW_LIMIT')
            else 'CANONICAL_DATABASE_UNAVAILABLE' if stage == 'OPEN_READ_ONLY_DATABASE'
            else 'CANONICAL_QUERY_OR_PROJECTION_INVALID')
        source["reason"] = "CANONICAL_READ_FAILED_OR_BOUNDED_LIMIT"
        return [], source
    finally:
        ended = time.monotonic()
        source['read_elapsed_ms'] = round((ended-started)*1000, 3)
        source['stage_trace'] = [name for name, _ in stage_marks]
        source['stage_elapsed_ms'] = {
            stage_marks[i][0]: round((stage_marks[i+1][1]-stage_marks[i][1])*1000, 3)
            for i in range(len(stage_marks)-1)
        }
        if stage_marks:
            source['stage_elapsed_ms'][stage_marks[-1][0]] = round((ended-stage_marks[-1][1])*1000, 3)
        if conn is not None:
            conn.close()



def read_canonical(root, observed, *, row_limit=20000, timeout_seconds=15, attempts=2):
    """Seal-time canonical read with ONE bounded retry on the transient timeout class.

    R41 root cause: a single seal-time stall exceeded the 15s budget (transient,
    cause not fully attributable from retained evidence).  Retry ONLY when the
    failure class is the bounded-time interrupt; row-limit, unavailable-database
    and invalid-query classes are never retried.  Attempt history and per-stage
    elapsed times are recorded for future attribution.
    """
    history = []
    rows, source = [], {}
    for attempt in range(1, max(1, attempts)+1):
        rows, source = _read_canonical_once(root, observed, row_limit=row_limit,
                                            timeout_seconds=timeout_seconds)
        history.append({"attempt": attempt, "status": source.get("status"),
                        "failure_reason": source.get("failure_reason"),
                        "failure_stage": source.get("failure_stage"),
                        "read_elapsed_ms": source.get("read_elapsed_ms")})
        if source.get("status") == "READ":
            source["attempts"] = attempt
            source["attempt_history"] = history
            source["bounded_retry"] = ("NOT_NEEDED" if attempt == 1
                                       else "SINGLE_RETRY_ON_TIME_BUDGET_EXCEEDED")
            return rows, source
        if source.get("failure_reason") != "CANONICAL_READ_TIME_BUDGET_EXCEEDED":
            break
    source["attempts"] = len(history)
    source["attempt_history"] = history
    source["bounded_retry"] = ("EXHAUSTED" if source.get("failure_reason") == "CANONICAL_READ_TIME_BUDGET_EXCEEDED"
                               else "NOT_APPLICABLE")
    return rows, source


def project_events(rows):
    events, tasks, gaps = [], {}, []
    for row in rows:
        if row['ledger'] == 'tasks.jsonl' and row.get('task_id'):
            tasks[row['task_id']] = row
    for row in rows:
        if row['ledger'] != 'results.jsonl':
            continue
        task = tasks.get(row.get('task_id'), {})
        research = task.get('task_type') == 'freqtrade_min_backtest' and bool(row.get('development_binding'))
        if not research:
            continue
        kind, event_time = 'research_run', row.get('run_end')
        if row.get('engine_started') == 0 and row.get('economic_outcome') == 0:
            kind, event_time = 'engineering_failure', row.get('created_at')
        try:
            ended, received = stamp(event_time), stamp(row['timestamp'])
            if ended > received+timedelta(seconds=2):
                raise ValueError('RUN_END_AFTER_RECEIPT')
            if kind == 'research_run' and (not row.get('run_id') or row.get('attested') != 1):
                raise ValueError('UNBOUND_RUN')
        except (ValueError, TypeError, OverflowError, OSError):
            gaps.append({"task_id": row.get('task_id'), "reason": "UNKNOWN_RUN_END_OR_IDENTITY",
                         "commit_seq": row['commit_seq'], "received_at": row.get('timestamp'),
                         "committed_at": row['committed_at']})
            continue
        claim = row.get('result_claim_id') or row.get('canonical_claim_id') or task.get('claim_id')
        if not claim:
            gaps.append({"task_id": row.get('task_id'), "reason": "UNKNOWN_CLAIM_IDENTITY", "received_at": row.get('timestamp'),
                         "committed_at": row['committed_at']})
            continue
        key = {'task_id': row['task_id'], 'claim_id': claim,
               'run_id': row.get('run_id') or row.get('result_id'), 'kind': kind}
        if not key['run_id']:
            gaps.append({"task_id": row.get('task_id'), "reason": "UNKNOWN_RESULT_IDENTITY", "received_at": row.get('timestamp'),
                         "committed_at": row['committed_at']})
            continue
        event = {"event_id": digest(key), "identity": key, "kind": kind,
                 "event_time": iso(ended), "received_at": iso(received),
                 "committed_at": row['committed_at'], "commit_seq": row['commit_seq'],
                 "payload_sha256": row['payload_sha256'], "evidence_id": row.get('evidence_id'),
                 "scope": {"research_program": task.get('research_program_id') or UNKNOWN,
                           "worker": _get(row.get('runtime') or {}, 'worker_version', UNKNOWN),
                           "engine": row.get('runtime_version') or UNKNOWN},
                 "sample_period": row.get('sample_period') or UNKNOWN,
                 "economic_level": "DEVELOPMENT_ONLY" if row.get('cashflow_class') == 'development' else UNKNOWN,
                 "independent_acceptance": UNKNOWN,
                 "economic": {"status": row.get('cashflow_status') or UNKNOWN,
                              "cashflow_sha256": row.get('cashflow_sha256') or UNKNOWN,
                              "trades": row.get('cashflow_count'), "net_usdt": row.get('net'),
                              "stress_net_usdt": row.get('stress_net'), "funding_usdt": row.get('funding')},
                 "is_live_account_profit": False}
        if event['economic']['status'] != 'VALID':
            for name in ['trades', 'net_usdt', 'stress_net_usdt', 'funding_usdt']:
                event['economic'][name] = None
        events.append(event)
    active = []
    for task in tasks.values():
        kind = non_economic_kind(task)
        if kind and task.get('status') in {'completed', 'failed'}:
            try:
                ended = stamp(task.get('completed_at'))
                received = stamp(task.get('timestamp'))
                if ended > received+timedelta(seconds=2) or not task.get('result_id') or not task.get('claim_id'):
                    raise ValueError('UNBOUND_TERMINATION')
                identity = {k: task[k] for k in ('task_id', 'claim_id', 'result_id')}
                identity['kind'] = kind
                events.append({'event_id': digest(identity), 'identity': identity, 'kind': kind,
                    'status': task['status'], 'result_status': task.get('result_status') or UNKNOWN,
                    'event_time': iso(ended), 'received_at': iso(received),
                    'committed_at': task['committed_at'], 'commit_seq': task['commit_seq'],
                    'payload_sha256': task['payload_sha256'], 'economic': None,
                    'economic_level': 'NOT_ECONOMIC_EVIDENCE', 'independent_acceptance': UNKNOWN,
                    'is_live_account_profit': False})
            except (ValueError, TypeError):
                gaps.append({'task_id': task.get('task_id'), 'reason': 'UNBOUND_NON_ECONOMIC_TERMINATION',
                             'received_at': task.get('timestamp'), 'committed_at': task['committed_at']})
        if task.get('status') in ['pending', 'claimed', 'running']:
            status = task['status']
            receipt = {'pending': 'committed_at', 'claimed': 'claimed_at', 'running': 'running_at'}[status]
            active.append({"task_id": task['task_id'], "status": status,
                           "status_at": task.get(receipt) or UNKNOWN,
                           "target_node": task.get('target_node') or UNKNOWN,
                           "claim_id": task.get('claim_id'), "commit_seq": task['commit_seq']})
    result_tasks = {row.get('task_id') for row in rows if row['ledger'] == 'results.jsonl'}
    for task_id, task in tasks.items():
        if not task.get('development_binding') or task_id in result_tasks or task.get('status') not in {'stale_claim', 'expired'}:
            continue
        claim = task.get('claim_id')
        if not claim:
            gaps.append({'task_id': task_id, 'reason': 'EXPIRED_WITHOUT_CLAIM_IDENTITY',
                         'received_at': task.get('timestamp'), 'committed_at': task['committed_at']})
            continue
        occurred = task.get('timestamp') or task.get('stale_at') or task.get('claimed_at')
        try:
            occurred_at = stamp(occurred)
        except (ValueError, TypeError, OverflowError):
            gaps.append({'task_id': task_id, 'reason': 'UNKNOWN_CONTROL_ATTEMPT_TIME',
                         'received_at': task.get('committed_at'), 'committed_at': task['committed_at']})
            continue
        identity = {'task_id': task_id, 'claim_id': claim or UNKNOWN, 'kind': 'control_attempt_without_result'}
        events.append({
            'event_id': digest(identity), 'identity': identity, 'kind': 'control_attempt_without_result',
            'event_time': iso(occurred_at), 'received_at': task.get('timestamp') or task['committed_at'],
            'committed_at': task['committed_at'], 'commit_seq': task['commit_seq'],
            'payload_sha256': task['payload_sha256'],
            'classification': 'CONTROL_TRANSPORT_FAILURE_SUPPORTED',
            'execution_state': 'UNKNOWN', 'economic_outcome': False,
            'status': task.get('status'), 'result_status': task.get('result_status') or 'no_result_received',
            'engine_execution_proven': bool(task.get('engine_execution_proven')),
            'charged_attempts': task.get('charged_attempts'),
            'automatic_retry_authorized': bool(task.get('automatic_retry_authorized')),
            'closure_reason': task.get('closure_reason') or UNKNOWN,
            'scope': {'research_program': task.get('research_program_id') or UNKNOWN,
                      'worker': task.get('target_node') or UNKNOWN, 'engine': UNKNOWN},
            'sample_period': UNKNOWN, 'economic_level': 'NOT_ECONOMIC_EVIDENCE',
            'independent_acceptance': UNKNOWN, 'economic': None, 'is_live_account_profit': False,
        })
    return events, active, gaps


def _read_execution_separations_once(root, start, end, observed, *, timeout_seconds=45):
    """Read-only, additive: in-window terminal executions bucketed with explicit exclusion reasons.

    This never changes the declared-development counters (they keep their original definitions).
    It exists so the SAME report can separate project execution, development results, research
    runs, pending acceptance and the reason each item sits outside the headline counters.

    Read budget defaults to 45 s: a cold page cache scan of the commands/outbox tables
    (about 100 MB each as of 2026-09) was measured at roughly 15-17 s, which exceeded the
    previous 15 s budget at seal time (2026-09-18 06:00 BJ degradation).
    """
    path = root / "14_ledgers/v8_canonical_core.sqlite3"
    out = {"status": UNKNOWN, "source": str(path), "source_observed_at": iso(observed),
           "window": window_for(end), "buckets": {}, "items": [], "needs_acceptance_count": 0,
           "exclusion_reasons": {}, "additive": "headline counters keep their original definitions"}
    import re as _re
    if not path.exists():
        out["reason"] = "MISSING"; return out
    deadline = time.monotonic() + timeout_seconds
    t_start = time.monotonic()
    stages = {}
    conn = None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.execute("BEGIN")
        rows = conn.execute("SELECT c.commit_seq,c.created_at FROM commits c CROSS JOIN commands cmd"
                            " ON cmd.command_id=c.command_id WHERE c.created_at>=? AND c.created_at<?"
                            " AND cmd.command_type='task_result_acceptance' ORDER BY c.commit_seq",
                            (iso(start), iso(end))).fetchall()
        stages['commands'] = round((time.monotonic() - t_start) * 1000, 3)
        bindings, binding_source = read_development_bindings(root)
        out['development_bindings'] = binding_source
        tasks = {}
        types = {}
        declared = set()
        nonterminal_receipts = []
        nonterminal_receipt_count = 0
        t_outbox = time.monotonic()
        for seq, created in rows:
            query = ('SELECT '+_projection_sql(TASK_FIELDS)+' FROM outbox o WHERE o.commit_seq=?'
                     ' AND o.ledger_path=? ORDER BY o.ordinal DESC')
            terminal_rows = [_projection_row(TASK_FIELDS, row[0]) for row in conn.execute(query,
                (seq, str(root/'14_ledgers/tasks.jsonl')))]
            if (len(terminal_rows) != 1 or not terminal_rows[0].get('task_id')
                    or not terminal_rows[0].get('result_id')):
                raise ValueError('RESULT_TERMINAL_COMMIT_BINDING')
            row = terminal_rows[0]
            if row.get('status') not in ('completed', 'failed', 'partial', 'rejected'):
                # An accepted result can still require activation or a Worker upgrade.
                # Bind that receipt in the SAME commit; never count it as a terminal run.
                known_pending = (
                    row.get('status') == 'pending_activation'
                    and row.get('task_type') == 'worker_self_update'
                    and row.get('result_status') == 'success'
                ) or (
                    row.get('status') == 'need_worker_upgrade'
                    and row.get('result_status') == 'worker_version_mismatch'
                )
                if not known_pending:
                    raise ValueError('RESULT_TERMINAL_COMMIT_BINDING')
                result_fields = {'task_id': '$.task_id', 'result_id': '$.result_id', 'status': '$.status'}
                result_query = ('SELECT ' + _projection_sql(result_fields)
                                + ' FROM outbox o WHERE o.commit_seq=? AND o.ledger_path=?')
                results = [_projection_row(result_fields, r[0]) for r in conn.execute(
                    result_query, (seq, str(root/'14_ledgers/results.jsonl')))]
                if (len(results) != 1 or any(results[0].get(k) != row[k] for k in ('task_id', 'result_id'))
                        or (row['status'] == 'pending_activation' and results[0].get('status') != 'success')):
                    raise ValueError('RESULT_NONTERMINAL_COMMIT_BINDING')
                nonterminal_receipt_count += 1
                if len(nonterminal_receipts) < 24:
                    nonterminal_receipts.append({
                        'task_id': row['task_id'], 'result_id': row['result_id'],
                        'task_type': row.get('task_type'), 'commit_seq': seq,
                        'committed_at': created, 'lifecycle_status': row['status'],
                        'result_status': row['result_status'], 'worker_result_status': results[0].get('status'),
                        'exclusion': 'result received; task not terminal; excluded from terminal and economic counts'})
                continue
            tid = row['task_id']
            entry = tasks.setdefault(tid, {'runs': 0})
            entry.update(runs=entry['runs']+1, terminal_status=row['status'], finished_at=created)
            types[tid] = row.get('task_type')
            if development_binding(row, bindings):
                declared.add(tid)
        stages['outbox'] = round((time.monotonic() - t_outbox) * 1000, 3)
        buckets, items = {}, []
        for tid, meta in sorted(tasks.items()):
            tt = types.get(tid) or UNKNOWN
            if tid in declared:
                bucket, reason = "development_declared", "in the declared development set - counted by the headline metrics"
            elif tt == "freqtrade_min_backtest":
                bucket, reason = ("development_undeclared",
                                  "development-shaped run outside the declared development set - NOT counted by the headline metrics")
            elif isinstance(tt, str) and tt.startswith("deepseek_harness"):
                bucket, reason = ("research_run_non_economic",
                                  "research-only execution - outside every economic counter by definition")
            elif isinstance(tt, str) and _re.search(r"canary|audit|doctor|smoke|lease|governance|continuity|data_|strategy", tt):
                bucket, reason = "operations", "operational or self-check execution - non-economic"
            else:
                bucket, reason = "other_unclassified", "task type not classified for economics - kept separate"
            buckets[bucket] = buckets.get(bucket, 0) + 1
            if bucket in {"development_undeclared", "research_run_non_economic"}:
                out["needs_acceptance_count"] += 1
            if len(items) < 24:
                items.append({"task_id": tid, "task_type": tt, "terminal_status": meta["terminal_status"],
                              "finished_at": meta["finished_at"], "bucket": bucket, "exclusion": reason})
        out.update(status="READ", buckets=buckets, items=items,
                   nonterminal_receipt_count=nonterminal_receipt_count,
                   nonterminal_receipts=nonterminal_receipts,
                   exclusion_reasons={b: items_reason for b, items_reason in {
                       "development_declared": "counted by economic_runs / engineering_failures",
                       "development_undeclared": "no valid frozen program/trial binding - excluded from economic counters",
                       "research_run_non_economic": "research-only by task type - non-economic",
                       "operations": "operational/self-check - non-economic",
                       "other_unclassified": "unclassified task type - excluded pending classification"}.items()})
        out["note"] = ("buckets are in-window terminal task results from the canonical core; "
                       "counts here are NOT the economic counters")
    except Exception as exc:
        out["status"] = UNKNOWN
        if isinstance(exc, sqlite3.OperationalError) and "interrupt" in str(exc).lower():
            out["failure_reason"] = "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED"
            out["reason"] = "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED"
        else:
            out["reason"] = f"{type(exc).__name__}: {exc}"[:160]
    finally:
        if conn is not None:
            conn.close()
        out["read_elapsed_ms"] = round((time.monotonic() - t_start) * 1000, 3)
        out["stage_elapsed_ms"] = stages
    return out


def read_execution_separations(root, start, end, observed, *, timeout_seconds=45, attempts=2):
    """Seal-time execution-separation read with ONE bounded retry on the bounded-time interrupt class.

    R44 root context: seal-time cold-cache scans of the canonical core can exceed the read
    budget (measured ~15-17 s cold vs <1 s warm for the same in-window queries).  The main
    read (read_canonical) has carried this resilience since R42; this branch did not, and the
    2026-09-18 06:00 BJ seal degraded to UNKNOWN with a raw 'OperationalError: interrupted'.
    Retry ONLY the bounded-time interrupt class; missing-database and other classes are never
    retried.  Attempt history and per-stage timings are recorded for future attribution.
    """
    history = []
    out = {}
    for attempt in range(1, max(1, attempts) + 1):
        out = _read_execution_separations_once(root, start, end, observed,
                                               timeout_seconds=timeout_seconds)
        history.append({"attempt": attempt, "status": out.get("status"),
                        "failure_reason": out.get("failure_reason"),
                        "read_elapsed_ms": out.get("read_elapsed_ms")})
        if out.get("status") == "READ":
            out["attempts"] = attempt
            out["attempt_history"] = history
            out["bounded_retry"] = ("NOT_NEEDED" if attempt == 1
                                    else "SINGLE_RETRY_ON_TIME_BUDGET_EXCEEDED")
            return out
        if out.get("failure_reason") != "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED":
            break
    out["attempts"] = len(history)
    out["attempt_history"] = history
    out["bounded_retry"] = ("EXHAUSTED" if out.get("failure_reason") == "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED"
                            else "NOT_APPLICABLE")
    return out


def collect_snapshot(root, *, window_end, observed_at, evidence_index=None, source_bindings=None, clock=None):
    """Shared report/handoff API; returns allowlisted JSON, never persists anything.

    SQLite rows are transaction-consistent. Auxiliary cached projections carry independent
    hashes and source timestamps and are ONLY current-state context, never closed-window totals.
    """
    root = Path(root).resolve()
    end, observed = stamp(window_end), stamp(observed_at)
    clock = clock or (lambda:datetime.now(timezone.utc))
    def witnessed(fn,*args):
        began=iso(clock()); data,meta=fn(*args);finished=iso(clock())
        meta=dict(meta,read_started_at=began,read_attempt_completed_at=finished,
            successful_read_completed_at=finished if meta.get('status') in ('READ','OK') else None,
            read_clock='ACTUAL_READER_CLOCK_NOT_EVENT_OR_ARRIVAL')
        return data,meta
    rid = report_id(end)
    if observed < end:
        raise ValueError('OBSERVATION_BEFORE_SEAL')
    rows, source = witnessed(read_canonical, root, observed)
    events, active, gaps = project_events(rows)
    try:
        separations = read_execution_separations(root, end-timedelta(days=1), end, observed)
    except Exception as exc:
        separations = {"status": UNKNOWN, "reason": f"{type(exc).__name__}: {exc}"[:160]}
    all_event_gaps = list(gaps)
    historical_gap_count = sum(1 for g in gaps if g.get('received_at') and stamp(g['received_at']) < end-timedelta(days=1))
    gaps = [g for g in gaps if not g.get('received_at') or stamp(g['received_at']) >= end-timedelta(days=1)]
    if separations.get('status') != 'READ':
        gaps.append({"source": "separations", "reason": separations.get('reason', UNKNOWN)})
    research_gaps = list(gaps)
    current_root, root_source = witnessed(_read_projection, root, '00_root_seed/current_root_package.json', observed)
    programs, program_source = witnessed(_read_projection, root, '14_ledgers/research_program_state.json', observed)
    supply, supply_source = witnessed(read_research_supply, root, observed)
    nodes, node_source = witnessed(_read_projection, root, '14_ledgers/latest_node_state.json', observed)
    delivery_health, delivery_source = witnessed(read_delivery_health, root, observed)
    workers = nodes.get('workers', nodes)
    worker_rows = []
    if isinstance(workers, dict):
        for name, node in workers.items():
            if isinstance(node, dict) and ('worker_version' in node or name == 'local-01'):
                worker_rows.append({"node": name, **{k: node.get(k, UNKNOWN) for k in
                    ['worker_version', 'timestamp', 'current_task', 'worker_generation']}})
    sources = {'canonical': source, 'root': root_source, 'programs': program_source, 'workers': node_source,
               'owner_delivery': delivery_source, 'research_supply': supply_source}
    for name, meta in sources.items():
        if meta['status'] not in ['READ', 'OK']:
            gaps.append({"source": name, "reason": meta.get('reason', UNKNOWN)})
    try:
        complete = source['status'] == 'READ' and source.get('scope_complete', True) and stamp(source['first_commit_at']) <= end-timedelta(days=1)
    except (ValueError, KeyError):
        complete = False
    program_rows = programs.get('programs', [])
    if isinstance(program_rows, dict):
        program_rows = list(program_rows.values())
    result = {"schema_version": SCHEMA, "report_id": rid, "window": window_for(end),
              "source_observed_at": iso(observed), "source_identity": digest(sources),
              "source_watermarks": sources, "coverage_complete": complete and not research_gaps,
              "historical_gap_count": historical_gap_count,
              "coverage_scope": "DECLARED_DEVELOPMENT_AND_BOUND_DISCOVERY_READONLY_METADATA_PLUS_SEPARATED_IN_WINDOW_EXECUTIONS_OTHER_SCOPES_UNKNOWN",
              "coverage_scope_definition": ("complete only for hash-bound registered development programs and their explicit frozen predecessors + bound discovery + read-only metadata + the additive execution separation block; "
                                           "it does NOT cover undeclared development-shaped runs, research-only runs, or any non-mission scope (explicitly UNKNOWN)"),
              "separations": separations,
              "identities": {"root": {"version": current_root.get('version', UNKNOWN),
                                       "source_sha256": root_source.get('sha256', UNKNOWN)},
                             "report_schema": SCHEMA,
                             "delivery": {"mission": MISSION, "revision": UNKNOWN, "acceptance": UNKNOWN}},
              "events": events,
              "current_state": {"observed_at": iso(observed), "is_closed_window_total": False,
                                "active_tasks": active if source['status'] == 'READ' else None,
                                "workers": worker_rows,
                                "owner_delivery_failures": delivery_health,
                                "programs": [{k: p.get(k, UNKNOWN) for k in ['program_id', 'status', 'next_consumer',
                                             'reason', 'error', 'dependencies', 'next_action']}
                                             for p in program_rows if isinstance(p, dict)],
                                "programs_source_at": program_source.get('source_generated_at', UNKNOWN),
                                "research_supply": supply,
                                "next_consumer_execution": "UNKNOWN_NAME_IS_NOT_RECEIPT",
                                "next_plan_admission": UNKNOWN,
                                "unattended_cloud_publication": UNKNOWN},
              "gaps": gaps, "formal_acceptance": UNKNOWN, "account_trades": UNKNOWN,
              "owner_decision": UNKNOWN, "authority": "DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE"}
    from reporting_dimensions import collect_auxiliary, lifecycle_records
    auxiliary, auxiliary_sources = collect_auxiliary(root, observed, clock=clock)
    result['operating_input'] = {'schema': 'operating_dimensions_input_v1',
        'lifecycle': lifecycle_records(rows), 'all_event_gaps': all_event_gaps,
        'auxiliary': auxiliary, 'sources': auxiliary_sources}
    result['source_watermarks'].update(auxiliary_sources)
    paired_events, paired_source = witnessed(read_paired_receipts, root, observed)
    result['events'].extend(paired_events)
    result['operating_input']['paired_receipts'] = {'schema': 'paired_report_receipts_v1', 'source': paired_source}
    result['source_watermarks']['paired_receipts'] = paired_source
    # Optional explicit, hash-bound report-only input. Default adds no file scan.
    from reporting_evidence import read_sources
    from reporting_evidence import read_input_refs
    defaults,input_source=read_input_refs(root,clock=clock)
    if evidence_index is None:evidence_index=defaults.get('evidence_index')
    if source_bindings is None:source_bindings=defaults.get('source_bindings')
    result['source_watermarks']['report_input_pointer']=input_source
    evidence = read_sources(root, evidence_index, observed_at=observed)
    result['owner_evidence_input'] = evidence
    if evidence_index is not None:
        result['source_watermarks']['owner_evidence'] = evidence['source']
    from reporting_evidence import read_bindings
    result['source_observed_at']=iso(max(stamp(clock()),observed))
    context=read_bindings(root,source_bindings,observed_at=result['source_observed_at'],clock=clock)
    result['source_observed_at']=iso(max(stamp(clock()),stamp(result['source_observed_at'])))
    result['report_source_input']=context
    if source_bindings is not None:
        result['source_watermarks']['report_source_bindings']={
            'status':context['status'],'index':source_bindings,'source_reads':context['reads']}
    result['coverage_catalog']={
        'complete':False,'scope':'ALL_MISSION_REPORT_SOURCE_COVERAGE_NOT_ESTABLISHED',
        'selected_canonical_scope':result['coverage_scope'],
        'selected_canonical_complete':result['coverage_complete'],
        'not_counted_by_canonical':['CLOUD_ENGINEERING_FAILURES','NATIVE_REVIEW_TASK_EVENTS','OWNER_FEE_APPROVALS','RUNTIME_ADOPTION_AND_STATE_RETURN'],
        'missing_source_providers':[
            {'source':'CLOUD_ENGINEERING_FAILURES','provider':'Original Cloud execution receipt publisher'},
            {'source':'NATIVE_REVIEW_TASK_EVENTS','provider':'Original coordinator native read-only task/event publisher'}],
        'extra_source_status':context['status'],'extra_sources_do_not_complete_global_coverage':True}
    result['source_identity'] = digest(result['source_watermarks'])
    return result
