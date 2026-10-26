"""Source reconstruction and original compiler CI; never an actual Root receipt."""
import ast
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_SDK214_Source',
    ROOT / 'tools/source_build/owned_v2/rebuild_worker214.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


class Worker214Source(unittest.TestCase):
    def test_original_union_manifest_layout_from_tagged_Source(self):
        plan = b.make_plan(ROOT)
        ref = plan['forward']['refs']['original_layout_mapper']
        code = b.checked(ROOT, ref)
        module = {'__name__': '_tagged_layout_mapper'}
        exec(compile(code, '<whole-pinned original overlay layout mapper>', 'exec'), module)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp).resolve() / 'original-layout'
            result = module['stage'](ROOT, output)
            self.assertEqual(result['Source_bytes_changed'], 0)
            manifest = json.loads((output / 'SOURCE_OVERLAY_MANIFEST.json').read_bytes())
            self.assertEqual(len(list(p for p in output.rglob('*') if p.is_file())), 15)
            for row in manifest['files']:
                self.assertEqual((output / row['path']).read_bytes(),
                                 plan['overlay'][row['package_path']])
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_LAYOUT_OUTPUT'):
                module['stage'](ROOT, output)

    def test_original213_worker_only_one_version_literal_changes(self):
        plan = b.make_plan(ROOT)
        old = (ROOT / 'runtime/worker/local_worker_client.py').read_bytes()
        new = plan['overlay']['local_worker_client.py']
        self.assertEqual(old.count(b"VERSION = '1.1.23.213'"), 1)
        self.assertEqual(old.replace(b"VERSION = '1.1.23.213'", b"VERSION = '1.1.23.214'", 1), new)
        self.assertEqual(b.pin(old)['sha256'],
            '1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae')

    def test_create_only_exact_overlay_and_compiler_inputs(self):
        plan = b.make_plan(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp).resolve() / 'Source'
            b.rebuild(ROOT, output)
            actual = {p.relative_to(output).as_posix(): p.read_bytes()
                      for p in output.rglob('*') if p.is_file()}
            dependency = json.loads(actual.pop('compiler-inputs/dependency-map.json'))
            self.assertEqual(actual, plan['files'])
            self.assertEqual(len(dependency), 34)
            self.assertFalse(any(name.startswith(('09_configs/', '14_ledgers/', '15_hub_acceptance/'))
                                 for name in actual))
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(ROOT, output)
            alias = output.parent / 'alias'
            alias.symlink_to(output.parent, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(ROOT, alias / 'new')
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(ROOT, ROOT / 'forbidden-output')

    def test_every_whole_input_mutation_fails_before_output(self):
        plan = b.make_plan(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            root = parent / 'Source'
            root.mkdir()
            for name in plan['required_paths']:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b.required_bytes(ROOT,name))
            for name in plan['required_paths']:
                with self.subTest(name=name):
                    path = root / name
                    raw = path.read_bytes()
                    path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
                    with self.assertRaisesRegex(ValueError, 'WHOLE_SOURCE'):
                        b.rebuild(root, parent / 'must-not-exist')
                    self.assertFalse((parent / 'must-not-exist').exists())
                    path.write_bytes(raw)

    @unittest.skipUnless(sys.platform == 'linux',
        'Original compiler finite rlimit is verified on Linux CI; Mac is not a Root facts receipt')
    def test_original_compiler_ci_exact33_not_Root_release_receipt(self):
        self.assertEqual(sys.version_info[:3], (3, 11, 15))
        plan = b.make_plan(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp).resolve() / 'Source'
            b.rebuild(ROOT, output)
            inputs = output / 'compiler-inputs'
            facts_path = output / 'CI_ONLY_NOT_ROOT_FACTS.json'
            result = subprocess.run([sys.executable, '-I', '-B', '-S',
                str(inputs / 'build_owned_v2_facts.Source.py'),
                '--source-root', str(inputs / 'bound-sources'),
                '--fingerprint-source', str(inputs / 'bound-sources/qf_r19_code_fingerprint.py'),
                '--dependency-map', str(inputs / 'dependency-map.json'),
                '--output', str(facts_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=40, check=False)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            raw = facts_path.read_bytes()
            self.assertEqual(json.loads(result.stdout), b.pin(raw))
            facts = json.loads(raw)
            self.assertEqual(facts['compiler'], {
                'implementation': 'cpython', 'version': [3, 11, 15],
                'cache_tag': 'cpython-311', 'magic_number': 'a70d0d0a',
                'optimize': 0, 'fingerprint_schema': 'cpython311_finite_exact_code_graph_v2'})
            self.assertIs(type(facts['compiler']['optimize']), int)
            self.assertEqual(set(facts['modules']), set(plan['compiler_sources']) -
                             {'qf_r19_owned_cli_v2.qualified'})
            self.assertEqual(len(facts['modules']), 33)
            for name, row in facts['modules'].items():
                self.assertEqual({k: row[k] for k in ('bytes', 'sha256')},
                                 b.pin(plan['compiler_sources'][name][0]))
            self.assertEqual(len(facts['modules']['qf_r19_owned_cli_v2.daily_catalog']['functions']), 13)
            for name in ('qf_owned_leaf_economics_v2', 'ft9_original_qf_owned_leaf_economics_v2'):
                tree = ast.parse(plan['compiler_sources'][name][0])
                expected = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
                self.assertEqual(set(facts['modules'][name]['functions']), expected)
            self.assertIsNone(ast.literal_eval(next(node.value for node in
                ast.parse(plan['compiler_sources']['qf_r19_owned_cli_v2.qualified'][0]).body
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'FACTS_REF'
                                                        for t in node.targets))))
            self.assertFalse((output / 'actual-Root-receipt.json').exists())


if __name__ == '__main__':
    unittest.main()
