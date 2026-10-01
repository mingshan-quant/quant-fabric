import ast
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
tree = ast.parse((HERE/'prepare_review.py').read_text())
scope = {'Path':Path, 'sha':lambda path:hashlib.sha256(path.read_bytes()).hexdigest()}
node = next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='verify_generated_closure')
exec(compile(ast.Module(body=[node],type_ignores=[]),'prepare_review.py','exec'),scope)
verify = scope['verify_generated_closure']
SPEC = importlib.util.spec_from_file_location('closure_generator', HERE/'receiver-compat/regenerate.py')
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


class GeneratedClosure(unittest.TestCase):
    def fixture(self, root):
        namespace = root/'compat'
        namespace.mkdir()
        names = ('receiver_identity21.py','prepare_native_intake21.py','handoff21.py',
            'qualification_adapter21.py','receiver_runner21.py','intake-release21.json',
            'receiver-engineering21.json','receiver-config21.template.json')
        artifacts = {}
        for name in names:
            path = namespace/name
            path.write_bytes(b'main()\n')
            artifacts[name] = dict(path='compat/'+name,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        return namespace, {'artifacts':artifacts}

    def test_trailing_newlines_normalized_before_hash_and_emission(self):
        for text in ('main()', 'main()\n', 'main()\n\n\n'):
            output = generator.source_bytes(text)
            self.assertEqual(output, b'main()\n')
            patch = generator.emit_patch({'sample.py':output}, HERE/'receiver-compat/test-output-unused')
            lines = patch.splitlines()
            emitted = ('\n'.join(line[1:] for line in lines if line.startswith('+'))+'\n').encode()
            self.assertEqual(hashlib.sha256(output).digest(), hashlib.sha256(emitted).digest())

    def test_closed_bytes_pass_and_mutation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            namespace, binding = self.fixture(root)
            artifact = namespace/'receiver_identity21.py'
            verify(root, namespace, binding)
            artifact.write_bytes(b'main()\n\n')
            with self.assertRaisesRegex(ValueError,'generated_artifact_closure'):
                verify(root, namespace, binding)

    def test_wrong_namespace_or_symlink_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            namespace, binding = self.fixture(root)
            outside = root/'outside.py'
            outside.write_bytes(b'main()\n')
            artifact = namespace/'receiver_identity21.py'
            artifact.unlink()
            artifact.symlink_to(outside)
            with self.assertRaisesRegex(ValueError,'generated_artifact_closure'):
                verify(root, namespace, binding)
            binding['artifacts']['receiver_identity21.py']['path'] = 'outside.py'
            with self.assertRaisesRegex(ValueError,'generated_artifact_closure'):
                verify(root, namespace, binding)

    def test_missing_empty_and_extra_artifact_sets_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            namespace, binding = self.fixture(root)
            for artifacts in ({}, dict(list(binding['artifacts'].items())[:1]),
                    dict(binding['artifacts'],extra={'path':'compat/extra','sha256':'0'*64})):
                with self.assertRaisesRegex(ValueError,'generated_artifact_closure:exact_set'):
                    verify(root,namespace,{'artifacts':artifacts})


if __name__ == '__main__':
    unittest.main()
