"""Local isolated PTY launcher integration. SSH is a test stub; no remote operation."""
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
import time
import unittest

B = Path(__file__).resolve().parent


def run(code, input_bytes=b'\r', terminal=True):
    with tempfile.TemporaryDirectory(prefix='qf-wrapper-test-') as root:
        stub = Path(root)/'ssh'
        stub.write_text('#!/bin/sh\ncase " $* " in\n*" --probe "*|*" --probe"*) '
                        'case " $* " in *" -n "*) echo PROBE_STDIN_ISOLATED; exit 0;; '
                        '*) exit 99;; esac;;\nesac\nexit "$FIXTURE_EXIT"\n')
        stub.chmod(0o700)
        env = {**os.environ, 'PATH': root+':/usr/bin:/bin', 'HOME': root,
               'FIXTURE_EXIT': str(code)}
        if not terminal:
            p = subprocess.run(['zsh', str(B/'Open_Hub_Hermes.command')], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, text=True)
            return p.returncode, p.stdout+p.stderr
        master, slave = pty.openpty()
        p = subprocess.Popen(['zsh', str(B/'Open_Hub_Hermes.command')], env=env,
                             stdin=slave,stdout=slave,stderr=slave,close_fds=True)
        os.close(slave); data=bytearray(); sent=False
        try:
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                if select.select([master],[],[],.05)[0]:
                    try: block=os.read(master,65536)
                    except OSError: break
                    data.extend(block)
                    if '无任何自动重试'.encode() in data and not sent:
                        os.write(master,input_bytes);sent=True
                if p.poll() is not None:break
            return p.wait(timeout=1),data.decode(errors='replace')
        finally:
            if p.poll() is None:p.terminate();p.wait(timeout=2)
            os.close(master)


class DesktopTests(unittest.TestCase):
    def test_no_tty(self):self.assertEqual(run(0,terminal=False)[0],66)
    def test_prepare_eof(self):self.assertEqual(run(0,b'\x04')[0],66)
    def test_preparation_not_native_approval_and_exit_preserved(self):
        for code in (65,73,77,124):
            result,output=run(code)
            self.assertEqual(result,code,output)
            self.assertIn('PROBE_STDIN_ISOLATED',output)
            self.assertNotIn('read-only variable',output)


if __name__ == '__main__':unittest.main()
