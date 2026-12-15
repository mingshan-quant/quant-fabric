"""Input support builder source readers: only a physical regular file is read, a frozen function is cut from the
top level of its module, and the consumer source receipt names the current release file.  Files are written in a
temporary directory; no package, run, engine, venue, account or credential is touched."""
import ast
import hashlib
import os
from pathlib import Path
import signal
import tempfile
import unittest

from tools import build_input_support as S

MODULE = b'''import os


def first(value):
    return value + 1


@staticmethod
def decorated():
    return 'decorated'


class Holder:
    def method(self):
        return 'method'


def outer():
    def inner():
        return 'inner'
    return inner


async def waiting():
    return 'async'


def first(value):
    return value + 2
'''


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()


class PhysicalBytes(Folder):
    def test_a_regular_file_at_its_resolved_path_is_read_exactly(self):
        path = self.root / 'source.py'
        path.write_bytes(b'\x00raw\r\nbytes')
        self.assertEqual(S._physical_bytes(path), b'\x00raw\r\nbytes')
        empty = self.root / 'empty.py'
        empty.write_bytes(b'')
        self.assertEqual(S._physical_bytes(empty), b'')

    def refused(self, path):
        with self.assertRaisesRegex(ValueError, '^physical_source_required$'):
            S._physical_bytes(path)

    def test_a_symbolic_link_is_refused_even_to_a_regular_file(self):
        target = self.root / 'target.py'
        target.write_bytes(b'x')
        link = self.root / 'link.py'
        link.symlink_to(target)
        self.refused(link)

    def test_a_path_through_a_linked_directory_is_refused(self):
        (self.root / 'real').mkdir()
        (self.root / 'real' / 'source.py').write_bytes(b'x')
        (self.root / 'alias').symlink_to(self.root / 'real')
        self.refused(self.root / 'alias' / 'source.py')

    def test_relative_and_unnormalized_paths_are_refused(self):
        (self.root / 'sub').mkdir()
        path = self.root / 'source.py'
        path.write_bytes(b'x')
        self.refused(self.root / 'sub' / '..' / 'source.py')
        cwd = os.getcwd()
        os.chdir(self.root)
        try:
            self.refused(Path('source.py'))
        finally:
            os.chdir(cwd)

    def test_directories_missing_files_and_dangling_links_are_refused(self):
        self.refused(self.root)
        self.refused(self.root / 'missing.py')
        dangling = self.root / 'dangling.py'
        dangling.symlink_to(self.root / 'nowhere.py')
        self.refused(dangling)

    def test_a_named_pipe_is_refused_without_being_opened(self):
        pipe = self.root / 'pipe.py'
        os.mkfifo(pipe)

        def stalled(*_):
            raise TimeoutError('a pipe was opened')
        previous = signal.signal(signal.SIGALRM, stalled)
        signal.setitimer(signal.ITIMER_REAL, 5)
        try:
            self.refused(pipe)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)


class FunctionSource(unittest.TestCase):
    def test_a_top_level_function_is_cut_exactly(self):
        self.assertEqual(S._function_source(MODULE, 'outer'),
                         "def outer():\n    def inner():\n        return 'inner'\n    return inner")

    def test_the_last_definition_of_a_name_wins(self):
        self.assertEqual(S._function_source(MODULE, 'first'), 'def first(value):\n    return value + 2')

    def test_decorators_are_not_part_of_the_cut(self):
        self.assertEqual(S._function_source(MODULE, 'decorated'), "def decorated():\n    return 'decorated'")

    def test_only_plain_top_level_functions_can_be_cut(self):
        for name in ('inner', 'method', 'Holder', 'waiting', 'os', 'missing'):
            with self.subTest(name=name):
                with self.assertRaises(KeyError):
                    S._function_source(MODULE, name)

    def test_the_source_must_be_utf8_python(self):
        with self.assertRaises(UnicodeDecodeError):
            S._function_source(b'def f():\n    return "\xff"\n', 'f')
        with self.assertRaises(SyntaxError):
            S._function_source(b'def f(:\n', 'f')
        self.assertEqual(S._function_source('def f():\n    return "é"\n'.encode(), 'f'),
                         'def f():\n    return "é"')

    def test_the_cut_parses_back_to_the_same_function(self):
        text = S._function_source(MODULE, 'outer')
        tree = ast.parse(text)
        self.assertEqual([type(node) for node in tree.body], [ast.FunctionDef])
        self.assertEqual(tree.body[0].name, 'outer')


class ConsumerSource(Folder):
    def test_the_receipt_names_the_current_file_and_its_digest(self):
        (self.root / 'executor').mkdir()
        path = self.root / 'executor' / 'freqtrade_consumer.py'
        path.write_bytes(b'consumer source\n')
        digest = hashlib.sha256(b'consumer source\n').hexdigest()
        raw, receipt = S.consumer_source(str(self.root))
        self.assertEqual(raw, b'consumer source\n')
        self.assertEqual(receipt, {'current_path': str(path), 'current_sha256': digest,
                                   'selected_path': str(path), 'selected_sha256': digest,
                                   'selection': 'current_frozen_release'})

    def test_the_consumer_must_be_a_physical_file(self):
        (self.root / 'executor').mkdir()
        (self.root / 'elsewhere.py').write_bytes(b'x')
        (self.root / 'executor' / 'freqtrade_consumer.py').symlink_to(self.root / 'elsewhere.py')
        with self.assertRaisesRegex(ValueError, '^physical_source_required$'):
            S.consumer_source(self.root)

    def test_a_missing_consumer_is_refused(self):
        with self.assertRaisesRegex(ValueError, '^physical_source_required$'):
            S.consumer_source(self.root)

    def test_the_selected_module_names(self):
        self.assertEqual(S.CONSUMER, 'executor/freqtrade_consumer.py')
        self.assertEqual(S.SELECT, {'executor/freqtrade_supervisor.py': ('_decimal', 'collect_native', 'public_quotes'),
                                    'executor/freqtrade_consumer.py': ('_json',),
                                    'producer/contract_v1.py': ('sha256', 'utc')})


if __name__ == '__main__':
    unittest.main()
