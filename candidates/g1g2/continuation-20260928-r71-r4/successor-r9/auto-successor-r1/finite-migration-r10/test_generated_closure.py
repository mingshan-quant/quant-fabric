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
            namespace = root/'compat'
            namespace.mkdir()
            artifact = namespace/'sample.py'
            artifact.write_bytes(b'main()\n')
            binding = {'artifacts':{'sample.py':{'path':'compat/sample.py',
                'sha256':hashlib.sha256(artifact.read_bytes()).hexdigest()}}}
            verify(root, namespace, binding)
            artifact.write_bytes(b'main()\n\n')
            with self.assertRaisesRegex(ValueError,'generated_artifact_closure'):
                verify(root, namespace, binding)

    def test_wrong_namespace_or_symlink_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            namespace = root/'compat'
            namespace.mkdir()
            outside = root/'outside.py'
            outside.write_bytes(b'main()\n')
            artifact = namespace/'sample.py'
            artifact.symlink_to(outside)
            binding = {'artifacts':{'sample.py':{'path':'compat/sample.py',
                'sha256':hashlib.sha256(outside.read_bytes()).hexdigest()}}}
            with self.assertRaisesRegex(ValueError,'generated_artifact_closure'):
                verify(root, namespace, binding)
            binding['artifacts']['sample.py']['path'] = 'outside.py'
            with self.assertRaisesRegex(ValueError,'generated_artifact_closure'):
                verify(root, namespace, binding)


if __name__ == '__main__':
    unittest.main()
