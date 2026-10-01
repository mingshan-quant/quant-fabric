"""No process control: test native idle certificate and inherited recovery guards."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_runtime_cutover as prior

HERE = Path(__file__).resolve().parent


class KernelCutoverTests(prior.CutoverTests):
    def setUp(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'runtime_cutover.py').symlink_to(HERE / 'runtime_cutover_kernel_r1.py')
            with patch.object(prior, 'HERE', Path(tmp)):
                super().setUp()
        self.script_home = tempfile.TemporaryDirectory(prefix='hermes_kernel_', dir='/tmp')
        self.addCleanup(self.script_home.cleanup)
        self.script = Path(self.script_home.name) / 'hermes_kernel_runner.py'
        self.script.write_text('fixed native fixture')
        self.m.KERNEL_SHA = hashlib.sha256(self.script.read_bytes()).hexdigest()
        source = self.m.OLD / 'tools/code_kernel.py'; source.parent.mkdir()
        source.write_text('native source fixture')
        self.m.KERNEL_SOURCE_SHA = hashlib.sha256(source.read_bytes()).hexdigest()
        self.proc = self.root / 'proc'
        self.proc.mkdir()
        self.m.Path = lambda p: self.proc if str(p) == '/proc' else Path(p)
        self.pid, self.parent = 101, 100
        p = self.proc / '101'; (p / 'fd').mkdir(parents=True)
        stat = ['S', '100'] + ['0'] * 18; stat[19] = '12345'
        (p / 'stat').write_text('101 (python) ' + ' '.join(stat))
        (p / 'syscall').write_text('0 0x0 0x123 0x2000')
        (p / 'fd/0').symlink_to('pipe:[1]')
        (p / 'fd/35').symlink_to('pipe:[2]')
        for tid, fd in [('101', '0x0'), ('102', '0x23')]:
            q = p / 'task' / tid; q.mkdir(parents=True)
            (q / 'syscall').write_text('0 ' + fd)
        pp = self.proc / '100'; (pp / 'fd').mkdir(parents=True); (pp / 'fdinfo').mkdir()
        for n, link in [('20', 'pipe:[1]'), ('21', 'pipe:[2]')]:
            (pp / 'fd' / n).symlink_to(link)
            (pp / 'fdinfo' / n).write_text('flags:\t01\n')

    def check(self):
        return self.m.idle_native_kernel(self.pid, self.parent, self.parent,
                                        [str(self.m.OLD / 'venv/bin/python'), str(self.script)])

    def test_exact_idle_native_certificate(self):
        self.assertTrue(self.check())
        self.assertEqual(self.m.native_kernels, {101: '12345'})

    def test_mutated_runner_rejected(self):
        self.script.write_text('unknown code')
        self.assertFalse(self.check())

    def test_busy_cell_rejected(self):
        (self.proc / '101/syscall').write_text('202 0x0 0x123')
        self.assertFalse(self.check())

    def test_missing_death_pipe_owner_rejected(self):
        (self.proc / '100/fdinfo/21').write_text('flags:\t00\n')
        self.assertFalse(self.check())

    def test_extra_thread_rejected(self):
        (self.proc / '101/task/103').mkdir()
        self.assertFalse(self.check())

    def test_foreign_parent_rejected(self):
        self.assertFalse(self.m.idle_native_kernel(101, 999, 100,
                         [str(self.m.OLD / 'venv/bin/python'), str(self.script)]))

    def test_exited_kernel_without_signal(self):
        self.assertTrue(self.check())
        (self.proc / '101/stat').unlink()
        self.m.wait_native_exit()
        self.m.command.assert_not_called()

    def test_reused_pid_is_not_touched(self):
        self.assertTrue(self.check())
        p = self.proc / '101/stat'; p.write_text(p.read_text().replace('12345', '12346'))
        self.m.wait_native_exit()
        self.m.command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
