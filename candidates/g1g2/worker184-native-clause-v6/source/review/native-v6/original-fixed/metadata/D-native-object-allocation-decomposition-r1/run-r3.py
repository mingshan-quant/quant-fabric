"""Fixed original native function bodies; bottom query/DLL/volume fixtures only.

No Windows, child, native filesystem or runtime-source edits. This verifies the
ordered diagnostic split, not the actual reason for Main's 183 failure.
"""
import ast
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
import hashlib
import io
import itertools
import json
import os
from pathlib import Path, PureWindowsPath
import struct
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / 'source-snapshot-r3'
MANIFEST = json.loads((SNAPSHOT / 'MANIFEST.json').read_text())
for row in MANIFEST['files']:
    raw = (SNAPSHOT / row['path']).read_bytes()
    if len(raw) != row['size_bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
        raise ValueError('fixed_original_native_source_CHANGED')

V5 = 'candidate/runtime/d_claimed_shared_preserving_r5/qf_d_project_native_pages_diagnostic_v5.py'
V6 = 'candidate/runtime/d_claimed_shared_preserving_r6/qf_d_project_native_pages_diagnostic_v6.py'
SAMPLER = 'inputs/worker174-d/runtime/qf_d_storage/sampler.py'
PAGES = 'inputs/worker174-d/runtime/qf_d_native_pages.py'
CONSUMER = 'inputs/worker174-d/runtime/qf_d_storage/consumer.py'
ALLOCATION = 'candidate/worker/qf_d_project_allocation.py'


def tree(relative):
    return ast.parse((SNAPSHOT / relative).read_bytes(), filename=str(SNAPSHOT / relative))


def execute_nodes(relative, names, namespace):
    nodes = [node for node in tree(relative).body
             if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    if {node.name for node in nodes} != set(names):
        raise ValueError('actual_source_named_body_missing')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SNAPSHOT / relative), 'exec'), namespace)


common = {'ctypes': ctypes, 'w': w, 'contextmanager': contextmanager,
          'os': os, 'time': time, 'struct': struct, 'hashlib': hashlib,
          'PureWindowsPath': PureWindowsPath}
execute_nodes(CONSUMER, {'require'}, common)
common['c'] = SimpleNamespace(require=common['require'])
execute_nodes(SAMPLER, {'reject_named_streams', 'WindowsHandles'}, common)
execute_nodes(ALLOCATION, {'need', 'directory_stream_upper_bound'}, common)
common['MAX_NAMES'] = 4096
execute_nodes(PAGES, {'Native'}, common)
OriginalNative = common['Native']
WindowsHandles = common['WindowsHandles']
require = common['require']


def diagnostic_namespace(relative):
    namespace = dict(common, OriginalNative=OriginalNative,
                     DIRECTORY_STREAM_SCHEMA='held_directory_stream_enumeration_v1',
                     ERROR_HANDLE_EOF=38, ERRORS={5: 'ACCESS_DENIED', 6: 'INVALID_HANDLE',
                         50: 'NOT_SUPPORTED', 87: 'INVALID_PARAMETER',
                         122: 'BUFFER_INSUFFICIENT', 234: 'BUFFER_MORE_DATA'},
                     PREFIX='readonly_native_directory_stream_')
    names = {'directory_stream_query', 'Native'}
    if relative == V6:
        names.add('object_allocation_guard')
    execute_nodes(relative, names, namespace)
    return namespace


old = diagnostic_namespace(V5)
new = diagnostic_namespace(V6)
# Execute the exact old require(expression) node, not a handwritten predicate.
directory = next(node for node in tree(V5).body
                 if isinstance(node, ast.ClassDef) and node.name == 'Native')
predicate = next(node for node in ast.walk(directory)
                 if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                 and len(node.value.args) > 1 and isinstance(node.value.args[1], ast.Constant)
                 and node.value.args[1].value == 'native_object_allocation_or_alias')
function = ast.FunctionDef(name='original_guard', args=ast.arguments(
    posonlyargs=[], args=[ast.arg(arg='info')], kwonlyargs=[], kw_defaults=[], defaults=[]),
    body=[predicate], decorator_list=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
             str(SNAPSHOT / V5), 'exec'), old)


def outcome(function, value):
    try:
        function(value)
    except Exception as error:
        return type(error).__name__, str(error)
    return 'ACCEPTED', None


class BottomAPI:
    """Native query transport fixture; actual query/raw_info/info remain bodies.

    Host ctypes structure layout is not claimed to be Windows ABI validation.
    """
    def __init__(self, child):
        self.child = child
        self.calls = []
        self.closed = []
        self.error = 0

    def set_error(self, value):
        self.error = value

    def get_error(self):
        return self.error

    def values(self, handle):
        default = dict(directory=True, links=1, allocated=4096,
                       attributes=0, delete_pending=False, compressed=0,
                       volume_serial=17)
        if handle == 3:
            default.update(self.child)
        return default

    def GetFileInformationByHandleEx(self, handle, kind, pointer, size):
        self.calls.append((handle, kind))
        fields = self.values(handle)
        if kind == 7:
            if fields['directory']:
                self.error = 38
                return 0
            name = '::$DATA'.encode('utf-16-le')
            raw = struct.pack('<IIqq', 0, len(name), 0, fields['allocated']) + name
            ctypes.memmove(pointer, raw, len(raw))
            return 1
        result = pointer._obj
        if kind == 1:
            result.AllocationSize = fields['allocated']
            result.EndOfFile = 0
            result.NumberOfLinks = fields['links']
            result.DeletePending = fields['delete_pending']
            result.Directory = fields['directory']
        elif kind == 0:
            result.Attributes = fields['attributes']
            result.Write = 7
            result.Change = 8
        elif kind == 18:
            result.VolumeSerial = fields['volume_serial']
            result.FileId[:] = int(handle).to_bytes(8, 'little') + b'\x00' * 8
        elif kind == 8:
            result.Size = fields['compressed']
        else:
            raise AssertionError('fixture unexpected query kind')
        return 1

    def CloseHandle(self, handle):
        self.closed.append(handle.value if hasattr(handle, 'value') else handle)
        return 1


def native_fixture(child):
    api = BottomAPI(child)
    fs = WindowsHandles.__new__(WindowsHandles)
    fs.k = api
    fs.volume_id = 'EXPLICIT_NATIVE_VOLUME_FIXTURE'
    fs.initial = {}
    fs.initial[1] = fs.raw_info(1)
    # Only opening/enumeration/volume transport are seams, not info/query/body.
    def opened(parent, name):
        handle = 2 if parent == 1 else 3
        fs.initial[handle] = fs.raw_info(handle)
        return handle
    fs.open_volume = lambda drive: 1
    fs.volume = lambda handle: dict(filesystem='NTFS', drive_type=3)
    fs.open_child = opened
    fs.entries = lambda handle: ['fixture-child'] if handle == 2 else []
    return fs, api


def call_directory(namespace, child):
    fs, api = native_fixture(child)
    obj = namespace['Native'].__new__(namespace['Native'])
    obj.fs = fs
    obj.end = time.monotonic() + 6
    try:
        with patch.object(ctypes, 'set_last_error', api.set_error, create=True), \
             patch.object(ctypes, 'get_last_error', api.get_error, create=True):
            return obj.directory(r'D:\root'), api
    except BaseException as error:
        error.fixture_closed = api.closed
        raise


class ObjectDecomposition(unittest.TestCase):
    def test_exact_expression_matches_new_ten_codes_on_224_cases(self):
        seen = set()
        count = 0
        for directory, reparse, deleted, links, allocation in itertools.product(
                (False, True), (False, True), (False, True), (0, 1, 2, 0xffffffff),
                (-1, 0, 4096, True, None, 1.0, '0')):
            value = dict(directory=directory, reparse=reparse, delete_pending=deleted,
                         links=links, allocated_bytes=allocation)
            before = outcome(old['original_guard'], value)
            after = outcome(new['object_allocation_guard'], value)
            self.assertEqual(before[0], after[0])
            if after[0] != 'ACCEPTED':
                self.assertEqual(before[1], 'native_object_allocation_or_alias')
                seen.add(after[1])
            count += 1
        self.assertEqual(count, 224)
        self.assertEqual(len(seen), 10)
        self.assertNotEqual(outcome(new['object_allocation_guard'], dict(
            directory=False, reparse=False, links=1, allocated_bytes=True))[0], 'ACCEPTED')

    def test_new_seven_shape_unknown_codes_reject_non_native_shapes(self):
        valid = dict(directory=False, reparse=False, delete_pending=False,
                     links=1, allocated_bytes=0)
        cases = [(None, 'native_object_info_shape_UNKNOWN'),
                 ({'reparse': False, 'allocated_bytes': 0}, 'native_object_required_field_MISSING'),
                 (dict(valid, directory=1), 'native_object_directory_type_UNKNOWN'),
                 (dict(valid, reparse=0), 'native_object_reparse_type_UNKNOWN'),
                 (dict(valid, delete_pending=0), 'native_object_delete_pending_type_UNKNOWN'),
                 (dict(valid, links=True), 'native_object_NON_DIRECTORY_links_type_UNKNOWN'),
                 (dict(valid, links=-1), 'native_object_NON_DIRECTORY_links_negative_UNKNOWN')]
        for value, expected in cases:
            with self.subTest(code=expected):
                self.assertEqual(outcome(new['object_allocation_guard'], value), ('ValueError', expected))
        directory = dict(directory=True, reparse=False, allocated_bytes=0)
        self.assertEqual(outcome(old['original_guard'], directory), ('ACCEPTED', None))
        self.assertEqual(outcome(new['object_allocation_guard'], directory), ('ACCEPTED', None))

    def test_real_raw_info_types_and_compression_selection(self):
        for directory in (False, True):
            fs, api = native_fixture(dict(directory=directory, links=2, allocated=8192))
            value = fs.info(3)
            for name in ('directory', 'reparse', 'delete_pending'):
                self.assertIs(type(value[name]), bool)
            for name in ('links', 'allocated_bytes', 'logical_bytes', 'volume_serial'):
                self.assertIs(type(value[name]), int)
            self.assertEqual(value['allocated_bytes'], 8192)
            self.assertFalse(any(kind == 8 for handle, kind in api.calls if handle == 3))
        fs, api = native_fixture(dict(directory=False, attributes=0x800,
                                      allocated=8192, compressed=4096))
        self.assertEqual(fs.info(3)['allocated_bytes'], 4096)
        self.assertIn((3, 8), api.calls)

    def test_actual_directory_bodies_accept_directory_links_and_reject_file_alias(self):
        for namespace in (old, new):
            for links in (0, 2):
                value, api = call_directory(namespace, dict(directory=True, links=links, allocated=8192))
                self.assertEqual(value['allocated_bytes'], 4096)
                self.assertEqual(value['children'], [r'D:\root\fixture-child'])
                self.assertEqual(api.closed, [3, 2, 1])
            with self.assertRaises(ValueError) as caught:
                call_directory(namespace, dict(directory=False, links=2, allocated=4096))
            self.assertEqual(caught.exception.fixture_closed, [3, 2, 1])
        self.assertEqual(outcome(old['original_guard'], dict(directory=False, reparse=False,
            delete_pending=False, links=2, allocated_bytes=4096))[1], 'native_object_allocation_or_alias')
        self.assertEqual(outcome(new['object_allocation_guard'], dict(directory=False, reparse=False,
            delete_pending=False, links=2, allocated_bytes=4096))[1],
            'native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN')

    def test_actual_info_rejects_deleted_and_cross_volume_before_compound(self):
        for child, code in ((dict(delete_pending=True), 'deleted_object_rejected'),
                            (dict(volume_serial=19), 'cross_volume_rejected')):
            fs, _ = native_fixture(child)
            with self.assertRaisesRegex(ValueError, code):
                fs.info(3)
        # Negative signed allocation is not clamped by original raw_info/info.
        fs, _ = native_fixture(dict(directory=True, allocated=-1))
        value = fs.info(3)
        self.assertIs(type(value['allocated_bytes']), int)
        self.assertEqual(value['allocated_bytes'], -1)
        self.assertEqual(outcome(new['object_allocation_guard'], value)[1],
                         'native_object_DIRECTORY_allocation_negative_UNKNOWN')


if __name__ == '__main__':
    effects = []
    def audit(event, args):
        if event in ('subprocess.Popen', 'socket.connect', 'os.system', 'os.posix_spawn'):
            effects.append(event)
            raise RuntimeError('decomposition_forbidden_external_effect')
    sys.addaudithook(audit)
    text = io.StringIO()
    result = unittest.TextTestRunner(stream=text, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(ObjectDecomposition))
    (HERE / 'unittest-r3.txt').write_text(text.getvalue())
    report = dict(schema='native_object_allocation_decomposition_test_v1', tests=result.testsRun,
                  passed=result.testsRun-len(result.failures)-len(result.errors),
                  fail=len(result.failures), error=len(result.errors),
                  predicate_matrix_rows=224, finite_clause_predicate_count=10, shape_unknown_predicate_count=7,
                  external_effects=effects, Windows_native_executed=False,
                  child_started=False, actual183_condition_determined=False,
                  actual_function_AST_bodies=True, whole_runtime_qualified=False)
    (HERE / 'RESULTS-r3.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report))
    sys.exit(0 if result.wasSuccessful() and not effects else 1)
