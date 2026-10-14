"""Exactly one dispatch import changes; all other Worker bytes stay exact."""
import ast
import hashlib

OLD = 'qf_d_finite_positive_operational_config_v5'
NEW = 'qf_d_finite_positive_operational_config_v6'


def assemble(raw, expected_sha256):
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('diagnostic_delta:PREIMAGE_CHANGED')
    tree = ast.parse(raw)
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker'), None)
    if cls is None:
        raise ValueError('diagnostic_delta:WORKER_CLASS_ABSENT')
    matches = [(fn, node) for fn in cls.body if isinstance(fn, ast.FunctionDef)
        for node in ast.walk(fn) if isinstance(node, ast.Import)
        and any(a.name == OLD for a in node.names)]
    if len(matches) != 1 or matches[0][0].name != 'execute_task':
        raise ValueError('diagnostic_delta:EXACT_DISPATCH_IMPORT_REQUIRED')
    node = matches[0][1]
    if node.lineno != node.end_lineno or len(node.names) != 1:
        raise ValueError('diagnostic_delta:SINGLE_LINE_IMPORT_REQUIRED')
    lines = raw.splitlines(keepends=True)
    line = lines[node.lineno - 1]
    if line.count(OLD.encode()) != 1 or NEW.encode() in raw:
        raise ValueError('diagnostic_delta:REPLAY_OR_IMPORT_SHAPE_CHANGED')
    lines[node.lineno - 1] = line.replace(OLD.encode(), NEW.encode(), 1)
    result = b''.join(lines)
    if result.replace(NEW.encode(), OLD.encode(), 1) != raw:
        raise ValueError('diagnostic_delta:UNRELATED_BYTES_CHANGED')
    compile(result, '<unexecuted-worker>', 'exec', dont_inherit=True)
    return result
