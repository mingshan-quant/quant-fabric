"""Rebuild a fixed report source change; no deployment or sender calls.

Inputs are the five physically captured current sources and their entry shim.
Previous sources are retained byte-for-byte; this alone does not prove recovery.
"""
from pathlib import Path
import argparse
import ast
import copy
import hashlib
import json
import os
import textwrap

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'runtime/hub/report_build.json'
ADDON = ROOT / 'tools/report_sources/r55_current_snapshot.Source.py'
SENDER = ROOT / 'tools/report_sources/r82_service_sender.Source.py'
CHILD_IDENTITY = ROOT / 'tools/report_sources/r55_child_executable_identity.Source.py'
RETIREMENT_READER = ROOT / 'producer/macos_backup_v1.py'
AUTOMATIC_CORRECTION = ROOT / 'tools/report_sources/r55_automatic_correction.Source.py'
ACCOUNT_READOUT = ROOT / 'tools/report_sources/r55_account_readout.Source.py'
ACCOUNT_SOURCE = ROOT / 'tools/account_report_source.py'
CURRENT_SUMMARY = ROOT / 'tools/report_sources/r55_current_daily_summary.Source.py'
WALLET_OVERVIEW = ROOT / 'tools/report_sources/r55_wallet_overview.Source.py'
WALLET_SOURCES = ('tools/account_wallet_source.py', 'executor/__init__.py',
                  'executor/live_credentials_v1.py', 'executor/live_venue_v1.py')


def need(value, reason):
    if not value:
        raise ValueError(reason)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def compose_snapshot(snapshot, addon):
    """Replace the Git-owned current view, retaining the whole external base."""
    marker=b'# New collections only. Frozen reports lacking this marker keep their old renderer.'
    if marker in snapshot:
        need(snapshot.count(marker)==1 and addon.startswith(marker),'CURRENT_ADDON_BOUNDARY')
        start=snapshot.index(marker);lines=snapshot.splitlines(keepends=True)
        tree=ast.parse(snapshot);first=len(snapshot[:start].splitlines())+1
        renderer=next((n for n in tree.body if isinstance(n,ast.FunctionDef)
                       and n.name=='render_research_operating_v1'and n.lineno>=first),None)
        need(renderer is not None,'CURRENT_ADDON_END')
        allowed=set()
        for n in ast.parse(addon).body:
            if isinstance(n,ast.FunctionDef):allowed.add(n.name)
            elif isinstance(n,ast.Assign):allowed.update(t.id for t in n.targets if isinstance(t,ast.Name))
        for n in tree.body:
            if first<=n.lineno<=renderer.end_lineno:
                names=({n.name}if isinstance(n,ast.FunctionDef)else
                       {t.id for t in n.targets if isinstance(t,ast.Name)}if isinstance(n,ast.Assign)else set())
                need(names and names<=allowed,'FOREIGN_CURRENT_ADDON_NODE')
        end=sum(map(len,lines[:renderer.end_lineno]))
        new=snapshot[:start]+addon+snapshot[end:]
        compile(new,'reporting_snapshot.py','exec')
        return new
    # Compatibility for a pre-current collection: only the original capacity
    # function exists there. Do not invent a complete current machine source.
    tree, source = ast.parse(snapshot), ast.parse(addon)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_current_capacity']
    replacements = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == '_current_capacity']
    need(len(functions) == len(replacements) == 1, 'EXACT_CURRENT_CAPACITY_FUNCTION')
    old, target = functions[0], replacements[0]
    pins = [n for n in tree.body if isinstance(n, ast.Assign) and
            any(isinstance(t, ast.Name) and t.id == 'CURRENT_CAPACITY_SHA' for t in n.targets)]
    need(len(pins) <= 1, 'AMBIGUOUS_CAPACITY_PIN')
    lines, updated = snapshot.decode().splitlines(True), addon.decode().splitlines(True)
    edits = [(old.lineno-1, old.end_lineno, ''.join(updated[target.lineno-1:target.end_lineno]))]
    edits += [(n.lineno-1, n.end_lineno, '') for n in pins]
    for start, end, value in sorted(edits, reverse=True):
        lines[start:end] = [value]
    new = ''.join(lines).encode()
    compile(new, 'reporting_snapshot.py', 'exec')
    def unaffected(module):
        return [ast.dump(n, include_attributes=False) for n in module.body
                if not (isinstance(n, ast.FunctionDef) and n.name == '_current_capacity')
                and not (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                         t.id == 'CURRENT_CAPACITY_SHA' for t in n.targets))]
    need(unaffected(tree) == unaffected(ast.parse(new)), 'UNRELATED_SOURCE_CHANGED')
    return new


def compose_pm_link_identity(source, update):
    """Change only one link inode and its non-secret identity receipt reference."""
    name = '_REPORT_PM_STATE_LINK_BINDING'
    nodes = [n for n in ast.parse(source).body if isinstance(n, ast.Assign) and
             len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    need(len(nodes) == 1 and nodes[0].lineno == nodes[0].end_lineno, 'EXACT_PM_LINK_BINDING')
    node = nodes[0]; before = ast.literal_eval(node.value)
    logical = update['logical_state']; old_pin = update['before_identity']; new_pin = update['after_identity']
    need(before['logical_state'] == logical and before['identities'][logical] == old_pin,
         'PM_LINK_PREIMAGE')
    need(before['identity_receipt_sha256'] == update['before_identity_receipt_sha256'],
         'PM_LINK_RECEIPT_PREIMAGE')
    need(set(old_pin) == set(new_pin) and
         {k: v for k, v in old_pin.items() if k != 'ino'} ==
         {k: v for k, v in new_pin.items() if k != 'ino'}, 'PM_LINK_NON_INODE_DELTA')
    need(type(new_pin['ino']) is int and new_pin['ino'] > 0 and new_pin['ino'] != old_pin['ino'],
         'PM_LINK_NEW_MEASURED_IDENTITY')
    digest = update['after_identity_receipt_sha256']
    need(type(digest) is str and len(digest) == 64 and all(c in '0123456789abcdef' for c in digest)
         and digest != update['before_identity_receipt_sha256'], 'PM_LINK_NEW_IDENTITY_RECEIPT')
    after = copy.deepcopy(before)
    after['identities'][logical] = copy.deepcopy(new_pin)
    after['identity_receipt_sha256'] = digest
    lines = source.decode().splitlines(True)
    need(lines[node.lineno-1] == name + ' = ' + repr(before) + '\n', 'EXACT_PM_LINK_LITERAL_LINE')
    lines[node.lineno-1] = name + ' = ' + repr(after) + '\n'
    result = ''.join(lines).encode()
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_result_reader(snapshot, reader, *, instruction_budget=False):
    """Copy page/opted-in SQL budget callbacks, retaining installed accounting."""
    def one(raw):
        nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)
                 and n.name == '_ri_research_result_receipts']
        need(len(nodes) == 1, 'EXACT_RESULT_READER_REQUIRED')
        pages = [n for n in ast.walk(nodes[0]) if isinstance(n, ast.FunctionDef) and n.name == 'pages']
        need(len(pages) == 1, 'EXACT_RESULT_PAGES_REQUIRED')
        return pages[0]
    old, new = one(snapshot), one(reader)
    edits = [(old, new)]
    if instruction_budget:
        def budget(raw):
            outer = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)
                     and n.name == '_ri_readonly']
            need(len(outer) == 1, 'EXACT_READ_BUDGET_REQUIRED')
            callbacks = [n for n in ast.walk(outer[0]) if isinstance(n, ast.FunctionDef)
                         and n.name == 'stop']
            need(len(callbacks) == 1, 'EXACT_READ_BUDGET_CALLBACK_REQUIRED')
            return callbacks[0]
        edits.append((budget(snapshot), budget(reader)))
    lines, source = snapshot.decode().splitlines(True), reader.decode().splitlines(True)
    for old, new in sorted(edits, key=lambda pair: pair[0].lineno, reverse=True):
        need(old.col_offset == new.col_offset, 'RESULT_CALLBACK_INDENT')
        lines[old.lineno-1:old.end_lineno] = source[new.lineno-1:new.end_lineno]
    result = ''.join(lines).encode()
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_development_registry_reader(snapshot, reader):
    """Replace the bound registry reader without replacing the active snapshot."""
    def locate(raw):
        found = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)
                 and n.name == 'read_development_bindings']
        need(len(found) == 1, 'EXACT_DEVELOPMENT_REGISTRY_READER')
        return found[0]
    old, new = locate(snapshot), locate(reader)
    lines = snapshot.decode().splitlines(True)
    source = reader.decode().splitlines(True)
    lines[old.lineno-1:old.end_lineno] = source[new.lineno-1:new.end_lineno]
    result = ''.join(lines).encode()
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_source_scopes(snapshot):
    """Wire the new readers at the existing collector, after module definitions."""
    nodes = [n for n in ast.parse(snapshot).body if isinstance(n, ast.FunctionDef)
             and n.name == 'collect_snapshot']
    need(len(nodes) == 1, 'EXACT_SOURCE_SCOPE_COLLECTOR')
    collector = nodes[0]
    lines = snapshot.decode().splitlines(True)
    body = ''.join(lines[collector.lineno-1:collector.end_lineno])
    old_gaps = ("    historical_gap_count = sum(1 for g in gaps if g.get('received_at') and stamp(g['received_at']) < end-timedelta(days=1))\n"
                "    gaps = [g for g in gaps if not g.get('received_at') or stamp(g['received_at']) >= end-timedelta(days=1)]\n")
    if old_gaps in body:
        body = body.replace(old_gaps, "    historical_gap_count, gaps = _current_window_gaps(gaps, end-timedelta(days=1))\n", 1)
        lines[collector.lineno-1:collector.end_lineno] = [body]
        snapshot = ''.join(lines).encode()
        collector = next(n for n in ast.parse(snapshot).body
                         if isinstance(n, ast.FunctionDef) and n.name == 'collect_snapshot')
    if (isinstance(collector.body[-1], ast.Return)
            and ast.unparse(collector.body[-1].value) == '_current_source_scopes(result)'):
        body = ast.get_source_segment(snapshot.decode(), collector)
        need(body.count('witnessed(_current_research_supply, root, observed)') == 1
             and 'witnessed(read_research_supply, root, observed)' not in body,
             'EXACT_SOURCE_SCOPE_SUPPLY_CALL')
        return snapshot
    need(isinstance(collector.body[-1], ast.Return)
         and isinstance(collector.body[-1].value, ast.Name)
         and collector.body[-1].value.id == 'result', 'EXACT_SOURCE_SCOPE_RETURN')
    lines = snapshot.decode().splitlines(True)
    body = ''.join(lines[collector.lineno-1:collector.end_lineno])
    before = 'witnessed(read_research_supply, root, observed)'
    need(body.count(before) == 1, 'EXACT_SOURCE_SCOPE_SUPPLY_CALL')
    body = body.replace(before, 'witnessed(_current_research_supply, root, observed)', 1)
    tail = lines[collector.body[-1].lineno-1]
    need(tail.strip() == 'return result', 'EXACT_SOURCE_SCOPE_RETURN_LINE')
    body = body[:-len(tail)] + tail.replace('return result', 'return _current_source_scopes(result)')
    lines[collector.lineno-1:collector.end_lineno] = [body]
    result = ''.join(lines).encode()
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_paired_retirement(snapshot):
    """Stop the historical paired replay at its current collection caller."""
    tree = ast.parse(snapshot)
    readers = [n for n in tree.body if isinstance(n, ast.FunctionDef)
               and n.name == 'read_paired_receipts']
    collectors = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == 'collect_snapshot']
    need(len(readers) == len(collectors) == 1, 'EXACT_PAIRED_READER_AND_CALLER')
    lines = snapshot.decode().splitlines(True)
    body = ''.join(lines[collectors[0].lineno-1:collectors[0].end_lineno])
    old = ("    paired_events, paired_source = witnessed(read_paired_receipts, root, observed)\n"
           "    result['events'].extend(paired_events)\n"
           "    result['operating_input']['paired_receipts'] = {'schema': 'paired_report_receipts_v1', 'source': paired_source}\n"
           "    result['source_watermarks']['paired_receipts'] = paired_source\n")
    new = ("    result['source_watermarks']['paired_receipts'] = {\n"
           "        'status': 'NOT_APPLICABLE',\n"
           "        'reason': 'RETIRED_HISTORICAL_PAIRED_RECOMPUTATION_NOT_CURRENT_RESEARCH',\n"
           "        'read_attempted': False,\n"
           "        'historical_registry_path': str(root/'09_configs/research_programs_v1.json')}\n")
    need(body.count(old) == 1, 'EXACT_PAIRED_COLLECTION_CALL')
    lines[collectors[0].lineno-1:collectors[0].end_lineno] = [body.replace(old, new, 1)]
    del lines[readers[0].lineno-1:readers[0].end_lineno]
    result = ''.join(lines).encode()
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_service_sender(source, sender, *, sdk_only=False):
    """Rebind the installed sender to the selected Hermes SDK and interpreter."""
    assignments = []
    for body in (source, sender):
        nodes = [n for n in ast.parse(body).body if isinstance(n, ast.Assign)
                 and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                 and n.targets[0].id == '_REPORT_NATIVE_BINDING']
        need(len(nodes) == 1, 'EXACT_SERVICE_SENDER_BINDING')
        assignments.append(nodes[0])
    old, new = assignments
    before, after = ast.literal_eval(old.value), ast.literal_eval(new.value)
    runtime_paths = {'sdk_root'} if sdk_only else {'sdk_root', 'python'}
    need(before['schema'] == after['schema'] == 'report_native_service_sdk_binding_v2'
         and before.keys() == after.keys()
         and {k for k in before if before[k] != after[k]} == runtime_paths,
         'SERVICE_SENDER_RUNTIME_ONLY')
    lines = source.splitlines(keepends=True)
    lines[old.lineno-1:old.end_lineno] = sender.splitlines(keepends=True)[new.lineno-1:new.end_lineno]
    result = b''.join(lines)
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_service_sender_binding_diagnostics(source):
    """Distinguish the three original runtime predicates without changing admission."""
    combined = (
        b"    _native_need(Path(root).resolve() == Path('/opt/quant-fabric')\n"
        b"        and Path(sys.executable).resolve() == Path(binding['python']).resolve()\n"
        b"        and os.environ.get('HERMES_HOME') == binding['hermes_home'],\n"
        b"        'INTERPRETER', 'REPORT_RUNTIME_BINDING')\n"
    )
    individual = (
        b"    _native_need(Path(root).resolve() == Path('/opt/quant-fabric'),\n"
        b"        'INTERPRETER', 'REPORT_ROOT_BINDING')\n"
        b"    _native_need(Path(sys.executable).resolve() == Path(binding['python']).resolve(),\n"
        b"        'INTERPRETER', 'REPORT_EXECUTABLE_BINDING')\n"
        b"    _native_need(os.environ.get('HERMES_HOME') == binding['hermes_home'],\n"
        b"        'INTERPRETER', 'REPORT_HERMES_HOME_BINDING')\n"
    )
    predicates = b"'INTERPRETER_BOUND','REPORT_RUNTIME_BINDING','INTERPRETER_PIN_DRIFT',"
    need(source.count(combined) == 1 and source.count(predicates) == 1, 'EXACT_SERVICE_SENDER_RUNTIME_GUARD')
    result = source.replace(combined, individual).replace(
        predicates, predicates + b"\n        'REPORT_ROOT_BINDING','REPORT_EXECUTABLE_BINDING','REPORT_HERMES_HOME_BINDING',")
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_service_sender_child_environment(source):
    """Remove launcher overrides only from the pinned report child's environment."""
    boundary = (
        b"    def send(path, timeout):\n"
        b"        env = dict(os.environ, HERMES_HOME=str(root/'09_configs/hermes'))\n"
    )
    next_line = b"        code = ("
    need(source.count(boundary + next_line) == 1, 'EXACT_CHILD_ENVIRONMENT')
    clean = (
        b"        env.pop('PYTHONEXECUTABLE', None)\n"
        b"        env.pop('__PYVENV_LAUNCHER__', None)\n"
    )
    result = source.replace(boundary + next_line, boundary + clean + next_line)
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_child_executable_identity(source, helper):
    """Extend only the child exception projection and the receiving sidecar's finite schema."""
    child = b'def _native_report_child(root, message_path, target, expected_binding=None, expected_closure=None):'
    guard = (b"    _native_need(Path(sys.executable).resolve() == Path(binding['python']).resolve(),\n"
             b"        'INTERPRETER', 'REPORT_EXECUTABLE_BINDING')\n")
    project = (b"        failure = _native_failure(exc, 'CHILD_PRE_SEND_OR_CUSTODY')\n"
               b"        failure['native_send_attempted'] = None\n")
    record = b"    _native_need(type(failure) is dict and set(failure)=={'schema','stage','predicate','exception_class',"
    for anchor in (child, guard, project, record):
        need(source.count(anchor) == 1, 'EXACT_CHILD_EXECUTABLE_DIAGNOSTIC')
    result = source.replace(child, helper.rstrip() + b'\n\n\n' + child)
    result = result.replace(guard, b"    _report_require_executable(binding['python'], sys.executable)\n")
    result = result.replace(project, b"        failure = _report_child_first_failure(exc)\n")
    result = result.replace(record,
        b"    _native_need(type(failure) is dict and _report_valid_executable_identity(failure)\n"
        b"        and set(failure) - {'executable_identity'} == {'schema','stage','predicate','exception_class',")
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_service_sender_import(source, sender):
    """Bind the installed parent resolver and child hooks to the same SDK module."""
    def locate(tree, name, reason):
        matches = [node for node in tree.body
                   if isinstance(node, ast.FunctionDef) and node.name == name]
        need(len(matches) == 1, reason)
        return matches[0]

    tree = ast.parse(source)
    old = locate(tree, '_native_sender_symbols', 'EXACT_SERVICE_SENDER_SYMBOLS')
    new = locate(ast.parse(sender), '_native_sender_symbols', 'EXACT_SERVICE_SENDER_SYMBOLS')
    need(ast.dump(old.args, include_attributes=False) == ast.dump(new.args, include_attributes=False),
         'SERVICE_SENDER_SYMBOL_SIGNATURE')
    child = locate(tree, '_native_report_child_impl', 'EXACT_SERVICE_SENDER_CHILD')
    legacy_import = b'    import tools.send_message_tool as tool\n'
    lines, incoming = source.splitlines(keepends=True), sender.splitlines(keepends=True)
    imports = [node for node in child.body if isinstance(node, ast.Import)
               and lines[node.lineno-1:node.end_lineno] == [legacy_import]]
    need(len(imports) == 1, 'EXACT_SERVICE_SENDER_CHILD_IMPORT')
    hook = imports[0]
    lines[hook.lineno-1:hook.end_lineno] = [b"    tool = symbols['sender_module']\n"]
    lines[old.lineno-1:old.end_lineno] = incoming[new.lineno-1:new.end_lineno]
    result = b''.join(lines)
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_publication_retirement(operating, dimensions):
    """Remove the retired publisher dependency from the actual frozen report."""
    old = b'    from mission_live_facts import MISSION, strict_pairs\n'
    new = (b"    MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'\n"
           b'    def strict_pairs(pairs):\n        out={}\n        for k,v in pairs:\n'
           b"            if k in out:raise ValueError('DUPLICATE_KEY')\n"
           b'            out[k]=v\n        return out\n')
    need(dimensions.count(old) == 1, 'EXACT_PUBLICATION_DEPENDENCY')
    dimensions = dimensions.replace(old, new, 1)
    tree = ast.parse(operating)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name == '_publication_status_line']
    need(len(nodes) == 1 and not any(isinstance(n, ast.Name)
         and n.id == '_publication_status_line' for n in ast.walk(tree)), 'UNUSED_PUBLICATION_STATUS')
    lines = operating.splitlines(keepends=True)
    del lines[nodes[0].lineno-1:nodes[0].end_lineno]
    operating = b''.join(lines)
    compile(operating, 'operating_report.py', 'exec')
    compile(dimensions, 'reporting_dimensions.py', 'exec')
    return operating, dimensions


def compose_retirement_reader(addon, source, *, replace_existing=False):
    """Bind the canonical read-only retirement proof, without backup entry code."""
    addon_tree=ast.parse(addon)
    readers=[n for n in addon_tree.body if isinstance(n,ast.FunctionDef)
             and n.name=='_owner_retired_money_missing']
    need(len(readers)==1,'RETIREMENT_READER_CALLER')
    pins=[n for n in ast.walk(readers[0])if isinstance(n,ast.Dict)
          and {k.value for k in n.keys if isinstance(k,ast.Constant)}=={'bytes','sha256'}]
    need(len(pins)==1,'RETIREMENT_READER_CALLER_PIN')
    expected_pin = ast.get_source_segment(addon.decode(), pins[0]).encode()
    lines = addon.splitlines(keepends=True)
    caller_pin = pins[0]
    start = sum(map(len, lines[:caller_pin.lineno-1])) + caller_pin.col_offset
    end = sum(map(len, lines[:caller_pin.end_lineno-1])) + caller_pin.end_col_offset
    need(addon[start:end] == expected_pin, 'RETIREMENT_READER_CALLER_PIN')
    addon = addon[:start] + repr(pin(source)).encode() + addon[end:]
    names = ('Refusal', 'need', 'sha', 'wire', 'decode', 'hexval', 'ident',
             'physical', 'read_file', 'hub_empty_native_journal_bytes',
             'hub_empty_native_journal', 'hub_retirement_proof',
             'hub_unloaded_binding', 'hub_retired_missing')
    tree = ast.parse(source)
    selected = {n.name: n for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names}
    need(len(selected) == len(names), 'COMPLETE_RETIREMENT_READER')
    limits = [n for n in tree.body if isinstance(n, ast.Assign) and
              any(isinstance(t, ast.Name) and t.id in ('HUB_LIMITS','LIMITS') for t in n.targets)]
    need({t.id for n in limits for t in n.targets if isinstance(t,ast.Name)}=={'HUB_LIMITS','LIMITS'}, 'RETIREMENT_READ_LIMITS')
    # Keep the original definitions intact in a private lexical namespace.
    # No top-level backup/capture/transport code is selected or imported.
    body = ('from pathlib import Path\nimport base64, contextlib, hashlib, json, os, re, sqlite3, stat\n' +
            '\n'.join(ast.get_source_segment(source.decode(),n)for n in limits) + '\n\n' +
            '\n\n'.join(ast.get_source_segment(source.decode(), selected[n]) for n in names) +
            '\nreturn hub_retired_missing\n')
    factory = ('def _owner_bound_retirement_reader():\n' + textwrap.indent(body, '    ') +
               '\n_owner_retired_missing_reader = _owner_bound_retirement_reader()\n' +
               '_owner_retirement_reader_pin = ' + repr(pin(source)) + '\n\n')
    marker = b'def _owner_retired_money_missing('
    need(addon.count(marker) == 1, 'RETIREMENT_ADDON_SEAM')
    if replace_existing:
        nodes = ast.parse(addon).body
        names = ('_owner_bound_retirement_reader', '_owner_retired_missing_reader',
                 '_owner_retirement_reader_pin', '_owner_retired_money_missing')
        positions = []
        for name in names:
            matches = [i for i, node in enumerate(nodes)
                       if isinstance(node, ast.FunctionDef) and node.name == name
                       or isinstance(node, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)]
            need(len(matches) == 1, 'EXACT_EXISTING_RETIREMENT_READER')
            positions.append(matches[0])
        need(positions == list(range(positions[0], positions[0] + len(names))),
             'EXISTING_RETIREMENT_READER_BOUNDARY')
        previous_pin = nodes[positions[2]]
        need(isinstance(previous_pin, ast.Assign) and
             ast.literal_eval(previous_pin.value) == ast.literal_eval(caller_pin),
             'EXISTING_RETIREMENT_READER_PIN')
        first, last = nodes[positions[0]], nodes[positions[2]]
        lines = addon.splitlines(keepends=True)
        result = b''.join(lines[:first.lineno-1] + [factory.rstrip().encode() + b'\n'] +
                          lines[last.end_lineno:])
    else:
        need(b'def _owner_bound_retirement_reader(' not in addon, 'RETIREMENT_ADDON_SEAM')
        result = addon.replace(marker, factory.encode() + marker, 1)
    compile(result, 'retirement_current_addon', 'exec')
    return result


def compose_automatic_correction(source, helper):
    """Change only the automatic comparison; never rewrite request identities."""
    nodes = [n for n in ast.parse(helper).body if isinstance(n, ast.FunctionDef)]
    need(len(nodes) == 1 and nodes[0].name == '_automatic_closed_fact_change',
         'AUTOMATIC_CORRECTION_HELPER')
    marker = b'def generate(root, '
    need(source.count(marker) == 1 and b'def _automatic_closed_fact_change(' not in source,
         'AUTOMATIC_CORRECTION_SEAM')
    result = source.replace(marker, ast.get_source_segment(helper.decode(), nodes[0]).encode() +
                            b'\n\n\n' + marker, 1)
    for old, new in (
        (b'if if_changed and ready and closed_fact_identity(report) == closed_fact_identity(ready[0]):',
         b'if if_changed and ready and not _automatic_closed_fact_change(report, ready[0]):'),
        (b'if ready and closed_fact_identity(report) != closed_fact_identity(ready[0]):',
         b'if ready and _automatic_closed_fact_change(report, ready[0]):')):
        need(result.count(old) == 1, 'EXACT_AUTOMATIC_CORRECTION_CALLER')
        result = result.replace(old, new, 1)
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_account_readout(snapshot, projection, collector, *, replace_existing=False):
    if replace_existing:
        seam = b'\n\n_account_report_source = '
        need(snapshot.count(seam) == 1, 'EXACT_INSTALLED_ACCOUNT_PROJECTION')
        snapshot, _, previous = snapshot.partition(seam)
        need(b'def preserve_sealed_account_readout(' in previous, 'ACCOUNT_REVISION_PRESERVATION')
    tree = ast.parse(snapshot)
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    need({'_owner_scale_markdown', 'collect_research_operating_v1'} <= names
         and b'_account_previous_collect' not in snapshot, 'ACCOUNT_REPORT_PREIMAGE')
    need(len(collector) <= 16_384 and len(projection) <= 16_384, 'ACCOUNT_REPORT_SOURCE_BOUND')
    compile(collector, 'account_report_source.py', 'exec')
    result = (snapshot + b'\n\n_account_report_source = ' + repr(collector.decode()).encode()
              + b'\n\n' + projection)
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_wallet_overview(snapshot, projection, sources):
    names = {node.name for node in ast.parse(snapshot).body if isinstance(node, ast.FunctionDef)}
    need({'_account_window_readout', '_attach_account_readout', '_owner_scale_markdown'} <= names
         and b'_daily_wallet_sources' not in snapshot, 'WALLET_OVERVIEW_PREIMAGE')
    need(set(sources) == set(WALLET_SOURCES), 'WALLET_OVERVIEW_SOURCE_SET')
    for name in WALLET_SOURCES:
        compile(sources[name], name, 'exec')
    bodies = {name: sources[name] for name in WALLET_SOURCES}
    result = snapshot + b'\n\n_daily_wallet_sources = ' + repr(bodies).encode() + b'\n\n' + projection
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_wallet_pair(snapshot, projection, previous_pin):
    seam = b'\n\n_wallet_previous_window_readout = '
    prefix, found, tail = snapshot.rpartition(seam)
    need(found and snapshot.count(seam) == 1 and prefix.count(b'\n\n_daily_wallet_sources = ') == 1,
         'WALLET_PAIR_EXACT_PROJECTION')
    previous = seam.removeprefix(b'\n\n') + tail
    need(pin(previous) == previous_pin, 'WALLET_PAIR_PREVIOUS_PROJECTION_PIN')
    result = prefix + b'\n\n' + projection
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_account_revision(operating):
    generate = [n for n in ast.parse(operating).body
                if isinstance(n, ast.FunctionDef) and n.name == 'generate']
    marker = b'        snapshot = collector(root, window_end=end, observed_at=now,**inputs)\n'
    need(len(generate) == 1 and operating.count(marker) == 1
         and marker.strip().decode() in ast.get_source_segment(operating.decode(), generate[0]),
         'ACCOUNT_REVISION_SEAM')
    result = operating.replace(marker, marker +
        b'        if ready:\n'
        b'            from reporting_snapshot import preserve_sealed_account_readout\n'
        b'            preserve_sealed_account_readout(snapshot, ready[0])\n', 1)
    compile(result, 'operating_report.py', 'exec')
    return result


def compose_owner_money_sql_budget(snapshot, addon):
    """Install only the LIVE daily money reader and its SQL clock."""
    helper = '_OwnerMoneyConsumer'
    reader = '_owner_daily_money'

    def one(tree, kind, name):
        nodes = [node for node in tree.body if isinstance(node, kind) and node.name == name]
        need(len(nodes) == 1, 'EXACT_OWNER_MONEY_SQL_BUDGET_SOURCE')
        return nodes[0]

    previous = ast.parse(snapshot)
    incoming = ast.parse(addon)
    need(not any(isinstance(node, ast.ClassDef) and node.name == helper for node in previous.body),
         'OWNER_MONEY_SQL_BUDGET_ALREADY_PRESENT')
    old = one(previous, ast.FunctionDef, reader)
    new = one(incoming, ast.FunctionDef, reader)
    clock = one(incoming, ast.ClassDef, helper)
    lines = addon.splitlines(keepends=True)
    block = b''.join(lines[clock.lineno-1:clock.end_lineno] + [b'\n\n'] +
                     lines[new.lineno-1:new.end_lineno])
    lines = snapshot.splitlines(keepends=True)
    result = b''.join(lines[:old.lineno-1] + [block] + lines[old.end_lineno:])
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_owner_scale(snapshot, addon):
    """Replace only the current daily renderer, retaining installed collectors."""
    def renderer(raw):
        mark = b'# New collections only. Frozen reports lacking this marker keep their old renderer.'
        need(raw.count(mark) == 1, 'CURRENT_ADDON_BOUNDARY')
        first = raw[:raw.index(mark)].count(b'\n') + 1
        functions = [node for node in ast.parse(raw).body if isinstance(node, ast.FunctionDef)
                     and node.lineno >= first]
        end = next((node.lineno for node in functions if node.name == 'render_research_operating_v1'), None)
        need(end is not None, 'CURRENT_ADDON_END')
        matches = [node for node in functions if node.name == '_owner_scale_markdown' and node.lineno < end]
        need(len(matches) == 1, 'EXACT_OWNER_SCALE_RENDERER')
        return matches[0]

    old, new = renderer(snapshot), renderer(addon)
    lines, incoming = snapshot.splitlines(keepends=True), addon.splitlines(keepends=True)
    lines[old.lineno-1:old.end_lineno] = incoming[new.lineno-1:new.end_lineno]
    result = b''.join(lines)
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def compose_current_daily_summary(snapshot, source):
    tree = ast.parse(snapshot)
    functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    need({'collect_research_operating_v1', 'project_research_operating_v1', '_current_capacity',
          '_owner_scale_markdown', '_ri_count', '_ri_dump', '_ri_json', '_ri_time', '_ri_z', '_ri_readonly'} <= functions,
         'CURRENT_SUMMARY_BASE_HELPERS_REQUIRED')
    need(b'_account_previous_render' in snapshot, 'CURRENT_SUMMARY_ACCOUNT_PREIMAGE')
    if b'_summary_previous_collect' in snapshot:
        # Only the known previously shipped block, or these same new bytes,
        # may be replaced. Main still supplies the actual five-source closure.
        starts = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                  and node.name in ('_current_signed_summary', '_current_queue_wait')]
        need(len([node for node in starts if node.name == '_current_signed_summary']) == 1,
             'CURRENT_SUMMARY_BLOCK_AMBIGUOUS')
        first = min(node.lineno for node in starts)
        renderers = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == '_owner_scale_markdown' and node.lineno > first]
        need(len(renderers) == 1, 'CURRENT_SUMMARY_BLOCK_AMBIGUOUS')
        lines = snapshot.splitlines(keepends=True)
        start, end = sum(map(len, lines[:first-1])), sum(map(len, lines[:renderers[0].end_lineno]))
        previous = snapshot[start:end].rstrip(b'\n')
        if previous == source.rstrip(b'\n'):
            return snapshot
        need(hashlib.sha256(previous).hexdigest() ==
             'b015f32f0bb2fa6780b945134ddb0b684f523004f3f6e19b3e016063eac2ce42',
             'CURRENT_SUMMARY_PREVIOUS_BLOCK_UNKNOWN')
        result = snapshot[:start] + source.rstrip(b'\n') + b'\n' + snapshot[end:]
        compile(result, 'reporting_snapshot.py', 'exec')
        return result
    result = snapshot + b'\n\n' + source
    compile(result, 'reporting_snapshot.py', 'exec')
    return result


def build(captured, addon, shim, manifest, *, result_reader=None, sender=None,
          retirement_reader=None, automatic_correction=None, account_projection=None,
          account_source=None, current_summary=None, wallet_projection=None, wallet_sources=None,
          development_registry_reader=None, child_identity=None):
    need(set(captured) == set(manifest['external_five']), 'COMPLETE_EXTERNAL_FIVE_REQUIRED')
    need({n: pin(b) for n, b in captured.items()} == manifest['external_five'], 'EXTERNAL_FIVE_PIN')
    need(pin(addon) == manifest['git_inputs']['addon']['pin'], 'ADDON_PIN')
    need(pin(shim) == manifest['external_entry_shim'], 'ENTRY_SHIM_PIN')
    update = manifest.get('source_update', 'capacity')
    need(update in ('capacity', 'current_view', 'pm_link_identity_v1', 'service_sender',
                    'service_sender_import_v1', 'service_sender_binding_diagnostics_v1', 'service_sender_child_environment_v1',
                    'child_executable_identity_v1',
                    'publication_retirement', 'account_readout_v1', 'account_sample_comparison_v1',
                    'owner_scale_v1', 'current_daily_summary_v1', 'retirement_reader_v2', 'owner_money_sql_budget_v1',
                    'wallet_overview_v1', 'wallet_pair_v1', 'development_registry_paths_v1'), 'UNSUPPORTED_SOURCE_UPDATE')
    operating = captured['operating_report.py']
    dimensions = captured['reporting_dimensions.py']
    for name, body, path in (
            ('retirement_reader', retirement_reader, 'producer/macos_backup_v1.py'),
            ('automatic_correction', automatic_correction,
             'tools/report_sources/r55_automatic_correction.Source.py')):
        ref = manifest['git_inputs'].get(name)
        if ref is not None:
            supported = update == 'current_view' or name == 'retirement_reader' and update == 'retirement_reader_v2'
            need(supported and ref.get('path') == path and body is not None
                 and pin(body) == ref['pin'], name.upper() + '_SOURCE_PIN')
            if name == 'retirement_reader' and update == 'current_view':
                addon = compose_retirement_reader(addon, body)
            elif name == 'automatic_correction':
                operating = compose_automatic_correction(operating, body)
                need(pin(operating) == manifest['outputs']['operating_report'],
                     'FIXED_AUTOMATIC_CORRECTION_OUTPUT_PIN')
    if update == 'development_registry_paths_v1':
        registry = manifest['git_inputs'].get('development_registry_reader')
        need(isinstance(registry, dict) and registry.get('path') == 'runtime/hub/reporting_snapshot.py'
             and development_registry_reader is not None and pin(development_registry_reader) == registry.get('pin'),
             'DEVELOPMENT_REGISTRY_READER_PIN')
        snapshot = compose_development_registry_reader(captured['reporting_snapshot.py'], development_registry_reader)
    elif update == 'retirement_reader_v2':
        need('retirement_reader' in manifest['git_inputs'], 'RETIREMENT_READER_SOURCE_PIN')
        snapshot = compose_retirement_reader(captured['reporting_snapshot.py'], retirement_reader, replace_existing=True)
    elif update in ('account_readout_v1', 'account_sample_comparison_v1'):
        for key, path, raw in (('account_projection', ACCOUNT_READOUT, account_projection),
                               ('account_source', ACCOUNT_SOURCE, account_source)):
            ref = manifest['git_inputs'][key]
            need(raw is not None and ref['path'] == path.relative_to(ROOT).as_posix()
                 and ref['pin'] == pin(raw), 'ACCOUNT_REPORT_INPUT_PIN')
        replace_existing = update == 'account_sample_comparison_v1'
        snapshot = compose_account_readout(captured['reporting_snapshot.py'], account_projection, account_source,
                                           replace_existing=replace_existing)
        if not replace_existing:
            operating = compose_account_revision(operating)
        need(pin(operating) == manifest['outputs']['operating_report'], 'FIXED_ACCOUNT_REVISION_OUTPUT_PIN')
    elif update == 'current_daily_summary_v1':
        ref = manifest['git_inputs']['current_summary']
        need(current_summary is not None and ref['path'] == CURRENT_SUMMARY.relative_to(ROOT).as_posix()
             and pin(current_summary) == ref['pin'], 'CURRENT_SUMMARY_SOURCE_PIN')
        snapshot = compose_current_daily_summary(captured['reporting_snapshot.py'], current_summary)
    elif update == 'owner_money_sql_budget_v1':
        snapshot = compose_owner_money_sql_budget(captured['reporting_snapshot.py'], addon)
    elif update == 'wallet_pair_v1':
        ref = manifest['git_inputs']['wallet_projection']
        need(wallet_projection is not None and ref['path'] == WALLET_OVERVIEW.relative_to(ROOT).as_posix()
             and ref['pin'] == pin(wallet_projection), 'WALLET_PAIR_PROJECTION_PIN')
        snapshot = compose_wallet_pair(captured['reporting_snapshot.py'], wallet_projection,
                                       manifest['previous_wallet_projection'])
    elif update == 'wallet_overview_v1':
        ref = manifest['git_inputs']['wallet_projection']
        need(wallet_projection is not None and ref['path'] == WALLET_OVERVIEW.relative_to(ROOT).as_posix()
             and ref['pin'] == pin(wallet_projection), 'WALLET_OVERVIEW_PROJECTION_PIN')
        need(wallet_sources is not None and {name: pin(body) for name, body in wallet_sources.items()}
             == manifest['git_inputs']['wallet_sources'], 'WALLET_OVERVIEW_SOURCE_PIN')
        snapshot = compose_wallet_overview(captured['reporting_snapshot.py'], wallet_projection, wallet_sources)
    elif update == 'owner_scale_v1':
        snapshot = compose_owner_scale(captured['reporting_snapshot.py'], addon)
    elif update == 'publication_retirement':
        operating, dimensions = compose_publication_retirement(operating, dimensions)
        need(pin(operating) == manifest['outputs']['operating_report']
             and pin(dimensions) == manifest['outputs']['dimensions'], 'FIXED_PUBLICATION_OUTPUT_PIN')
        snapshot = captured['reporting_snapshot.py']
    elif update in ('service_sender', 'service_sender_import_v1'):
        ref = manifest['git_inputs']['sender']
        need(sender is not None and pin(sender) == ref['pin'], 'SENDER_SOURCE_PIN')
        if update == 'service_sender':
            operating = compose_service_sender(operating, sender)
        else:
            need(ref.get('path') == SENDER.relative_to(ROOT).as_posix(), 'SENDER_SOURCE_PATH')
            operating = compose_service_sender_import(operating, sender)
            if 'sender_sdk_rebind' in manifest:
                need(manifest['sender_sdk_rebind'] is True, 'SENDER_SDK_REBIND_FLAG')
                operating = compose_service_sender(operating, sender, sdk_only=True)
        need(pin(operating) == manifest['outputs']['operating_report'], 'FIXED_OPERATING_OUTPUT_PIN')
        snapshot = captured['reporting_snapshot.py']
    elif update == 'child_executable_identity_v1':
        ref = manifest['git_inputs']['child_identity']
        need(ref.get('path') == CHILD_IDENTITY.relative_to(ROOT).as_posix() and child_identity is not None
             and pin(child_identity) == ref['pin'], 'CHILD_EXECUTABLE_SOURCE_PIN')
        operating = compose_child_executable_identity(operating, child_identity)
        need(pin(operating) == manifest['outputs']['operating_report'], 'FIXED_OPERATING_OUTPUT_PIN')
        snapshot = captured['reporting_snapshot.py']
    elif update in ('service_sender_binding_diagnostics_v1', 'service_sender_child_environment_v1'):
        if update == 'service_sender_child_environment_v1':
            operating = compose_service_sender_child_environment(operating)
        else:
            operating = compose_service_sender_binding_diagnostics(operating)
        need(pin(operating) == manifest['outputs']['operating_report'], 'FIXED_OPERATING_OUTPUT_PIN')
        snapshot = captured['reporting_snapshot.py']
    elif update == 'pm_link_identity_v1':
        operating = compose_pm_link_identity(operating, manifest['pm_link_identity_update'])
        need(pin(operating) == manifest['outputs']['operating_report'], 'FIXED_OPERATING_OUTPUT_PIN')
        snapshot = captured['reporting_snapshot.py']
    else:
        snapshot = compose_snapshot(captured['reporting_snapshot.py'], addon)
    reader = manifest['git_inputs'].get('result_reader')
    if reader is not None:
        need(type(reader) is dict and reader.get('path') == 'executor/reporting_intake_v1.py'
             and update == 'current_view' and result_reader is not None
             and pin(result_reader) == reader['pin'], 'RESULT_READER_PIN')
        snapshot = compose_result_reader(snapshot, result_reader,
            instruction_budget=reader.get('instruction_budget') is True)
    if manifest.get('current_source_scopes') is True:
        need(update == 'current_view', 'SOURCE_SCOPE_UPDATE_MODE')
        snapshot = compose_source_scopes(snapshot)
    if manifest.get('retire_paired_recomputation') is True:
        need(update == 'current_view', 'PAIRED_RETIREMENT_UPDATE_MODE')
        snapshot = compose_paired_retirement(snapshot)
    need(pin(snapshot) == manifest['outputs']['snapshot'], 'FIXED_SNAPSHOT_OUTPUT_PIN')
    tree = ast.parse(shim); constants = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            if n.targets[0].id in ('_SPEC_ID', '_SPEC'):
                need(n.targets[0].id not in constants, 'ENTRY_DUPLICATE_SPEC_CONSTANT')
                constants[n.targets[0].id] = ast.literal_eval(n.value)
    need(set(constants) == {'_SPEC_ID', '_SPEC'}, 'ENTRY_SPEC_CONSTANTS')
    spec = constants['_SPEC']
    need(pin(encoded(spec))['sha256'] == constants['_SPEC_ID'] == manifest['external_spec_id'], 'EXTERNAL_SPEC_BINDING')
    expected = {n: {'sha256': p['sha256'], 'size_bytes': p['bytes']} for n, p in manifest['external_five'].items()}
    need(spec['new'] == expected, 'EXTERNAL_SPEC_FIVE_BINDING')
    spec['old'] = copy.deepcopy(spec['new'])
    spec['new']['operating_report.py'] = {'size_bytes': len(operating), 'sha256': pin(operating)['sha256']}
    spec['new']['reporting_dimensions.py'] = {'size_bytes': len(dimensions), 'sha256': pin(dimensions)['sha256']}
    spec['new']['reporting_snapshot.py'] = {'size_bytes': len(snapshot), 'sha256': pin(snapshot)['sha256']}
    spec_raw = encoded(spec); spec_id = pin(spec_raw)['sha256']
    need(spec_id == manifest['outputs']['spec']['sha256'], 'FIXED_SPEC_OUTPUT_PIN')
    lines = shim.decode().splitlines(True)
    need(lines[0].startswith('_SPEC_ID = ') and lines[1].startswith('_SPEC = '), 'EXACT_ENTRY_CONSTANT_LOCATION')
    lines[:2] = ['_SPEC_ID = ' + repr(spec_id) + '\n', '_SPEC = ' + repr(spec) + '\n']
    entry = ''.join(lines).encode(); compile(entry, 'operating_report.py', 'exec')
    active = encoded({'generation': 'new', 'schema': 'quant-fabric/report-closure-pointer/1', 'spec_id': spec_id})
    for raw, key in ((entry, 'entry'), (spec_raw, 'spec'), (active, 'active')):
        need(pin(raw) == manifest['outputs'][key], 'FIXED_' + key.upper() + '_OUTPUT_PIN')
    result = {'entry/operating_report.py': entry, 'SPEC.json': spec_raw, 'ACTIVE.json': active}
    for name, raw in captured.items():
        result['generations/old/' + name] = raw
        result['generations/new/' + name] = (snapshot if name == 'reporting_snapshot.py' else
                                           operating if name == 'operating_report.py' else
                                           dimensions if name == 'reporting_dimensions.py' else raw)
    return result


def physical_read(path):
    path = Path(path).absolute()
    need(path.resolve(strict=True) == path and path.is_file() and not path.is_symlink(), 'PHYSICAL_INPUT_REQUIRED')
    return path.read_bytes()


def scheduled_pm_dependency(source):
    """Describe the pinned sleeping consumer; process absence cannot retire it.

    Build receipt only: this neither runs the SDK nor installs a deletion gate.
    Unknown or inconsistent bindings never constitute evidence of no consumer.
    """
    values = {}
    names = {'_REPORT_NATIVE_BINDING', '_REPORT_PM_STATE_LINK_BINDING'}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in names:
                if name in values:
                    return {'status': 'UNKNOWN', 'reason': 'DUPLICATE_BINDING', 'process_absence_clears': False}
                try:
                    values[name] = ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    return {'status': 'UNKNOWN', 'reason': 'NON_LITERAL_BINDING', 'process_absence_clears': False}
    native = values.get('_REPORT_NATIVE_BINDING', {})
    state = values.get('_REPORT_PM_STATE_LINK_BINDING', {})
    if not isinstance(native, dict) or not isinstance(state, dict):
        return {'status': 'UNKNOWN', 'reason': 'BINDING_TYPE', 'process_absence_clears': False}
    if native.get('schema') == 'report_native_service_sdk_binding_v2':
        return {'status': 'HOLD_SCHEDULED_CURRENT_SERVICE_SDK', 'job_id': native.get('job_id'),
                'sdk_root': native.get('sdk_root'), 'python': native.get('python'),
                'process_absence_clears': False}
    sdk, job = native.get('sdk_root'), native.get('job_id')
    logical, physical = state.get('logical_state'), state.get('physical_state')
    if not all(isinstance(v, str) and v for v in (sdk, job, logical, physical)):
        return {'status': 'UNKNOWN', 'reason': 'INCOMPLETE_SCHEDULED_BINDING', 'process_absence_clears': False}
    key = hashlib.sha256(sdk.encode()).hexdigest()[:16]
    if Path(logical).name != key or Path(physical).name != key:
        return {'status': 'UNKNOWN', 'reason': 'DERIVED_STATE_MISMATCH', 'process_absence_clears': False}
    return {'status': 'HOLD_SCHEDULED_CONSUMER', 'job_id': job, 'sdk_root': sdk,
            'derived_install_key': key, 'logical_state': logical, 'physical_state': physical,
            'process_absence_clears': False,
            'scope': 'Pinned source dependency, not current schedule enabled state or complete inventory'}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--captured', required=True, type=Path)
    ap.add_argument('--entry-shim', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    args = ap.parse_args(argv)
    manifest = json.loads(physical_read(MANIFEST))
    captured = {n: physical_read(args.captured / n) for n in manifest['external_five']}
    reader = manifest['git_inputs'].get('result_reader')
    account = manifest.get('source_update') in ('account_readout_v1', 'account_sample_comparison_v1')
    wallet = manifest.get('source_update') in ('wallet_overview_v1', 'wallet_pair_v1')
    result = build(captured, physical_read(ADDON), physical_read(args.entry_shim), manifest,
                   result_reader=physical_read(ROOT / 'executor/reporting_intake_v1.py') if reader else None,
                   retirement_reader=physical_read(RETIREMENT_READER) if 'retirement_reader' in manifest['git_inputs'] else None,
                   automatic_correction=physical_read(AUTOMATIC_CORRECTION) if 'automatic_correction' in manifest['git_inputs'] else None,
                   child_identity=physical_read(CHILD_IDENTITY)
                       if manifest.get('source_update') == 'child_executable_identity_v1' else None,
                   sender=physical_read(SENDER)
                       if manifest.get('source_update') in ('service_sender', 'service_sender_import_v1') else None,
                   account_projection=physical_read(ACCOUNT_READOUT) if account else None,
                   account_source=physical_read(ACCOUNT_SOURCE) if account else None,
                   wallet_projection=physical_read(WALLET_OVERVIEW) if wallet else None,
                   wallet_sources={name: physical_read(ROOT / name) for name in WALLET_SOURCES}
                       if manifest.get('source_update') == 'wallet_overview_v1' else None,
                   current_summary=physical_read(CURRENT_SUMMARY)
                       if manifest.get('source_update') == 'current_daily_summary_v1' else None,
                   development_registry_reader=physical_read(ROOT / 'runtime/hub/reporting_snapshot.py')
                       if manifest.get('source_update') == 'development_registry_paths_v1' else None)
    receipt = {'schema': 'qf.current-report-fixed-build.v1', 'external_dependency_state': manifest['external_dependency_state'],
        'external_five': manifest['external_five'], 'outputs': {n: pin(b) for n, b in result.items()},
        'provider_sender_job_unchanged': manifest.get('source_update') != 'pm_link_identity_v1',
        'sender_pm_identity_changed': manifest.get('source_update') == 'pm_link_identity_v1',
        'sender_import_changed': manifest.get('source_update') == 'service_sender_import_v1',
        'sender_sdk_changed': manifest.get('source_update') == 'service_sender_import_v1'
                              and manifest.get('sender_sdk_rebind') is True,
        'scheduled_pm_dependency': scheduled_pm_dependency(result['generations/new/operating_report.py']),
        'Root_service_or_sender_calls': 0,
        'field_adoption_or_natural_daily': 'NOT_CLAIMED'}
    result['BUILD_RECEIPT.json'] = encoded(receipt)
    output = args.out.absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists(), 'NEW_PHYSICAL_OUTPUT_REQUIRED')
    output.mkdir(mode=0o700)
    for name, raw in result.items():
        path = output / name; path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return receipt


if __name__ == '__main__':
    print(json.dumps(main(), sort_keys=True))
