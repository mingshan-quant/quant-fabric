"""Worker topology file: defaults, validation, de-duplication and the two readers.

`topology_policy` reads which worker nodes are active and which are retired from
`09_configs/quant_fabric_topology_v1.json` under a given root.  These tests pin
the fallback values, how each list is checked and cleaned, which existing fields
are kept, and where the file is looked for.  Every file lives in a temporary
root; the one default-root test replaces the file read with a stand-in, so the
real install is never read.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

for _parent in Path(__file__).resolve().parents:
    for _relative in ('qf/ledger/hub', 'runtime/hub'):
        if (_parent / _relative / 'topology_policy.py').is_file():
            sys.path.insert(0, str(_parent / _relative))
            break
    else:
        continue
    break
import topology_policy as T

NAME = 'quant_fabric_topology_v1.json'
DEFAULTS = {'active_worker_nodes': ['local-01'], 'retired_worker_nodes': ['local-02'],
            'schema_version': 'quant_fabric_topology_v1', 'canonical_owner': 'cloud-hub-01 / Hermes'}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / '09_configs').mkdir()
        self.path = self.root / '09_configs' / NAME

    def write(self, value):
        self.path.write_text(json.dumps(value), encoding='utf-8')

    def load(self, value=None):
        if value is not None:
            self.write(value)
        return T.load_topology(self.root)


class ConstantsTests(Base):
    def test_constants(self):
        self.assertEqual(T.DEFAULT_POLICY_PATH, Path('/opt/quant-fabric/09_configs/' + NAME))
        self.assertEqual(T.DEFAULT_ACTIVE, ('local-01',))
        self.assertIsInstance(T.DEFAULT_ACTIVE, tuple)


class FallbackTests(Base):
    def test_missing_file_gives_exact_defaults(self):
        self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_missing_config_directory_gives_defaults(self):
        (self.root / '09_configs').rmdir()
        self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_unreadable_contents_give_defaults(self):
        for name, raw in (('empty', b''), ('broken', b'{'), ('not utf-8', b'\xff\xfe{}'),
                          ('text', b'hello')):
            with self.subTest(case=name):
                self.path.write_bytes(raw)
                self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_non_object_json_gives_defaults(self):
        for value in ([], ['local-03'], 'local-03', 3, None, True):
            with self.subTest(value=value):
                self.assertEqual(self.load(value) if value is not None else self._null(), DEFAULTS)

    def _null(self):
        self.path.write_text('null')
        return T.load_topology(self.root)

    def test_directory_in_place_of_file_gives_defaults(self):
        self.path.mkdir()
        self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_read_errors_give_defaults(self):
        self.write({'active_worker_nodes': ['node-x']})
        for exc in (PermissionError('stand-in'), OSError('stand-in'), TypeError('stand-in'),
                    ValueError('stand-in'), FileNotFoundError('stand-in')):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(T.Path, 'read_text', side_effect=exc):
                    self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_other_errors_are_not_swallowed(self):
        with mock.patch.object(T.Path, 'read_text', side_effect=RuntimeError('stand-in')):
            with self.assertRaises(RuntimeError):
                T.load_topology(self.root)

    def test_file_is_read_as_utf8(self):
        self.path.write_bytes(json.dumps({'active_worker_nodes': ['nœud-1']}, ensure_ascii=False).encode('utf-8'))
        self.assertEqual(T.load_topology(self.root)['active_worker_nodes'], ['nœud-1'])

    def test_bad_byte_inside_valid_json_gives_defaults(self):
        self.path.write_bytes(b'{"active_worker_nodes": ["a\xffb"]}')
        self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_defaults_are_fresh_lists_each_call(self):
        first = T.load_topology(self.root)
        first['active_worker_nodes'].append('changed')
        first['retired_worker_nodes'].append('changed')
        self.assertEqual(T.load_topology(self.root), DEFAULTS)
        self.assertEqual(T.DEFAULT_ACTIVE, ('local-01',))


class ActiveListTests(Base):
    def test_valid_list_is_kept_in_order(self):
        got = self.load({'active_worker_nodes': ['node-b', 'node-a']})
        self.assertEqual(got['active_worker_nodes'], ['node-b', 'node-a'])

    def test_duplicates_are_dropped_keeping_first_position(self):
        got = self.load({'active_worker_nodes': ['b', 'a', 'b', 'c', 'a']})
        self.assertEqual(got['active_worker_nodes'], ['b', 'a', 'c'])

    def test_empty_list_is_valid(self):
        got = self.load({'active_worker_nodes': []})
        self.assertEqual(got['active_worker_nodes'], [])
        self.assertEqual(got['retired_worker_nodes'], ['local-02'])

    def test_invalid_values_fall_back_to_default(self):
        for value in ('node-a', None, {'node-a': 1}, ['node-a', 1], [None], [['node-a']], 5):
            with self.subTest(value=value):
                got = self.load({'active_worker_nodes': value})
                self.assertEqual(got['active_worker_nodes'], ['local-01'])

    def test_missing_key_falls_back_to_default(self):
        got = self.load({'retired_worker_nodes': ['old']})
        self.assertEqual(got['active_worker_nodes'], ['local-01'])
        self.assertEqual(got['retired_worker_nodes'], ['old'])

    def test_strings_are_not_trimmed_or_lowered(self):
        got = self.load({'active_worker_nodes': [' Node-A ', 'node-a', '']})
        self.assertEqual(got['active_worker_nodes'], [' Node-A ', 'node-a', ''])


class RetiredListTests(Base):
    def test_valid_list_is_kept_in_order_without_duplicates(self):
        got = self.load({'active_worker_nodes': ['a'], 'retired_worker_nodes': ['z', 'y', 'z']})
        self.assertEqual(got['retired_worker_nodes'], ['z', 'y'])

    def test_active_nodes_are_removed_from_retired(self):
        got = self.load({'active_worker_nodes': ['a', 'b'], 'retired_worker_nodes': ['b', 'c', 'a', 'd']})
        self.assertEqual(got['retired_worker_nodes'], ['c', 'd'])

    def test_default_active_is_removed_from_retired(self):
        got = self.load({'active_worker_nodes': 'bad', 'retired_worker_nodes': ['local-01', 'x']})
        self.assertEqual(got['active_worker_nodes'], ['local-01'])
        self.assertEqual(got['retired_worker_nodes'], ['x'])

    def test_invalid_values_fall_back_to_default(self):
        for value in ('local-03', None, ['x', 2], [{}], 0, {'x': 'y'}):
            with self.subTest(value=value):
                got = self.load({'active_worker_nodes': ['a'], 'retired_worker_nodes': value})
                self.assertEqual(got['retired_worker_nodes'], ['local-02'])

    def test_default_retired_is_dropped_when_it_is_active(self):
        got = self.load({'active_worker_nodes': ['local-02'], 'retired_worker_nodes': None})
        self.assertEqual(got['active_worker_nodes'], ['local-02'])
        self.assertEqual(got['retired_worker_nodes'], [])

    def test_empty_list_is_valid(self):
        got = self.load({'active_worker_nodes': ['a'], 'retired_worker_nodes': []})
        self.assertEqual(got['retired_worker_nodes'], [])

    def test_removal_uses_active_list_before_dedup(self):
        got = self.load({'active_worker_nodes': ['a', 'a'], 'retired_worker_nodes': ['a', 'b', 'b']})
        self.assertEqual(got, {'active_worker_nodes': ['a'], 'retired_worker_nodes': ['b'],
                               'schema_version': 'quant_fabric_topology_v1',
                               'canonical_owner': 'cloud-hub-01 / Hermes'})


class FieldTests(Base):
    def test_other_fields_are_kept(self):
        got = self.load({'active_worker_nodes': ['a'], 'note': {'x': 1}, 'version': 7})
        self.assertEqual(got['note'], {'x': 1})
        self.assertEqual(got['version'], 7)

    def test_given_schema_and_owner_are_kept(self):
        got = self.load({'schema_version': 'other_v9', 'canonical_owner': 'someone'})
        self.assertEqual(got['schema_version'], 'other_v9')
        self.assertEqual(got['canonical_owner'], 'someone')

    def test_null_schema_and_owner_are_kept_as_null(self):
        got = self.load({'schema_version': None, 'canonical_owner': None})
        self.assertIsNone(got['schema_version'])
        self.assertIsNone(got['canonical_owner'])

    def test_missing_schema_and_owner_are_filled(self):
        got = self.load({'active_worker_nodes': ['a']})
        self.assertEqual(got['schema_version'], 'quant_fabric_topology_v1')
        self.assertEqual(got['canonical_owner'], 'cloud-hub-01 / Hermes')

    def test_result_keys_for_valid_file(self):
        got = self.load({'active_worker_nodes': ['a'], 'retired_worker_nodes': ['b'], 'extra': 1})
        self.assertEqual(sorted(got), ['active_worker_nodes', 'canonical_owner', 'extra',
                                       'retired_worker_nodes', 'schema_version'])


class LocationTests(Base):
    def test_root_may_be_text_or_path(self):
        self.write({'active_worker_nodes': ['a']})
        self.assertEqual(T.load_topology(str(self.root))['active_worker_nodes'], ['a'])
        self.assertEqual(T.load_topology(self.root)['active_worker_nodes'], ['a'])

    def test_only_the_named_file_under_root_is_read(self):
        (self.root / NAME).write_text(json.dumps({'active_worker_nodes': ['top']}))
        (self.root / '09_configs' / 'quant_fabric_topology_v2.json').write_text(
            json.dumps({'active_worker_nodes': ['v2']}))
        self.assertEqual(T.load_topology(self.root), DEFAULTS)

    def test_default_root_is_the_install_path(self):
        seen = []

        def stand_in(path, *args, **kwargs):
            seen.append((str(path), kwargs.get('encoding', args[0] if args else None)))
            raise FileNotFoundError('stand-in')

        with mock.patch.object(T.Path, 'read_text', autospec=True, side_effect=stand_in):
            self.assertEqual(T.load_topology(), DEFAULTS)
            self.assertEqual(T.active_worker_nodes(), ('local-01',))
            self.assertEqual(T.retired_worker_nodes(), ('local-02',))
        want = '/opt/quant-fabric/09_configs/' + NAME
        self.assertEqual(seen, [(want, 'utf-8')] * 3)

    def test_file_is_read_again_on_each_call(self):
        self.write({'active_worker_nodes': ['a']})
        self.assertEqual(T.active_worker_nodes(self.root), ('a',))
        self.write({'active_worker_nodes': ['b']})
        self.assertEqual(T.active_worker_nodes(self.root), ('b',))


class ReaderTests(Base):
    def test_readers_return_tuples(self):
        self.write({'active_worker_nodes': ['a', 'b', 'a'], 'retired_worker_nodes': ['c', 'a']})
        self.assertEqual(T.active_worker_nodes(self.root), ('a', 'b'))
        self.assertEqual(T.retired_worker_nodes(self.root), ('c',))
        self.assertIsInstance(T.active_worker_nodes(self.root), tuple)
        self.assertIsInstance(T.retired_worker_nodes(self.root), tuple)

    def test_readers_with_missing_file(self):
        self.assertEqual(T.active_worker_nodes(self.root), ('local-01',))
        self.assertEqual(T.retired_worker_nodes(str(self.root)), ('local-02',))


if __name__ == '__main__':
    unittest.main()
